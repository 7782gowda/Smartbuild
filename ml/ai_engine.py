"""
SmartBuild AI Engine
Uses trained scikit-learn models (ml/models/*.pkl).
Falls back to rule-based if models not available.
Live weather via Open-Meteo free API (no key needed).
"""
import os, math, json, urllib.request

_MODELS_DIR = os.path.join(os.path.dirname(__file__), "models")

def _load(name):
    path = os.path.join(_MODELS_DIR, name)
    if not os.path.exists(path):
        return None
    try:
        import pickle
        with open(path, "rb") as f:
            return pickle.load(f)
    except Exception:
        return None

_cost_model     = _load("cost_model.pkl")
_timeline_model = _load("timeline_model.pkl")
_risk_model     = _load("risk_model.pkl")

CATEGORIES  = ["Residential","Commercial","Industrial","Infrastructure"]
LOCATIONS   = ["Bengaluru","Chennai","Mumbai","Mysuru","Tumakuru","Hyderabad","Pune","Delhi"]
QUALITIES   = ["Standard","Premium","Luxury"]
RISK_LABELS = ["low","medium","high"]

def _idx(v, lst):
    try:    return lst.index(v)
    except: return 0

CITY_COORDS = {
    "Bengaluru":(12.9716,77.5946),"Chennai":(13.0827,80.2707),
    "Mysuru":(12.2958,76.6394),   "Tumakuru":(13.3409,77.1010),
    "Mumbai":(19.0760,72.8777),   "Hyderabad":(17.3850,78.4867),
    "Pune":(18.5204,73.8567),     "Delhi":(28.6139,77.2090),
}

def get_weather(location="Bengaluru"):
    lat,lon = CITY_COORDS.get(location,(12.9716,77.5946))
    url = (f"https://api.open-meteo.com/v1/forecast"
           f"?latitude={lat}&longitude={lon}"
           f"&current=temperature_2m,relative_humidity_2m,"
           f"precipitation,wind_speed_10m,weather_code&forecast_days=1")
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read())
        cur  = data["current"]
        code = cur.get("weather_code",0)
        rain = float(cur.get("precipitation",0))
        wind = float(cur.get("wind_speed_10m",0))
        temp = float(cur.get("temperature_2m",28))
        hum  = float(cur.get("relative_humidity_2m",60))
        cond = ("Thunderstorm" if code>=95 else "Heavy Rain" if code>=80
                else "Light Rain" if code>=51 else "Clear" if code==0 else "Cloudy")
        return {"temp":round(temp,1),"humidity":round(hum),"rain_mm":round(rain,1),
                "wind_kmh":round(wind,1),"condition":cond,"source":"live"}
    except Exception:
        return {"temp":28.0,"humidity":65,"rain_mm":0.0,"wind_kmh":12.0,
                "condition":"Clear","source":"fallback"}

_BASE_RATES = {"Residential":2200,"Commercial":3500,"Industrial":1800,"Infrastructure":5000}
_LOC_F      = {"Bengaluru":1.30,"Chennai":1.25,"Mumbai":1.50,"Mysuru":1.00,
               "Tumakuru":0.95,"Hyderabad":1.20,"Pune":1.15,"Delhi":1.35}
_QUAL_F     = {"Standard":1.0,"Premium":1.4,"Luxury":1.8}

def predict_cost(area_sqft, category, location, floors, quality):
    cat_i  = _idx(category, CATEGORIES)
    loc_i  = _idx(location,  LOCATIONS)
    qual_i = _idx(quality,   QUALITIES)
    est    = None
    conf   = 80
    if _cost_model is not None:
        try:
            import numpy as np
            est  = float(_cost_model.predict(np.array([[area_sqft,cat_i,loc_i,floors,qual_i]]))[0])
            conf = min(94, 80+int(area_sqft/3000))
        except Exception:
            est = None
    if est is None:
        base = _BASE_RATES.get(category,2500)
        est  = area_sqft * base * _LOC_F.get(location,1.1) * _QUAL_F.get(quality,1.0) * (1+(floors-1)*0.03)
        conf = min(90, 75+int(area_sqft/2000))
    bk = {"Civil Works":round(est*0.35),"Steel Structure":round(est*0.18),
          "MEP Systems":round(est*0.15),"Finishes & FF&E":round(est*0.12),
          "Contingency":round(est*0.10),"Other / Prelims":round(est*0.10)}
    return {"estimated":round(est),"lower":round(est*0.88),"upper":round(est*1.12),
            "per_sqft":round(est/max(area_sqft,1)),"confidence":conf,"breakdown":bk,
            "model_used":"RandomForest" if _cost_model else "rule-based"}

