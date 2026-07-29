"""
SmartBuild — ML Model Training Script
Trains 3 models using scikit-learn:
  1. Cost Estimator      (Random Forest Regressor)
  2. Timeline Predictor  (Gradient Boosting Regressor)
  3. Risk Classifier     (Random Forest Classifier)

Run once to train and save models:
    python ml/train_models.py

Models saved to: ml/models/
"""

import os, sys, json
import numpy as np

# Ensure scikit-learn is available
try:
    from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor, RandomForestClassifier
    from sklearn.preprocessing import LabelEncoder, StandardScaler
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import mean_absolute_error, accuracy_score
    import pickle
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False
    print("scikit-learn not installed. Run: pip install scikit-learn")
    sys.exit(1)

# ─────────────────────────────────────────────
# SYNTHETIC TRAINING DATA
# Based on real Indian construction cost parameters
# ─────────────────────────────────────────────

CATEGORIES   = ["Residential", "Commercial", "Industrial", "Infrastructure"]
LOCATIONS    = ["Bengaluru", "Chennai", "Mumbai", "Mysuru", "Tumakuru",
                "Hyderabad", "Pune", "Delhi"]
QUALITIES    = ["Standard", "Premium", "Luxury"]
STATUSES     = ["on_track", "at_risk", "delayed"]

CAT_BASE = {"Residential":2200,"Commercial":3500,"Industrial":1800,"Infrastructure":5000}
LOC_FACT = {"Bengaluru":1.30,"Chennai":1.25,"Mumbai":1.50,"Mysuru":1.00,
            "Tumakuru":0.95,"Hyderabad":1.20,"Pune":1.15,"Delhi":1.35}
QUAL_FACT = {"Standard":1.0,"Premium":1.4,"Luxury":1.8}

def generate_cost_data(n=3000):
    """Generate synthetic cost estimation training data."""
    np.random.seed(42)
    X, y = [], []
    for _ in range(n):
        area    = np.random.randint(500, 50000)
        cat_i   = np.random.randint(0, len(CATEGORIES))
        loc_i   = np.random.randint(0, len(LOCATIONS))
        floors  = np.random.randint(1, 40)
        qual_i  = np.random.randint(0, len(QUALITIES))

        cat  = CATEGORIES[cat_i]
        loc  = LOCATIONS[loc_i]
        qual = QUALITIES[qual_i]

        true_cost = (area
                     * CAT_BASE[cat]
                     * LOC_FACT[loc]
                     * QUAL_FACT[qual]
                     * (1 + (floors-1)*0.03))
        # Add realistic noise ±12%
        noise = np.random.uniform(0.88, 1.12)
        true_cost *= noise

        X.append([area, cat_i, loc_i, floors, qual_i])
        y.append(true_cost)
    return np.array(X), np.array(y)

def generate_timeline_data(n=2000):
    """Generate synthetic timeline prediction data."""
    BASE_DAYS = {"Residential":180,"Commercial":270,"Industrial":150,"Infrastructure":365}
    np.random.seed(43)
    X, y = [], []
    for _ in range(n):
        area    = np.random.randint(500, 40000)
        cat_i   = np.random.randint(0, len(CATEGORIES))
        floors  = np.random.randint(1, 35)
        workers = np.random.randint(10, 300)

        cat  = CATEGORIES[cat_i]
        base = BASE_DAYS[cat]
        days = int(base
                   * (area/5000)**0.5
                   * (1 + (floors-1)*0.04)
                   * max(0.70, 1.20 - workers/500))
        days = int(days * np.random.uniform(0.90, 1.18))

        X.append([area, cat_i, floors, workers])
        y.append(days)
    return np.array(X), np.array(y)

def generate_risk_data(n=2500):
    """Generate synthetic risk classification data."""
    np.random.seed(44)
    X, y = [], []
    for _ in range(n):
        budget_util  = np.random.uniform(0.2, 1.3)
        progress     = np.random.randint(0, 100)
        rain_mm      = np.random.uniform(0, 50)
        wind_kmh     = np.random.uniform(0, 80)
        temp_c       = np.random.uniform(18, 45)
        cement_gap   = np.random.uniform(0, 300)   # bags required
        steel_gap    = np.random.uniform(0, 20)    # MT required
        worker_ratio = np.random.uniform(0.5, 1.2) # present/required
        cat_i        = np.random.randint(0, 4)
        has_issues   = np.random.randint(0, 2)

        # Score rules (mirrors ai_engine.py)
        score = 0
        if budget_util > 0.95:   score += 35
        elif budget_util > 0.85: score += 20
        if progress < 35 and budget_util > 0.55: score += 30
        if rain_mm > 10:  score += 30
        elif rain_mm > 3: score += 12
        if wind_kmh > 40:  score += 35
        elif wind_kmh > 25: score += 10
        if temp_c > 38:   score += 25
        if cement_gap > 200: score += 15
        if steel_gap >= 15:  score += 25
        elif steel_gap > 5:  score += 15
        if worker_ratio < 0.8: score += 20
        if has_issues:         score += 18
        if cat_i == 3:         score += 15  # Infrastructure

        label = 0 if score < 25 else 1 if score < 55 else 2  # low/medium/high

        X.append([budget_util, progress, rain_mm, wind_kmh, temp_c,
                  cement_gap, steel_gap, worker_ratio, cat_i, has_issues])
        y.append(label)
    return np.array(X), np.array(y)