_BASE_DAYS = {"Residential":180,"Commercial":270,"Industrial":150,"Infrastructure":365}

def predict_timeline(area_sqft, category, floors, workers):
    cat_i = _idx(category, CATEGORIES)
    days  = None
    if _timeline_model is not None:
        try:
            import numpy as np
            days = int(_timeline_model.predict(np.array([[area_sqft,cat_i,floors,workers]]))[0])
        except Exception:
            days = None
    if days is None:
        base = _BASE_DAYS.get(category,200)
        days = int(base * math.sqrt(area_sqft/5000) * (1+(floors-1)*0.04) * max(0.70,1.20-workers/500))
    phases = {"Planning & Design":round(days*0.10),"Foundation":round(days*0.15),
              "Superstructure":round(days*0.30),"MEP & Services":round(days*0.20),
              "Finishes":round(days*0.18),"Handover & QC":round(days*0.07)}
    return {"estimated_days":days,"optimistic_days":round(days*0.90),
            "pessimistic_days":round(days*1.18),"phases":phases,
            "model_used":"GradientBoosting" if _timeline_model else "rule-based"}

def analyze_risk(project, site_report=None):
    risks  = []
    score  = 0
    budget   = project.get("budget",1) or 1
    spent    = project.get("spent",0)  or 0
    progress = project.get("progress",0)
    category = project.get("category","")
    location = project.get("location","Bengaluru")
    util     = spent / budget

    weather  = get_weather(location)
    rain     = weather.get("rain_mm",0)
    wind     = weather.get("wind_kmh",0)
    temp     = weather.get("temp",28)
    cond     = weather.get("condition","Clear")
    w_src    = weather.get("source","fallback")
    w_label  = f"{cond} · {temp}°C · {rain}mm · {wind}km/h{' (live)' if w_src=='live' else ''}"

    sr       = site_report or {}
    cement_r = float(sr.get("cement_required",0) or 0)
    steel_r  = float(sr.get("steel_required",0)  or 0)
    sand_r   = float(sr.get("sand_required",0)   or 0)
    wk_p     = int(sr.get("workers_present",0)   or 0)
    wk_r     = int(sr.get("workers_required",0)  or 0)
    issues   = str(sr.get("issues","")           or "").strip()
    wk_ratio = wk_p / max(wk_r,1)
    cat_i    = _idx(category, CATEGORIES)

    ml_level = None
    if _risk_model is not None:
        try:
            import numpy as np
            X    = np.array([[util,progress,rain,wind,temp,cement_r,steel_r,wk_ratio,cat_i,1 if issues else 0]])
            pred = int(_risk_model.predict(X)[0])
            ml_level = RISK_LABELS[pred]
        except Exception:
            ml_level = None

    # Budget risks
    if util > 0.95:
        risks.append({"title":"Budget overrun imminent","severity":"high","probability":88,"impact":90,
            "description":f"Spend at {util*100:.1f}% of budget with work remaining.",
            "mitigation":"Freeze discretionary spend; re-scope remaining work immediately."}); score+=35
    elif util > 0.85:
        risks.append({"title":"Budget pressure building","severity":"medium","probability":65,"impact":60,
            "description":f"Budget utilisation above 85% ({util*100:.1f}%).",
            "mitigation":"Weekly cost review; identify value-engineering opportunities."}); score+=20

    if progress < 35 and util > 0.55:
        risks.append({"title":"Schedule-cost mismatch","severity":"high","probability":78,"impact":80,
            "description":"Cost ahead of physical progress — possible inefficiency or rework.",
            "mitigation":"Conduct productivity audit; review rework log with site team."}); score+=30

    # Weather risks
    if rain > 10 or cond in ("Heavy Rain","Thunderstorm"):
        risks.append({"title":"Heavy rain — concrete pour risk","severity":"high","probability":85,"impact":75,
            "description":f"Weather: {w_label}. Rain >10mm risks concrete quality and site safety.",
            "mitigation":"Suspend concrete pours; cover exposed rebars; deploy pumps at excavation."}); score+=30
    elif rain > 3 or cond == "Light Rain":
        risks.append({"title":"Light rain — monitor drainage","severity":"medium","probability":55,"impact":40,
            "description":f"Weather: {w_label}. May delay finishing work.",
            "mitigation":"Monitor drainage; delay plastering/painting; secure scaffolding."}); score+=12

    if wind > 40:
        risks.append({"title":"High winds — crane operations unsafe","severity":"high","probability":80,"impact":85,
            "description":f"Wind {wind}km/h exceeds safe crane limit. {w_label}",
            "mitigation":"Suspend crane lifts; inspect all scaffolding ties; brief workers."}); score+=35
    elif wind > 25:
        risks.append({"title":"Moderate winds — monitor closely","severity":"medium","probability":50,"impact":45,
            "description":f"Wind {wind}km/h. {w_label}",
            "mitigation":"Reduce crane swing radius; avoid high-rise finishing work."}); score+=10

    if temp > 38:
        risks.append({"title":"Extreme heat — worker safety risk","severity":"high","probability":90,"impact":70,
            "description":f"Temperature {temp}°C exceeds safe threshold. Heat stress danger.",
            "mitigation":"Schedule heavy work for early morning; mandatory water breaks every 30min."}); score+=25

    # Materials from site report
    if cement_r > 200:
        risks.append({"title":f"Large cement requirement — {int(cement_r)} bags","severity":"medium","probability":60,"impact":65,
            "description":f"Site report requests {int(cement_r)} cement bags for tomorrow.",
            "mitigation":"Confirm with supplier 24hrs ahead; arrange backup vendor if needed."}); score+=15
    if steel_r >= 15:
        risks.append({"title":f"Critical steel requirement — {steel_r}MT","severity":"high","probability":65,"impact":70,
            "description":f"Site needs {steel_r}MT steel tomorrow. Confirm delivery urgently.",
            "mitigation":"Confirm delivery; crane availability; check storage yard capacity."}); score+=25
    elif steel_r > 5:
        risks.append({"title":f"Steel rebar required — {steel_r}MT","severity":"medium","probability":60,"impact":60,
            "description":f"Site needs {steel_r}MT of steel for tomorrow's work.",
            "mitigation":"Confirm delivery schedule; arrange crane for offloading."}); score+=15
    if sand_r > 20:
        risks.append({"title":f"Sand supply needed — {sand_r}cum","severity":"low","probability":45,"impact":40,
            "description":f"Site requires {sand_r} cubic metres of sand tomorrow.",
            "mitigation":"Confirm with supplier; check delivery vehicle access route."}); score+=8
    if wk_r > 0 and wk_p < wk_r * 0.8:
        shortage = wk_r - wk_p
        risks.append({"title":f"Labour shortage — {shortage} workers missing","severity":"medium","probability":75,"impact":60,
            "description":f"Only {wk_p} of {wk_r} required workers present today.",
            "mitigation":"Contact sub-contractor for additional labour; adjust work sequence."}); score+=20
    if issues and len(issues) > 5:
        risks.append({"title":"Active site issue reported","severity":"medium","probability":80,"impact":55,
            "description":f"Site engineer reported: \"{issues[:200]}\"",
            "mitigation":"Review with PM; assign corrective action owner and deadline."}); score+=18
    if category == "Infrastructure":
        risks.append({"title":"Regulatory & permit risk","severity":"medium","probability":55,"impact":60,
            "description":"Infrastructure projects face higher regulatory delay probability.",
            "mitigation":"Maintain live permit tracker; engage liaison officer proactively."}); score+=15

    rule_level = "low" if score<25 else "medium" if score<55 else "high"
    order      = {"low":0,"medium":1,"high":2}
    final      = ml_level if ml_level and order.get(ml_level,0)>=order[rule_level] else rule_level

    return {"risks":risks,"overall_score":min(score,100),"overall_level":final,
            "weather":weather,"ml_used":_risk_model is not None,"ml_level":ml_level}