def train_and_save():
    models_dir = os.path.join(os.path.dirname(__file__), "models")
    os.makedirs(models_dir, exist_ok=True)

    print("=" * 55)
    print("  SmartBuild ML Model Training")
    print("=" * 55)

    # ── 1. COST ESTIMATOR ────────────────────────────
    print("\n[1/3] Training Cost Estimator (Random Forest)...")
    X, y = generate_cost_data(3000)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42)

    cost_model = RandomForestRegressor(
        n_estimators=100, max_depth=12, min_samples_split=5,
        n_jobs=-1, random_state=42)
    cost_model.fit(X_tr, y_tr)
    preds = cost_model.predict(X_te)
    mae   = mean_absolute_error(y_te, preds)
    pct   = mae / y_te.mean() * 100
    print(f"     MAE: ₹{mae:,.0f}  ({pct:.1f}% of mean cost)  ✅")

    with open(os.path.join(models_dir, "cost_model.pkl"), "wb") as f:
        pickle.dump(cost_model, f)

    # ── 2. TIMELINE PREDICTOR ────────────────────────
    print("\n[2/3] Training Timeline Predictor (Gradient Boosting)...")
    X2, y2 = generate_timeline_data(2000)
    X_tr2, X_te2, y_tr2, y_te2 = train_test_split(X2, y2, test_size=0.2, random_state=42)

    tl_model = GradientBoostingRegressor(
        n_estimators=120, max_depth=5, learning_rate=0.08,
        random_state=42)
    tl_model.fit(X_tr2, y_tr2)
    preds2 = tl_model.predict(X_te2)
    mae2   = mean_absolute_error(y_te2, preds2)
    print(f"     MAE: {mae2:.1f} days  ✅")

    with open(os.path.join(models_dir, "timeline_model.pkl"), "wb") as f:
        pickle.dump(tl_model, f)

    # ── 3. RISK CLASSIFIER ───────────────────────────
    print("\n[3/3] Training Risk Classifier (Random Forest)...")
    X3, y3 = generate_risk_data(2500)
    X_tr3, X_te3, y_tr3, y_te3 = train_test_split(X3, y3, test_size=0.2, random_state=42)

    risk_model = RandomForestClassifier(
        n_estimators=100, max_depth=10, min_samples_split=4,
        n_jobs=-1, random_state=42)
    risk_model.fit(X_tr3, y_tr3)
    preds3 = risk_model.predict(X_te3)
    acc    = accuracy_score(y_te3, preds3) * 100
    print(f"     Accuracy: {acc:.1f}%  ✅")

    with open(os.path.join(models_dir, "risk_model.pkl"), "wb") as f:
        pickle.dump(risk_model, f)

    # Save feature metadata
    meta = {
        "cost_features":     ["area_sqft","category_idx","location_idx","floors","quality_idx"],
        "timeline_features": ["area_sqft","category_idx","floors","workers"],
        "risk_features":     ["budget_util","progress","rain_mm","wind_kmh","temp_c",
                              "cement_gap","steel_gap","worker_ratio","category_idx","has_issues"],
        "categories":  CATEGORIES,
        "locations":   LOCATIONS,
        "qualities":   QUALITIES,
        "risk_labels": ["low","medium","high"],
    }
    with open(os.path.join(models_dir, "metadata.json"), "w") as f:
        json.dump(meta, f, indent=2)

    print("\n" + "=" * 55)
    print("  All 3 models trained and saved to ml/models/")
    print("  cost_model.pkl   — Random Forest Regressor")
    print("  timeline_model.pkl — Gradient Boosting Regressor")
    print("  risk_model.pkl   — Random Forest Classifier")
    print("  metadata.json    — Feature mappings")
    print("=" * 55)


if __name__ == "__main__":
    train_and_save()
