import sqlite3,os,hashlib,uuid,json
from datetime import datetime
from flask import Flask,render_template,request,redirect,url_for,session,flash,jsonify,g,send_from_directory
from werkzeug.utils import secure_filename

app=Flask(__name__)
app.secret_key="smartbuild-vtu-2025-secret"
DB_PATH=os.path.join(os.path.dirname(__file__),"smartbuild.db")
UPLOAD_DIR=os.path.join(os.path.dirname(__file__),"static","uploads")
ALLOWED_EXT={'png','jpg','jpeg','gif','webp','mp4','mov','avi','mkv','pdf'}
os.makedirs(UPLOAD_DIR,exist_ok=True)   # always create on startup

# Material cost rates per unit
MATERIAL_RATES = {
    'cement': 300,          # ₹300 per bag
    'steel': 50000,         # ₹50,000 per MT
    'sand': 1000,           # ₹1,000 per cubic metre
    'bricks': 8,            # ₹8 per brick
    'gravel': 1200,         # ₹1,200 per cubic metre
    'wires': 250,           # ₹250 per metre
    'pipes': 500,           # ₹500 per metre
    'mechanical': 600,      # ₹600 per unit of mechanical fitting
    'binding_wire': 25,     # ₹25 per kg
    'rcc_mat': 2200,        # ₹2,200 per batch / carton equivalent
    'formwork_mat': 3500,   # ₹3,500 per set / sqm equivalent
    'labour': 500           # ₹500 per worker-day
}

MATERIAL_UNITS = {
    'cement': 'bags',
    'steel': 'MT',
    'sand': 'cum',
    'bricks': 'pcs',
    'gravel': 'cum',
    'wires': 'm',
    'pipes': 'm',
    'mechanical': 'units',
    'binding_wire': 'kg',
    'rcc_mat': 'bags',
    'formwork_mat': 'sets'
}

# Material norms per sqft (example rates - adjust based on project type)
MATERIAL_NORMS_PER_SQFT = {
    'cement': 0.8,          # bags per sqft
    'steel': 0.015,         # MT per sqft
    'sand': 0.3,            # cum per sqft
    'bricks': 10,           # bricks per sqft
}

def calculate_report_cost(cement_used, steel_used, sand_used, bricks_used, workers_present, extra_materials=None):
    """Calculate daily cost from materials, labour, and any extra selected materials."""
    total = (cement_used * MATERIAL_RATES['cement'] + 
            steel_used * MATERIAL_RATES['steel'] + 
            sand_used * MATERIAL_RATES['sand'] + 
            bricks_used * MATERIAL_RATES['bricks'] +
            workers_present * MATERIAL_RATES['labour'])
    if extra_materials:
        for name, qty in extra_materials.items():
            try:
                total += float(qty or 0) * MATERIAL_RATES.get(name, 0)
            except ValueError:
                continue
    return total

def update_task_and_project_progress(task_id, project_id):
    """Dynamically calculate and update progress for a specific task and the overall project based on SE daily reports."""
    # 1. Update the progress of this specific task
    task = query("SELECT * FROM tasks WHERE id=?", (task_id,), one=True)
    if task and float(task["total_sqft"] or 0) > 0:
        completed = query("SELECT SUM(task_progress_sqft) AS total FROM site_reports WHERE task_id=?", (task_id,), one=True)
        completed_val = completed["total"] if completed["total"] is not None else 0
        
        progress = min(100, round((completed_val / float(task["total_sqft"])) * 100))
        status = "complete" if progress >= 100 else ("in_progress" if progress > 0 else "not_started")
        
        execute("UPDATE tasks SET progress=?, status=? WHERE id=?", (progress, status, task_id))
    
    # 2. Update the progress of the overall project
    tasks = query("SELECT * FROM tasks WHERE project_id=?", (project_id,))
    if tasks:
        total_sqft = sum(float(t["total_sqft"] or 0) for t in tasks)
        if total_sqft > 0:
            weighted_progress_sum = sum(float(t["progress"] or 0) * float(t["total_sqft"] or 0) for t in tasks)
            proj_progress = min(100, round(weighted_progress_sum / total_sqft))
        else:
            proj_progress = min(100, round(sum(int(t["progress"] or 0) for t in tasks) / len(tasks)))
            
        proj_status = "completed" if proj_progress >= 100 else "active"
        execute("UPDATE projects SET progress=?, status=? WHERE id=?", (proj_progress, proj_status, project_id))


def forecast_remaining_materials(project_id):
    """
    Forecast remaining materials based on actual consumption rates and remaining work.
    """
    tasks = [dict(t) for t in query("SELECT * FROM tasks WHERE project_id=?", (project_id,))]
    
    # Get total project size from tasks' total_sqft (fallback to 5000 if not specified)
    total_project_sqft = sum((float(t.get('total_sqft') or 0) if float(t.get('total_sqft') or 0) > 0 else 5000) for t in tasks) if tasks else 0
    if not total_project_sqft:
        return {"error": "No tasks found"}
        
    avg_progress = sum(t['progress'] for t in tasks) / len(tasks) if tasks else 0
    remaining_pct = 100 - avg_progress
    
    if remaining_pct <= 0:
        return {
            "remaining_cement": 0, "remaining_steel": 0, "remaining_sand": 0,
            "remaining_bricks": 0, "remaining_sqft": 0, "forecasted_cost": 0,
            "completion_percent": 100
        }

    remaining_sqft = total_project_sqft * (remaining_pct / 100)
    
    # Get actual consumption from site reports
    reports = query("SELECT SUM(cement_used) as c, SUM(steel_used) as st, SUM(sand_used) as sa, SUM(bricks_used) as br, SUM(task_progress_sqft) as sqft FROM site_reports WHERE project_id=?", (project_id,), one=True)
    
    # Use dynamic norms if we have completed sqft data, else fallback
    completed_sqft = reports['sqft'] if reports and reports['sqft'] else 0
    
    norms = MATERIAL_NORMS_PER_SQFT.copy()
    if completed_sqft > 0:
        norms['cement'] = (reports['c'] or 0) / completed_sqft
        norms['steel'] = (reports['st'] or 0) / completed_sqft
        norms['sand'] = (reports['sa'] or 0) / completed_sqft
        norms['bricks'] = (reports['br'] or 0) / completed_sqft
        
    rem_cement = remaining_sqft * norms['cement']
    rem_steel = remaining_sqft * norms['steel']
    rem_sand = remaining_sqft * norms['sand']
    rem_bricks = remaining_sqft * norms['bricks']
    
    forecasted_cost = (rem_cement * MATERIAL_RATES['cement'] + 
                       rem_steel * MATERIAL_RATES['steel'] + 
                       rem_sand * MATERIAL_RATES['sand'] +
                       rem_bricks * MATERIAL_RATES['bricks'])
                       
    return {
        "remaining_cement": round(rem_cement, 2),
        "remaining_steel": round(rem_steel, 4),
        "remaining_sand": round(rem_sand, 2),
        "remaining_bricks": round(rem_bricks, 0),
        "remaining_sqft": round(remaining_sqft, 0),
        "forecasted_cost": round(forecasted_cost, 0),
        "completion_percent": round(avg_progress, 1)
    }


# Ensure DB tables are up to date even if old DB exists
def ensure_tables():
    """Run CREATE TABLE IF NOT EXISTS for any new tables added after initial deploy."""
    with sqlite3.connect(DB_PATH) as db:
        db.executescript(SCHEMA)
        db.commit()
        db.execute("CREATE TABLE IF NOT EXISTS enquiries (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT, phone TEXT NOT NULL, message TEXT, status TEXT DEFAULT 'pending', notes TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.commit()
        existing_tasks = [r[1] for r in db.execute("PRAGMA table_info(tasks)").fetchall()]
        if 'materials' not in existing_tasks:
            db.execute("ALTER TABLE tasks ADD COLUMN materials TEXT DEFAULT '[]'")
            db.commit()

def get_db():
    if "db" not in g:
        g.db=sqlite3.connect(DB_PATH); g.db.row_factory=sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db=g.pop("db",None)
    if db: db.close()

def query(sql,args=(),one=False):
    cur=get_db().execute(sql,args); rv=cur.fetchall()
    return (rv[0] if rv else None) if one else rv

def execute(sql,args=()):
    db=get_db(); cur=db.execute(sql,args); db.commit(); return cur.lastrowid

def hash_pw(pw): return hashlib.sha256(pw.encode()).hexdigest()
def check_pw(p,h): return hashlib.sha256(p.encode()).hexdigest()==h
def allowed_file(fn): return '.' in fn and fn.rsplit('.',1)[1].lower() in ALLOWED_EXT

def format_inr(val):
    val = float(val or 0)
    if val >= 10000000:
        return f"₹{val/10000000:.2f} Cr"
    elif val >= 100000:
        return f"₹{val/100000:.2f} Lakh"
    else:
        return f"₹{val:,.0f}"

app.add_template_global(format_inr, 'format_inr')

SCHEMA="""
CREATE TABLE IF NOT EXISTS site_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    report_date TEXT NOT NULL,
    work_done TEXT,
    workers_present INTEGER DEFAULT 0,
    workers_required INTEGER DEFAULT 0,
    cement_used REAL DEFAULT 0,
    cement_required REAL DEFAULT 0,
    steel_used REAL DEFAULT 0,
    steel_required REAL DEFAULT 0,
    sand_used REAL DEFAULT 0,
    sand_required REAL DEFAULT 0,
    bricks_used REAL DEFAULT 0,
    bricks_required REAL DEFAULT 0,
    task_id INTEGER,
    task_progress_sqft REAL DEFAULT 0,
    issues TEXT,
    next_day_plan TEXT,
    weather TEXT,
    notes TEXT,
    calculated_cost REAL DEFAULT 0,
    approved_cost REAL DEFAULT 0,
    approval_status TEXT DEFAULT 'pending',
    pm_notes TEXT,
    approved_by INTEGER,
    approved_at TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS gallery_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT,
    filename TEXT,
    youtube_url TEXT,
    media_type TEXT DEFAULT 'image',
    category TEXT DEFAULT 'Work',
    uploaded_by INTEGER NOT NULL,
    is_featured INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS brochures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT,
    filename TEXT NOT NULL,
    category TEXT DEFAULT 'General',
    uploaded_by INTEGER NOT NULL,
    is_active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,role TEXT DEFAULT 'client',phone TEXT DEFAULT '',company TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,client_id INTEGER NOT NULL,manager_id INTEGER,budget REAL DEFAULT 0,spent REAL DEFAULT 0,progress INTEGER DEFAULT 0,status TEXT DEFAULT 'on_track',start_date TEXT,end_date TEXT,planned_end TEXT,location TEXT,category TEXT,description TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,sqft REAL DEFAULT 0,floors INTEGER DEFAULT 1,quality_standard TEXT DEFAULT 'Standard');
CREATE TABLE IF NOT EXISTS project_members(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,user_id INTEGER NOT NULL,UNIQUE(project_id,user_id));
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,category TEXT,description TEXT,amount REAL,expense_date TEXT,vendor TEXT,status TEXT DEFAULT 'pending',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,name TEXT,progress INTEGER DEFAULT 0,status TEXT DEFAULT 'not_started',start_date TEXT,end_date TEXT,trade TEXT,materials TEXT DEFAULT '[]',total_sqft REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS risks(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,title TEXT,severity TEXT,probability INTEGER,impact INTEGER,description TEXT,mitigation TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS site_media(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,uploaded_by INTEGER NOT NULL,filename TEXT NOT NULL,original_name TEXT,media_type TEXT DEFAULT 'image',caption TEXT,location_tag TEXT,task_id INTEGER,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,media_id INTEGER,user_id INTEGER NOT NULL,comment TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS daily_reports(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,submitted_by INTEGER NOT NULL,report_date TEXT NOT NULL,work_done TEXT,next_day_plan TEXT,issues TEXT,status TEXT DEFAULT 'pending',reviewed_by INTEGER,review_note TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS report_materials(id INTEGER PRIMARY KEY AUTOINCREMENT,report_id INTEGER NOT NULL,material TEXT NOT NULL,quantity REAL,unit TEXT,notes TEXT);
CREATE TABLE IF NOT EXISTS gallery(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,description TEXT,filename TEXT,youtube_url TEXT,media_type TEXT DEFAULT 'image',uploaded_by INTEGER NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS enquiries(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT, phone TEXT NOT NULL, message TEXT, status TEXT DEFAULT 'pending', notes TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""

def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.executescript(SCHEMA)
        if db.execute("SELECT COUNT(*) FROM users").fetchone()[0]>0: return
        users=[("Admin User","admin@smartbuild.com",hash_pw("admin123"),"admin","9900000001","SmartBuild"),
               ("Oberoi Infra","client@oberoi.com",hash_pw("client123"),"client","9900000002","Oberoi Infra Pvt Ltd"),
               ("Horizon Builders","client@horizon.com",hash_pw("client123"),"client","9900000003","Horizon Builders"),
               ("Sanjay Rao","pm@smartbuild.com",hash_pw("pm123"),"project_manager","9900000004","SmartBuild"),
               ("Priya Kapoor","engineer@smartbuild.com",hash_pw("eng123"),"civil_engineer","9900000005","SmartBuild"),
               ("Rajan Nair","site@smartbuild.com",hash_pw("site123"),"site_engineer","9900000006","SmartBuild"),
               ("Meena Sharma","reception@smartbuild.com",hash_pw("rec123"),"receptionist","9900000007","SmartBuild")]
        db.executemany("INSERT INTO users(name,email,password,role,phone,company) VALUES(?,?,?,?,?,?)",users)
        projs=[("Metro Tower Phase 3",2,4,42000000,19800000,68,"on_track","2025-01-10","2025-11-15","2025-11-15","Bengaluru","Commercial","42-floor mixed-use tower in central Bengaluru"),
               ("Harbor Bridge Retrofit",2,4,18500000,19800000,45,"at_risk","2025-03-01","2025-08-21","2025-08-12","Chennai Port","Infrastructure","Structural retrofit of 120-year-old harbor bridge"),
               ("Green Valley Residential",3,4,15000000,8200000,38,"on_track","2025-02-01","2025-11-28","2025-12-01","Mysuru","Residential","280-unit affordable housing complex"),
               ("Industrial Park B2",3,4,9000000,4100000,22,"delayed","2025-04-01","2025-10-18","2025-09-30","Tumakuru","Industrial","Phase 2 industrial warehousing and logistics hub")]
        db.executemany("INSERT INTO projects(name,client_id,manager_id,budget,spent,progress,status,start_date,end_date,planned_end,location,category,description) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",projs)
        for pid in range(1,5):
            for uid in [4,5,6]: db.execute("INSERT OR IGNORE INTO project_members(project_id,user_id) VALUES(?,?)",(pid,uid))
        tnames=["Foundation Pour","Steel Erection","Core Wall","Facade Cladding","MEP Rough-in","Internal Partitions","Roofing","Finishing Works"]
        trades=["Civil","Structural","Civil","Envelope","MEP","Finishes","Envelope","Finishes"]
        sts=["complete","in_progress","in_progress","at_risk","in_progress","not_started","not_started","not_started"]
        for pid,base in [(1,68),(2,45),(3,38),(4,22)]:
            for i,(tn,tr,st) in enumerate(zip(tnames,trades,sts)):
                pct=max(0,min(100,base-i*8))
                db.execute("INSERT INTO tasks(project_id,name,progress,status,start_date,end_date,trade) VALUES(?,?,?,?,?,?,?)",(pid,tn,pct,st if pct>0 else "not_started",f"2025-0{min(i+1,9)}-10",f"2025-0{min(i+2,9)}-25",tr))
        import random; random.seed(42)
        cats=["Civil Works","Steel Structure","MEP Systems","Finishes","Equipment","Labour"]
        for pid in range(1,5):
            for i in range(8):
                amt=random.randint(200000,2000000)
                db.execute("INSERT INTO expenses(project_id,category,description,amount,expense_date,vendor,status) VALUES(?,?,?,?,?,?,?)",(pid,random.choice(cats),f"Work package {i+1}",amt,f"2025-0{random.randint(1,4)}-{random.randint(10,28)}",f"Vendor {random.randint(1,10)}",random.choice(["approved","pending","approved","approved"])))
        risks_data=[(2,"Foundation pour delay","high",75,85,"Monsoon onset predicted 6 days early.","Fast-track pre-pour prep."),(2,"Steel supply constraint","high",80,70,"Primary vendor sold out Jul-Aug.","Alternate vendor at +8%."),(1,"Subcontractor manpower","medium",60,55,"Electrical sub 15% understaffed.","Onboard secondary."),(4,"Permit renewal delay","medium",55,60,"Environmental clearance pending.","Engage consultant."),(3,"Concrete mix design","low",30,40,"Lab results marginal on 28-day spec.","Adjust admixture.")]
        db.executemany("INSERT INTO risks(project_id,title,severity,probability,impact,description,mitigation) VALUES(?,?,?,?,?,?,?)",risks_data)
        db.commit()
    print("SmartBuild DB ready")

def login_required(f):
    from functools import wraps
    @wraps(f)
    def dec(*a,**kw):
        if "user_id" not in session: return redirect(url_for("login"))
        return f(*a,**kw)
    return dec

def roles_required(*roles):
    def decorator(f):
        from functools import wraps
        @wraps(f)
        def dec(*a,**kw):
            if session.get("role") not in roles: flash("Access denied.","error"); return redirect(url_for("login"))
            return f(*a,**kw)
        return dec
    return decorator

def current_user():
    uid=session.get("user_id")
    return query("SELECT * FROM users WHERE id=?",(uid,),one=True) if uid else None

def get_user_projects():
    uid=session.get("user_id"); role=session.get("role")
    if role=="admin":
        res = query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id")
    elif role=="client":
        res = query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id WHERE p.client_id=?",(uid,))
    else:
        res = query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id JOIN project_members pm ON pm.project_id=p.id WHERE pm.user_id=?",(uid,))
    
    projects = []
    for r in (res or []):
        p = dict(r)
        rep_costs = query("SELECT SUM(calculated_cost) AS total FROM site_reports WHERE project_id=?", (p['id'],), one=True)
        rep_total = rep_costs['total'] if rep_costs['total'] is not None else 0.0
        if rep_total > 0:
            p['spent'] = rep_total
        projects.append(p)
    return projects

# PUBLIC
@app.route("/")
def index():
    gallery=query("SELECT * FROM gallery ORDER BY created_at DESC LIMIT 6")
    return render_template("public/index.html",gallery=gallery)

@app.route("/about")
def about(): return render_template("public/about.html")
@app.route("/services")
def services(): return render_template("public/services.html")
@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()
        message = request.form.get("message", "").strip()
        
        if not name or not phone:
            flash("Name and Phone Number are required fields.", "error")
            return redirect(url_for("contact"))
            
        execute("INSERT INTO enquiries (name, email, phone, message) VALUES (?, ?, ?, ?)", (name, email, phone, message))
        flash("Your inquiry has been submitted! Our receptionist will call you back shortly.", "success")
        return redirect(url_for("contact"))
        
    return render_template("public/contact.html")
@app.route("/gallery")
def gallery_page():
    items=query("SELECT g.*,u.name AS uploader FROM gallery_items g JOIN users u ON g.uploaded_by=u.id ORDER BY g.created_at DESC")
    items_list=[dict(i) for i in items]
    return render_template("public/gallery.html",items=items_list,
        items_json=json.dumps(items_list))
@app.route("/estimate")
def public_estimate(): return render_template("public/estimate.html")

ROLE_REDIRECTS={"admin":"admin_dashboard","project_manager":"pm_dashboard","site_engineer":"se_dashboard","civil_engineer":"ce_dashboard","client":"client_dashboard","receptionist":"reception_dashboard"}

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip(); pw=request.form.get("password","")
        user=query("SELECT * FROM users WHERE email=?",(email,),one=True)
        if user and check_pw(pw,user["password"]):
            session["user_id"]=user["id"]; session["role"]=user["role"]; session["name"]=user["name"]
            return redirect(url_for(ROLE_REDIRECTS.get(user["role"],"client_dashboard")))
        flash("Invalid email or password.","error")
    return render_template("auth/login.html")

@app.route("/logout")
def logout(): session.clear(); return redirect(url_for("index"))

# ADMIN
@app.route("/admin/dashboard")
@login_required
@roles_required("admin")
def admin_dashboard():
    projects=get_user_projects()
    clients=query("SELECT * FROM users WHERE role='client' ORDER BY name")
    staff=query("SELECT * FROM users WHERE role NOT IN ('client','admin') ORDER BY role,name")
    return render_template("admin/dashboard.html",projects=projects,clients=clients,staff=staff,total_budget=sum(p["budget"] for p in projects),total_spent=sum(p["spent"] for p in projects),user=current_user())

# CLIENTS CRUD
@app.route("/admin/clients")
@login_required
@roles_required("admin","receptionist")
def admin_clients():
    clients=query("SELECT * FROM users WHERE role='client' ORDER BY created_at DESC")
    result=[{"client":c,"projects":query("SELECT * FROM projects WHERE client_id=?",(c["id"],)),"project_count":0,"total_value":0} for c in clients]
    for r in result: r["project_count"]=len(r["projects"]); r["total_value"]=sum(p["budget"] for p in r["projects"])
    return render_template("admin/clients.html",clients_data=result,user=current_user())

@app.route("/admin/client/<int:cid>/edit")
@login_required
@roles_required("admin","receptionist")
def admin_client_edit(cid):
    client=query("SELECT * FROM users WHERE id=? AND role='client'",(cid,),one=True)
    if not client: flash("Client not found.","error"); return redirect(url_for("admin_clients"))
    projs=query("SELECT * FROM projects WHERE client_id=?",(cid,))
    return render_template("admin/client_edit.html",client=client,projects=projs,user=current_user())

@app.route("/api/admin/client/add",methods=["POST"])
@login_required
@roles_required("admin","receptionist")
def api_add_client():
    d=request.get_json() or {}
    if not d.get("name") or not d.get("email"): return jsonify({"success":False,"error":"Name and email required."})
    if query("SELECT id FROM users WHERE email=?",(d["email"],),one=True): return jsonify({"success":False,"error":"Email already registered."})
    uid=execute("INSERT INTO users(name,email,password,role,phone,company) VALUES(?,?,?,?,?,?)",(d["name"],d["email"],hash_pw(d.get("password","client123")),"client",d.get("phone",""),d.get("company","")))
    return jsonify({"success":True,"id":uid})

@app.route("/api/admin/client/<int:cid>/update",methods=["POST"])
@login_required
@roles_required("admin","receptionist")
def api_update_client(cid):
    d=request.get_json() or {}
    execute("UPDATE users SET name=?,email=?,phone=?,company=? WHERE id=?",(d["name"],d["email"],d.get("phone",""),d.get("company",""),cid))
    if d.get("password"): execute("UPDATE users SET password=? WHERE id=?",(hash_pw(d["password"]),cid))
    return jsonify({"success":True})

@app.route("/api/admin/client/<int:cid>/delete",methods=["POST"])
@login_required
@roles_required("admin")
def api_delete_client(cid):
    projs=query("SELECT id FROM projects WHERE client_id=?",(cid,))
    if projs: return jsonify({"success":False,"error":f"Client has {len(projs)} project(s). Remove projects first."})
    execute("DELETE FROM users WHERE id=? AND role='client'",(cid,))
    return jsonify({"success":True})

# STAFF CRUD
@app.route("/admin/staff")
@login_required
@roles_required("admin")
def admin_staff():
    staff=query("SELECT * FROM users WHERE role NOT IN ('client','admin') ORDER BY role,name")
    return render_template("admin/staff.html",staff=staff,user=current_user())

@app.route("/api/admin/staff/add",methods=["POST"])
@login_required
@roles_required("admin")
def api_add_staff():
    d=request.get_json() or {}
    if not d.get("name") or not d.get("email"): return jsonify({"success":False,"error":"Name and email required."})
    if query("SELECT id FROM users WHERE email=?",(d["email"],),one=True): return jsonify({"success":False,"error":"Email exists."})
    uid=execute("INSERT INTO users(name,email,password,role,phone,company) VALUES(?,?,?,?,?,?)",(d["name"],d["email"],hash_pw(d.get("password","pass123")),d["role"],d.get("phone",""),d.get("company","SmartBuild")))
    return jsonify({"success":True,"id":uid})

@app.route("/api/admin/staff/<int:uid>/update",methods=["POST"])
@login_required
@roles_required("admin")
def api_update_staff(uid):
    d=request.get_json() or {}
    execute("UPDATE users SET name=?,email=?,role=?,phone=? WHERE id=?",(d["name"],d["email"],d["role"],d.get("phone",""),uid))
    if d.get("password"): execute("UPDATE users SET password=? WHERE id=?",(hash_pw(d["password"]),uid))
    return jsonify({"success":True})

@app.route("/api/admin/staff/<int:uid>/delete",methods=["POST"])
@login_required
@roles_required("admin")
def api_delete_staff(uid):
    execute("DELETE FROM project_members WHERE user_id=?",(uid,))
    execute("DELETE FROM users WHERE id=? AND role NOT IN ('admin','client')",(uid,))
    return jsonify({"success":True})

# PROJECTS
@app.route("/admin/projects")
@login_required
@roles_required("admin","project_manager","receptionist")
def admin_projects():
    res=query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id ORDER BY p.created_at DESC")
    projects = []
    for r in (res or []):
        p = dict(r)
        rep_costs = query("SELECT SUM(calculated_cost) AS total FROM site_reports WHERE project_id=?", (p['id'],), one=True)
        rep_total = rep_costs['total'] if rep_costs['total'] is not None else 0.0
        if rep_total > 0:
            p['spent'] = rep_total
        projects.append(p)
    clients=query("SELECT * FROM users WHERE role='client' ORDER BY name")
    managers=query("SELECT * FROM users WHERE role='project_manager' ORDER BY name")
    return render_template("admin/projects.html",projects=projects,clients=clients,managers=managers,user=current_user())

@app.route("/admin/project/<int:pid>")
@login_required
@roles_required("admin","project_manager","civil_engineer","site_engineer","receptionist")
def admin_project_detail(pid):
    project=query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id WHERE p.id=?",(pid,),one=True)
    if project:
        project = dict(project)
        total_calculated = query("SELECT SUM(calculated_cost) as s FROM site_reports WHERE project_id=?", (pid,), one=True)
        report_spent = float(total_calculated['s'] or 0) if total_calculated else 0.0
        if report_spent > 0:
            project['total_spent'] = report_spent
        else:
            project['total_spent'] = float(project.get('spent') or 0)
        project['formatted_budget'] = format_inr(project['budget'])
        project['formatted_spent'] = format_inr(project['total_spent'])
    media=query("SELECT m.*,u.name AS uploader FROM site_media m JOIN users u ON m.uploaded_by=u.id WHERE m.project_id=? ORDER BY m.created_at DESC",(pid,))
    members=query("SELECT u.* FROM users u JOIN project_members pm ON pm.user_id=u.id WHERE pm.project_id=?",(pid,))
    all_staff=query("SELECT * FROM users WHERE role NOT IN ('client','admin') ORDER BY role,name")
    reports=query("SELECT dr.*,u.name AS submitter FROM daily_reports dr JOIN users u ON dr.submitted_by=u.id WHERE dr.project_id=? ORDER BY dr.report_date DESC LIMIT 10",(pid,))
    return render_template("admin/project_detail.html",project=project,media=media,members=members,all_staff=all_staff,reports=reports,user=current_user())

@app.route("/api/admin/project/add",methods=["POST"])
@login_required
@roles_required("admin","project_manager","receptionist")
def api_add_project():
    d=request.get_json() or {}
    pid=execute("INSERT INTO projects(name,client_id,manager_id,budget,spent,progress,status,start_date,end_date,planned_end,location,category,description,sqft,floors,quality_standard) VALUES(?,?,?,?,0,0,'on_track',?,?,?,?,?,?,?,?,?)",
        (d["name"],int(d["client_id"]),d.get("manager_id") or None,float(d["budget"]),d["start_date"],d["end_date"],d["end_date"],d.get("location",""),d.get("category","Residential"),d.get("description",""),
         float(d.get("sqft", 0)), int(d.get("floors", 1)), d.get("quality_standard", "Standard")))
    if d.get("manager_id"): execute("INSERT OR IGNORE INTO project_members(project_id,user_id) VALUES(?,?)",(pid,int(d["manager_id"])))
    return jsonify({"success":True,"id":pid})

@app.route("/api/admin/project/<int:pid>/update",methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_update_project(pid):
    d=request.get_json() or {}
    execute("UPDATE projects SET name=?,budget=?,status=?,location=?,category=?,description=?,planned_end=? WHERE id=?",(d["name"],float(d["budget"]),d["status"],d["location"],d["category"],d["description"],d["planned_end"],pid))
    return jsonify({"success":True})

@app.route("/api/admin/project/<int:pid>/delete",methods=["POST"])
@login_required
@roles_required("admin")
def api_delete_project(pid):
    for tbl in ["tasks","expenses","risks","site_media","comments","daily_reports","project_members"]:
        execute(f"DELETE FROM {tbl} WHERE project_id=?",(pid,))
    execute("DELETE FROM projects WHERE id=?",(pid,))
    return jsonify({"success":True})

@app.route("/api/admin/project/<int:pid>/update-progress",methods=["POST"])
@login_required
@roles_required("admin","project_manager","site_engineer")
def api_update_progress(pid):
    d=request.get_json() or {}
    execute("UPDATE projects SET progress=?,status=? WHERE id=?",(int(d["progress"]),d["status"],pid))
    return jsonify({"success":True})

@app.route("/admin/project/<int:pid>/update")
@login_required
@roles_required("admin","project_manager","site_engineer")
def admin_update_project(pid):
    project=query("SELECT * FROM projects WHERE id=?",(pid,),one=True)
    tasks=query("SELECT * FROM tasks WHERE project_id=?",(pid,))
    return render_template("admin/update_progress.html",project=project,tasks=tasks,user=current_user())

# EXPENSES CRUD
@app.route("/admin/expenses")
@login_required
@roles_required("admin","project_manager","receptionist")
def admin_expenses():
    pid=request.args.get("project_id","")
    expenses=query("SELECT e.*,p.name AS project_name FROM expenses e JOIN projects p ON e.project_id=p.id"+(" WHERE e.project_id=?" if pid else "")+" ORDER BY e.created_at DESC LIMIT 100",(pid,) if pid else ())
    projects=query("SELECT * FROM projects ORDER BY name")
    return render_template("admin/expenses.html",expenses=expenses,projects=projects,selected_pid=pid,user=current_user())

@app.route("/api/admin/expense/add",methods=["POST"])
@login_required
@roles_required("admin","project_manager","receptionist")
def api_add_expense():
    d=request.get_json() or {}
    eid=execute("INSERT INTO expenses(project_id,category,description,amount,expense_date,vendor,status) VALUES(?,?,?,?,?,?,'approved')",(int(d["project_id"]),d["category"],d["description"],float(d["amount"]),d["date"],d.get("vendor","")))
    execute("UPDATE projects SET spent=spent+? WHERE id=?",(float(d["amount"]),int(d["project_id"])))
    return jsonify({"success":True,"id":eid})

@app.route("/api/admin/expense/<int:eid>/update",methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_update_expense(eid):
    d=request.get_json() or {}
    old=query("SELECT * FROM expenses WHERE id=?",(eid,),one=True)
    if not old: return jsonify({"success":False,"error":"Not found"})
    execute("UPDATE expenses SET category=?,description=?,amount=?,expense_date=?,vendor=?,status=? WHERE id=?",(d["category"],d["description"],float(d["amount"]),d["date"],d.get("vendor",""),d.get("status","pending"),eid))
    diff=float(d["amount"])-old["amount"]
    if diff!=0: execute("UPDATE projects SET spent=spent+? WHERE id=?",(diff,old["project_id"]))
    return jsonify({"success":True})

@app.route("/api/admin/expense/<int:eid>/delete",methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_delete_expense(eid):
    old=query("SELECT * FROM expenses WHERE id=?",(eid,),one=True)
    if not old: return jsonify({"success":False,"error":"Not found"})
    execute("UPDATE projects SET spent=MAX(0,spent-?) WHERE id=?",(old["amount"],old["project_id"]))
    execute("DELETE FROM expenses WHERE id=?",(eid,))
    return jsonify({"success":True})

@app.route("/api/admin/expense/<int:eid>/approve",methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_approve_expense(eid):
    execute("UPDATE expenses SET status='approved' WHERE id=?",(eid,))
    return jsonify({"success":True})

# OTHER ADMIN
@app.route("/admin/risks")
@login_required
@roles_required("admin","project_manager","civil_engineer","site_engineer")
def admin_risks():
    risks=query("SELECT r.*,p.name AS project_name FROM risks r JOIN projects p ON r.project_id=p.id ORDER BY CASE r.severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END")
    return render_template("admin/risks.html",risks=risks,user=current_user())

@app.route("/admin/material-prices")
@login_required
@roles_required("admin")
def admin_material_prices():
    return render_template(
        "admin/material_prices.html",
        material_rates=MATERIAL_RATES,
        material_norms=MATERIAL_NORMS_PER_SQFT,
        user=current_user()
    )

@app.route("/api/admin/material-prices/update", methods=["POST"])
@login_required
@roles_required("admin")
def api_update_material_prices():
    d = request.get_json() or {}
    rates = d.get("rates", {})
    norms = d.get("norms", {})
    if not rates and not norms:
        return jsonify({"success": False, "error": "No data provided."})
    for key, val in rates.items():
        if key in MATERIAL_RATES:
            try:
                MATERIAL_RATES[key] = float(val)
            except (ValueError, TypeError):
                pass
    for key, val in norms.items():
        if key in MATERIAL_NORMS_PER_SQFT:
            try:
                MATERIAL_NORMS_PER_SQFT[key] = float(val)
            except (ValueError, TypeError):
                pass
    return jsonify({"success": True})

@app.route("/admin/ai-tools")
@login_required
@roles_required("admin","project_manager","civil_engineer","site_engineer")
def admin_ai_tools():
    return render_template("admin/ai_tools.html",projects=query("SELECT * FROM projects"),user=current_user())

@app.route("/admin/analytics")
@login_required
@roles_required("admin","project_manager")
def admin_analytics():
    return render_template("admin/analytics.html",projects=query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id"),user=current_user())

@app.route("/admin/search")
@login_required
@roles_required("admin","project_manager","receptionist")
def admin_search():
    q=request.args.get("q","").strip(); status=request.args.get("status",""); cat=request.args.get("category","")
    projects=[]
    if q or status or cat:
        sql="SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id WHERE 1=1"; args=[]
        if q: sql+=" AND (p.name LIKE ? OR p.location LIKE ? OR p.description LIKE ?)"; args+=[f"%{q}%"]*3
        if status: sql+=" AND p.status=?"; args.append(status)
        if cat: sql+=" AND p.category=?"; args.append(cat)
        projects=query(sql,args)
    clients=query("SELECT * FROM users WHERE role='client' ORDER BY name")
    return render_template("admin/search.html",projects=projects,q=q,status=status,category=cat,clients=clients,user=current_user())

@app.route("/admin/project/<int:pid>/report")
@login_required
@roles_required("admin","project_manager","client","receptionist")
def project_report(pid):
    uid=session["user_id"]; role=session["role"]
    if role=="client":
        project=query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id WHERE p.id=? AND p.client_id=?",(pid,uid),one=True)
    else:
        project=query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id WHERE p.id=?",(pid,),one=True)
    if not project: flash("Access denied.","error"); return redirect(url_for("admin_dashboard"))
    tasks=query("SELECT * FROM tasks WHERE project_id=?",(pid,))
    expenses=query("SELECT * FROM expenses WHERE project_id=? ORDER BY expense_date DESC",(pid,))
    risks=query("SELECT * FROM risks WHERE project_id=? ORDER BY CASE severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END",(pid,))
    media=query("SELECT m.*,u.name AS uploader FROM site_media m JOIN users u ON m.uploaded_by=u.id WHERE m.project_id=? AND m.media_type='image' ORDER BY m.created_at DESC LIMIT 6",(pid,))
    reports=query("SELECT dr.*,u.name AS submitter FROM daily_reports dr JOIN users u ON dr.submitted_by=u.id WHERE dr.project_id=? ORDER BY dr.report_date DESC LIMIT 5",(pid,))
    return render_template("admin/report.html",project=project,tasks=tasks,expenses=expenses,risks=risks,media=media,reports=reports,exp_total=sum(e["amount"] for e in expenses),generated_at=datetime.now().strftime("%d %B %Y, %H:%M"),user=current_user())

# GALLERY
@app.route("/admin/gallery")
@login_required
@roles_required("admin","receptionist","project_manager")
def admin_gallery():
    items=query("SELECT g.*,u.name AS uploader FROM gallery_items g JOIN users u ON g.uploaded_by=u.id ORDER BY g.created_at DESC")
    return render_template("admin/gallery.html",items=items,user=current_user())

@app.route("/admin/gallery/upload",methods=["POST"])
@login_required
@roles_required("admin","receptionist","project_manager")
def gallery_upload():
    title=request.form.get("title",""); desc=request.form.get("description",""); yt=request.form.get("youtube_url","").strip(); f=request.files.get("media_file")
    if yt:
        execute("INSERT INTO gallery_items(title,description,youtube_url,media_type,uploaded_by) VALUES(?,?,?,'video',?)",(title,desc,yt,session["user_id"]))
        flash("YouTube video added!","success")
    elif f and f.filename and allowed_file(f.filename):
        ext=f.filename.rsplit(".",1)[1].lower(); nm=f"{uuid.uuid4().hex}.{ext}"
        f.save(os.path.join(UPLOAD_DIR,nm))
        execute("INSERT INTO gallery_items(title,description,filename,media_type,uploaded_by) VALUES(?,?,?,'image',?)",(title,desc,nm,session["user_id"]))
        flash("Image added to gallery!","success")
    else: flash("Please upload an image or provide a YouTube URL.","error")
    return redirect(url_for("admin_gallery"))

@app.route("/admin/gallery/<int:gid>/delete",methods=["POST"])
@login_required
@roles_required("admin","receptionist","project_manager")
def gallery_delete(gid):
    item=query("SELECT * FROM gallery WHERE id=?",(gid,),one=True)
    if item and item["filename"]:
        fp=os.path.join(UPLOAD_DIR,item["filename"])
        if os.path.exists(fp): os.remove(fp)
    execute("DELETE FROM gallery_items WHERE id=?",(gid,))
    flash("Deleted.","success")
    return redirect(url_for("admin_gallery"))

# DAILY REPORTS
@app.route("/se/dashboard")
@login_required
@roles_required("site_engineer")
def se_dashboard(): return render_template("se/dashboard.html",projects=get_user_projects(),user=current_user())

@app.route("/se/project/<int:pid>")
@login_required
@roles_required("site_engineer","admin","project_manager")
def se_project(pid):
    project=query("SELECT * FROM projects WHERE id=?",(pid,),one=True)
    tasks=query("SELECT * FROM tasks WHERE project_id=?",(pid,))
    media=query("SELECT m.*,u.name AS uploader FROM site_media m JOIN users u ON m.uploaded_by=u.id WHERE m.project_id=? ORDER BY m.created_at DESC",(pid,))
    reports=query("SELECT dr.*,u.name AS submitter FROM daily_reports dr JOIN users u ON dr.submitted_by=u.id WHERE dr.project_id=? ORDER BY dr.report_date DESC",(pid,))
    return render_template("se/upload.html",project=project,tasks=tasks,media=media,reports=reports,user=current_user())

@app.route("/se/upload/<int:pid>",methods=["POST"])
@login_required
@roles_required("site_engineer","admin","project_manager")
def se_upload(pid):
    files=request.files.getlist("media_files"); caption=request.form.get("caption",""); loc=request.form.get("location_tag",""); tid=request.form.get("task_id") or None
    n=0
    for f in files:
        if f and f.filename and allowed_file(f.filename):
            ext=f.filename.rsplit(".",1)[1].lower(); nm=f"{uuid.uuid4().hex}.{ext}"; mt="video" if ext in {"mp4","mov","avi","mkv"} else "image"
            f.save(os.path.join(UPLOAD_DIR,nm))
            execute("INSERT INTO site_media(project_id,uploaded_by,filename,original_name,media_type,caption,location_tag,task_id) VALUES(?,?,?,?,?,?,?,?)",(pid,session["user_id"],nm,f.filename,mt,caption,loc,tid)); n+=1
    if n:
        flash(f"{n} file(s) uploaded successfully!","success")
    else:
        flash("No valid files found. Please select JPG, PNG, MP4 or similar files.","error")
    return redirect(url_for("se_project",pid=pid))



@app.route("/pm/report/<int:rid>/review",methods=["POST"])
@login_required
@roles_required("project_manager","admin")
def pm_review_report(rid):
    d=request.get_json() or {}
    execute("UPDATE daily_reports SET status=?,reviewed_by=?,review_note=? WHERE id=?",(d["status"],session["user_id"],d.get("note",""),rid))
    return jsonify({"success":True})

# PM
@app.route("/pm/dashboard")
@login_required
@roles_required("project_manager")
def pm_dashboard():
    projects=get_user_projects()
    pending=query("SELECT dr.*,p.name AS project_name,u.name AS submitter FROM daily_reports dr JOIN projects p ON dr.project_id=p.id JOIN users u ON dr.submitted_by=u.id WHERE dr.status='pending' ORDER BY dr.report_date DESC")
    return render_template("pm/dashboard.html",projects=projects,pending_reports=pending,user=current_user())

@app.route("/pm/project/<int:pid>")
@login_required
@roles_required("project_manager","admin")
def pm_project_detail(pid):
    project=query("SELECT p.*,u.name AS client_name FROM projects p JOIN users u ON p.client_id=u.id WHERE p.id=?",(pid,),one=True)
    if project:
        project = dict(project)
        total_calculated = query("SELECT SUM(calculated_cost) as s FROM site_reports WHERE project_id=?", (pid,), one=True)
        report_spent = float(total_calculated['s'] or 0) if total_calculated else 0.0
        if report_spent > 0:
            project['total_spent'] = report_spent
        else:
            project['total_spent'] = float(project.get('spent') or 0)
        project['formatted_budget'] = format_inr(project['budget'])
        project['formatted_spent'] = format_inr(project['total_spent'])
    media=query("SELECT m.*,u.name AS uploader FROM site_media m JOIN users u ON m.uploaded_by=u.id WHERE m.project_id=? ORDER BY m.created_at DESC",(pid,))
    reports=query("SELECT dr.*,u.name AS submitter FROM daily_reports dr JOIN users u ON dr.submitted_by=u.id WHERE dr.project_id=? ORDER BY dr.report_date DESC",(pid,))
    return render_template("pm/project_detail.html",project=project,media=media,reports=reports,user=current_user())

@app.route("/pm/report/<int:rid>")
@login_required
@roles_required("project_manager","admin")
def pm_report_detail(rid):
    report=query("SELECT dr.*,u.name AS submitter,p.name AS project_name FROM daily_reports dr JOIN users u ON dr.submitted_by=u.id JOIN projects p ON dr.project_id=p.id WHERE dr.id=?",(rid,),one=True)
    materials=query("SELECT * FROM report_materials WHERE report_id=?",(rid,))
    return render_template("pm/report_detail.html",report=report,materials=materials,user=current_user())

@app.route("/pm/expenses")
@login_required
@roles_required("project_manager")
def pm_expenses():
    expenses=query("SELECT e.*,p.name AS project_name FROM expenses e JOIN projects p ON e.project_id=p.id ORDER BY e.created_at DESC LIMIT 100")
    projects=query("SELECT * FROM projects ORDER BY name")
    expenses=[dict(e) for e in expenses]
    projects=[dict(p) for p in projects]
    return render_template("pm/expenses.html",expenses=expenses,projects=projects,user=current_user())

@app.route("/pm/risks")
@login_required
@roles_required("project_manager")
def pm_risks():
    risks=query("SELECT r.*,p.name AS project_name FROM risks r JOIN projects p ON r.project_id=p.id ORDER BY CASE r.severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END")
    projects=query("SELECT * FROM projects ORDER BY name")
    risks=[dict(r) for r in risks]
    projects=[dict(p) for p in projects]
    return render_template("pm/risks.html",risks=risks,projects=projects,user=current_user())

@app.route("/pm/ai-tools")
@login_required
@roles_required("project_manager")
def pm_ai_tools():
    projects=query("SELECT * FROM projects ORDER BY name")
    return render_template("pm/ai_tools.html",projects=projects,user=current_user())

# CE
@app.route("/ce/dashboard")
@login_required
@roles_required("civil_engineer")
def ce_dashboard(): return render_template("ce/dashboard.html",projects=get_user_projects(),user=current_user())

@app.route("/ce/project/<int:pid>")
@login_required
@roles_required("civil_engineer","admin")
def ce_project(pid):
    project=query("SELECT * FROM projects WHERE id=?",(pid,),one=True)
    if not project:
        flash("Project not found", "error")
        return redirect(url_for("ce_dashboard"))
    project = dict(project)
    rep_costs = query("SELECT SUM(calculated_cost) AS total FROM site_reports WHERE project_id=?", (pid,), one=True)
    rep_total = rep_costs['total'] if rep_costs['total'] is not None else 0
    if rep_total > 0:
        project['total_spent'] = rep_total
    else:
        project['total_spent'] = project['spent']
    project['formatted_budget'] = format_inr(project['budget'])
    project['formatted_spent'] = format_inr(project['total_spent'])
    risks=query("SELECT * FROM risks WHERE project_id=? ORDER BY CASE severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END",(pid,))
    tasks=query("SELECT * FROM tasks WHERE project_id=?",(pid,))
    return render_template("ce/project.html",project=project,risks=risks,tasks=tasks,user=current_user())

# RECEPTIONIST
@app.route("/reception/dashboard")
@login_required
@roles_required("receptionist")
def reception_dashboard():
    recent_items   = query("SELECT * FROM gallery_items ORDER BY created_at DESC LIMIT 8")
    gallery_count  = len(query("SELECT id FROM gallery_items"))
    photo_count    = len(query("SELECT id FROM gallery_items WHERE media_type='image'"))
    video_count    = len(query("SELECT id FROM gallery_items WHERE youtube_url IS NOT NULL AND youtube_url!=''"))
    brochure_count = len(query("SELECT id FROM brochures WHERE is_active=1"))
    enquiries      = query("SELECT * FROM enquiries ORDER BY created_at DESC")
    
    return render_template("reception/dashboard.html",
        recent_items=recent_items, gallery_count=gallery_count,
        photo_count=photo_count, video_count=video_count,
        brochure_count=brochure_count, enquiries=enquiries, user=current_user())

@app.route("/api/reception/enquiry/<int:eid>/update-status", methods=["POST"])
@login_required
@roles_required("receptionist", "admin")
def api_update_enquiry_status(eid):
    data = request.get_json() or {}
    status = data.get("status", "pending")
    notes = data.get("notes", "")
    execute("UPDATE enquiries SET status=?, notes=? WHERE id=?", (status, notes, eid))
    return jsonify({"success": True})

# CLIENT
@app.route("/client/dashboard")
@login_required
@roles_required("client")
def client_dashboard(): return render_template("client/dashboard.html",projects=get_user_projects(),user=current_user())

@app.route("/client/project/<int:pid>")
@login_required
@roles_required("client","admin")
def client_project_detail(pid):
    uid=session["user_id"]; role=session["role"]
    project=query("SELECT * FROM projects WHERE id=? AND client_id=?",(pid,uid),one=True) if role=="client" else query("SELECT * FROM projects WHERE id=?",(pid,),one=True)
    if not project: flash("Access denied.","error"); return redirect(url_for("client_dashboard"))
    if project:
        project = dict(project)
        total_calculated = query("SELECT SUM(calculated_cost) as s FROM site_reports WHERE project_id=?", (pid,), one=True)
        report_spent = float(total_calculated['s'] or 0) if total_calculated else 0.0
        if report_spent > 0:
            project['total_spent'] = report_spent
        else:
            project['total_spent'] = float(project.get('spent') or 0)
        project['formatted_budget'] = format_inr(project['budget'])
        project['formatted_spent'] = format_inr(project['total_spent'])
    media=query("SELECT m.*,u.name AS uploader FROM site_media m JOIN users u ON m.uploaded_by=u.id WHERE m.project_id=? ORDER BY m.created_at DESC",(pid,))
    comments=query("SELECT c.*,u.name AS commenter,u.role AS commenter_role FROM comments c JOIN users u ON c.user_id=u.id WHERE c.project_id=? ORDER BY c.created_at DESC",(pid,))
    tasks=query("SELECT * FROM tasks WHERE project_id=?",(pid,))
    return render_template("client/project_detail.html",project=project,media=media,comments=comments,tasks=tasks,user=current_user())

@app.route("/client/comment/<int:pid>",methods=["POST"])
@login_required
def post_comment(pid):
    comment  = request.form.get("comment","").strip()
    media_id = request.form.get("media_id") or None
    if comment:
        execute("INSERT INTO comments(project_id,media_id,user_id,comment) VALUES(?,?,?,?)",(pid,media_id,session["user_id"],comment))
        flash("Comment posted!","success")
    else:
        flash("Please enter a comment.","error")
    return redirect(url_for("client_project_detail",pid=pid)+"#comments-section")

@app.route("/client/project/<int:pid>/report")
@login_required
@roles_required("client","admin")
def client_report(pid): return redirect(url_for("project_report",pid=pid))

@app.route("/uploads/<filename>")
def uploaded_file(filename): return send_from_directory(UPLOAD_DIR,filename)

# APIs
@app.route("/api/project/<int:pid>/tasks")
@login_required
def api_tasks(pid):
    tasks_raw = query("SELECT * FROM tasks WHERE project_id=?",(pid,))
    res = []
    for t in tasks_raw:
        task = dict(t)
        # Sum calculated cost of all site reports for this task
        spent_query = query("SELECT SUM(calculated_cost) AS total FROM site_reports WHERE task_id=?", (t["id"],), one=True)
        task["spent_cost"] = float(spent_query["total"] or 0) if spent_query else 0.0
        res.append(task)
    return jsonify(res)

@app.route("/api/project/<int:pid>/expenses")
@login_required
def api_expenses(pid): return jsonify([dict(e) for e in query("SELECT * FROM expenses WHERE project_id=? ORDER BY expense_date DESC",(pid,))])

@app.route("/api/project/<int:pid>/risks")
@login_required
def api_risks(pid): return jsonify([dict(r) for r in query("SELECT * FROM risks WHERE project_id=?",(pid,))])

@app.route("/api/project/<int:pid>/media")
@login_required
def api_media(pid): return jsonify([dict(m) for m in query("SELECT m.*,u.name AS uploader FROM site_media m JOIN users u ON m.uploaded_by=u.id WHERE m.project_id=? ORDER BY m.created_at DESC",(pid,))])

@app.route("/api/task/<int:tid>/update",methods=["POST"])
@login_required
@roles_required("admin","project_manager","site_engineer","civil_engineer")
def api_update_task(tid):
    d=request.get_json() or {}
    execute("UPDATE tasks SET progress=?,status=? WHERE id=?",(int(d["progress"]),d["status"],tid))
    return jsonify({"success":True})

@app.route("/api/task/add",methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_add_task():
    d=request.get_json() or {}
    materials = json.dumps(d.get("materials", []))
    tid=execute("INSERT INTO tasks(project_id,name,progress,status,start_date,end_date,trade,materials,total_sqft) VALUES(?,?,0,'not_started',?,?,?,?,?)",
        (int(d["project_id"]),d["name"],d.get("start_date",""),d.get("end_date",""),d.get("trade",""),materials,float(d.get("total_sqft",0))))
    return jsonify({"success":True,"id":tid})

@app.route("/api/risk/add",methods=["POST"])
@login_required
@roles_required("admin","project_manager","civil_engineer")
def api_add_risk():
    d=request.get_json() or {}
    rid=execute("INSERT INTO risks(project_id,title,severity,probability,impact,description,mitigation) VALUES(?,?,?,?,?,?,?)",(int(d["project_id"]),d["title"],d["severity"],int(d["probability"]),int(d["impact"]),d["description"],d["mitigation"]))
    return jsonify({"success":True,"id":rid})

@app.route("/api/risk/<int:rid>/update",methods=["POST"])
@login_required
@roles_required("admin","project_manager","civil_engineer")
def api_update_risk(rid):
    d=request.get_json() or {}
    execute("UPDATE risks SET title=?,severity=?,probability=?,impact=?,description=?,mitigation=? WHERE id=?",(d["title"],d["severity"],int(d["probability"]),int(d["impact"]),d["description"],d["mitigation"],rid))
    return jsonify({"success":True})

@app.route("/api/risk/<int:rid>/delete",methods=["POST"])
@login_required
@roles_required("admin","project_manager","civil_engineer")
def api_delete_risk(rid):
    execute("DELETE FROM risks WHERE id=?",(rid,))
    return jsonify({"success":True})

@app.route("/api/admin/project/<int:pid>/assign-member",methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_assign_member(pid):
    d=request.get_json() or {}
    execute("INSERT OR IGNORE INTO project_members(project_id,user_id) VALUES(?,?)",(pid,int(d["user_id"])))
    return jsonify({"success":True})

@app.route("/api/ai/cost-estimate",methods=["POST"])
def api_cost_estimate():
    from ml.ai_engine import predict_cost
    d=request.get_json() or {}
    return jsonify(predict_cost(float(d.get("area_sqft",5000)),d.get("category","Residential"),d.get("location","Bengaluru"),int(d.get("floors",3)),d.get("quality","Standard")))

@app.route("/api/ai/timeline",methods=["POST"])
def api_timeline():
    from ml.ai_engine import predict_timeline
    d=request.get_json() or {}
    return jsonify(predict_timeline(float(d.get("area_sqft",5000)),d.get("category","Residential"),int(d.get("floors",3)),int(d.get("workers",50))))

@app.route("/api/public/chat", methods=["POST"])
def api_public_chat():
    data = request.get_json() or {}
    message = data.get("message", "").strip().lower()
    
    if not message:
        return jsonify({"response": "Please type a question, and I'll be happy to assist you!"})
        
    if any(k in message for k in ["hello", "hi", "hey", "greetings"]):
        return jsonify({"response": "Hello! I am the SmartBuild AI Assistant. 🏗️ How can I help you with your construction plans or building inquiries today?"})
        
    if any(k in message for k in ["cost", "price", "budget", "rate", "square foot", "sqft", "sq.ft", "charge", "much"]):
        return jsonify({"response": "At SmartBuild, we offer custom turnkey construction tailored to your budget:<br><br>"
                                    "• 🏠 <b>Standard Finish</b>: ₹2,000 – ₹2,500 per sq.ft (premium brickwork, vetted structural concrete, elegant standard fittings).<br>"
                                    "• ⭐ <b>Premium Finish</b>: ₹2,800 – ₹3,500 per sq.ft (branded bath fittings, modular kitchens, custom woodwork).<br>"
                                    "• 💎 <b>Luxury Finish</b>: ₹3,800 – ₹4,500+ per sq.ft (Italian marble, smart automation, designer false ceilings, and premium MEP).<br><br>"
                                    "Try our <b>Free Estimate</b> tool in the menu to get a detailed regional calculation!"})
                                    
    if any(k in message for k in ["where", "location", "city", "cities", "bengaluru", "bangalore", "mysore", "mysuru", "tumkur", "tumakuru"]):
        return jsonify({"response": "We currently build high-end residential and commercial projects across major Indian cities:<br><br>"
                                    "• 📍 Bengaluru, Mysuru, and Tumakuru<br>"
                                    "• 📍 Chennai and Hyderabad<br>"
                                    "• 📍 Pune and Mumbai<br>"
                                    "• 📍 Delhi NCR<br><br>"
                                    "Our local site engineer and supply chain network ensures top quality in all of these zones."})
                                    
    if any(k in message for k in ["portal", "client", "login", "track", "progress", "transparent", "spent", "daily"]):
        return jsonify({"response": "Transparency is our signature edge! 🤝 Every SmartBuild client gets exclusive credentials to their own secure portal. You can:<br><br>"
                                    "1. View <b>live budget spending</b> updated daily.<br>"
                                    "2. Track <b>active milestones</b> and schedule completion graphs.<br>"
                                    "3. Scroll through <b>daily site photos</b> and structural test certifications uploaded direct from our engineers.<br>"
                                    "4. Access all legal blueprints and invoices."})
                                    
    if any(k in message for k in ["materials", "cement", "steel", "concrete", "brand", "brands"]):
        return jsonify({"response": "We refuse to compromise on strength! SmartBuild partners only with top-tier, certified structural brands:<br><br>"
                                    "• <b>Steel</b>: Tata Steel / JSW NeoSteel<br>"
                                    "• <b>Cement</b>: Ultratech / Birla A1 Premium Concrete<br>"
                                    "• <b>Fittings</b>: Schneider Electric, Kajaria Ceramics, Saint-Gobain Glass<br><br>"
                                    "Every material delivery undergoes rigorous on-site testing before application."})
                                    
    if any(k in message for k in ["service", "services", "build", "villas", "villa", "home", "commercial", "office", "interior", "interiors"]):
        return jsonify({"response": "SmartBuild is a full-service turnkey builder. Our services include:<br><br>"
                                    "• 🏠 <b>Custom Luxury Villas & Homes</b>: Architect-designed and built ready to occupy.<br>"
                                    "• 🏢 <b>Commercial & Corporate Spaces</b>: High-load frameworks, retail hubs, and offices.<br>"
                                    "• ✨ <b>Turnkey Luxury Interiors</b>: Modular kitchens, premium woodwork, smart home setups.<br>"
                                    "• ⚙️ <b>Advanced Structural & MEP</b>: Full structural design, soil testing, and mechanical/electrical/plumbing blueprints."})
                                    
    if any(k in message for k in ["contact", "call", "email", "phone", "address", "number", "office", "reach"]):
        return jsonify({"response": "You can reach our Corporate Engineers directly:<br><br>"
                                    "• 📞 <b>Phone</b>: +91 98765 43210 (Inquiries & Support)<br>"
                                    "• ✉️ <b>Email</b>: info@smartbuild.com<br>"
                                    "• 🕒 <b>Hours</b>: Monday – Saturday: 9:00 AM – 6:00 PM<br>"
                                    "• 📍 <b>Headquarters</b>: 4th Floor, Tech Hub, Bengaluru, Karnataka, 560001"})

    if any(k in message for k in ["timeline", "time", "duration", "how long", "finish"]):
        return jsonify({"response": "A typical luxury villa (2,000–3,000 sq.ft) takes approximately <b>10 to 14 months</b> from excavation to key handover.<br><br>"
                                    "We coordinate labor and material supply chains in our predictive timeline engine to avoid delays and guarantee on-time completion!"})

    return jsonify({"response": "That's a great question! SmartBuild specializes in building premium villas and commercial spaces powered by custom AI project intelligence. "
                                "For specific queries about your layout, custom rates, or active site bookings, please feel free to drop an email to "
                                "<b>info@smartbuild.com</b> or call our engineers directly at <b>+91 98765 43210</b>!"})

@app.route("/api/ai/risk-analysis/<int:pid>")
@login_required
def api_risk_analysis(pid):
    from ml.ai_engine import analyze_risk
    p = query("SELECT * FROM projects WHERE id=?",(pid,),one=True)
    if not p: return jsonify({"error":"Not found"}),404
    latest = query("SELECT * FROM site_reports WHERE project_id=? ORDER BY created_at DESC LIMIT 1",(pid,),one=True)
    return jsonify(analyze_risk(dict(p), dict(latest) if latest else None))

@app.route("/api/charts/portfolio")
@login_required
def api_charts_portfolio():
    from collections import Counter
    projects=query("SELECT * FROM projects")
    bvs={"labels":[p["name"] for p in projects],"budget":[round(p["budget"]/100000,1) for p in projects],"spent":[round(p["spent"]/100000,1) for p in projects]}
    sc=Counter(p["status"] for p in projects); cd=Counter(p["category"] for p in projects)
    pr={"labels":[p["name"] for p in projects],"values":[p["progress"] for p in projects]}
    exps=query("SELECT expense_date,SUM(amount) as total FROM expenses GROUP BY substr(expense_date,1,7) ORDER BY expense_date")
    me={"labels":[e["expense_date"][:7] for e in exps],"values":[round(e["total"]/100000,1) for e in exps]}
    ebc=query("SELECT category,SUM(amount) as total FROM expenses GROUP BY category ORDER BY total DESC")
    return jsonify({"budget_vs_spent":bvs,"status_dist":{"labels":list(sc.keys()),"values":list(sc.values())},"cat_dist":{"labels":list(cd.keys()),"values":list(cd.values())},"progress":pr,"monthly_exp":me,"cat_exp":{"labels":[e["category"] for e in ebc],"values":[round(e["total"]/100000,1) for e in ebc]}})

@app.route("/api/charts/project/<int:pid>")
@login_required
def api_charts_project(pid):
    from collections import Counter
    tasks=query("SELECT * FROM tasks WHERE project_id=?",(pid,))
    exps=query("SELECT category,SUM(amount) as total FROM expenses WHERE project_id=? GROUP BY category",(pid,))
    ts=Counter(t["status"] for t in tasks)
    return jsonify({"task_status":{"labels":list(ts.keys()),"values":list(ts.values())},"task_progress":{"labels":[t["name"] for t in tasks],"values":[t["progress"] for t in tasks]},"expense_cat":{"labels":[e["category"] for e in exps],"values":[round(e["total"]/100000,1) for e in exps]}})

# ─────────────────────────────────────────────
# CLIENT CRUD
# ─────────────────────────────────────────────
@app.route("/api/admin/client/add", methods=["POST"])
@login_required
@roles_required("admin")
def api_client_add():
    d = request.get_json() or {}
    if not d.get("name") or not d.get("email") or not d.get("password"):
        return jsonify({"success": False, "error": "Name, email and password required."})
    if query("SELECT id FROM users WHERE email=?", (d["email"],), one=True):
        return jsonify({"success": False, "error": "Email already registered."})
    uid = execute(
        "INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
        (d["name"].strip(), d["email"].strip(), hash_pw(d["password"]), "client"))
    return jsonify({"success": True, "id": uid})

@app.route("/api/admin/client/<int:uid>/edit", methods=["POST"])
@login_required
@roles_required("admin")
def api_client_edit(uid):
    d = request.get_json() or {}
    # Check email not taken by another user
    existing = query("SELECT id FROM users WHERE email=? AND id!=?", (d.get("email",""), uid), one=True)
    if existing:
        return jsonify({"success": False, "error": "Email already used by another account."})
    if d.get("password"):
        execute("UPDATE users SET name=?,email=?,password=? WHERE id=?",
                (d["name"], d["email"], hash_pw(d["password"]), uid))
    else:
        execute("UPDATE users SET name=?,email=? WHERE id=?",
                (d["name"], d["email"], uid))
    return jsonify({"success": True})

@app.route("/api/admin/client/<int:uid>/delete", methods=["POST"])
@login_required
@roles_required("admin")
def api_client_delete(uid):
    # Unassign projects first
    execute("UPDATE projects SET client_id=1 WHERE client_id=?", (uid,))
    execute("DELETE FROM users WHERE id=? AND role='client'", (uid,))
    return jsonify({"success": True})

# ─────────────────────────────────────────────
# STAFF CRUD
# ─────────────────────────────────────────────
@app.route("/api/admin/staff/<int:uid>/edit", methods=["POST"])
@login_required
@roles_required("admin")
def api_staff_edit(uid):
    d = request.get_json() or {}
    existing = query("SELECT id FROM users WHERE email=? AND id!=?", (d.get("email",""), uid), one=True)
    if existing:
        return jsonify({"success": False, "error": "Email already in use."})
    if d.get("password"):
        execute("UPDATE users SET name=?,email=?,role=?,password=? WHERE id=?",
                (d["name"], d["email"], d["role"], hash_pw(d["password"]), uid))
    else:
        execute("UPDATE users SET name=?,email=?,role=? WHERE id=?",
                (d["name"], d["email"], d["role"], uid))
    return jsonify({"success": True})

@app.route("/api/admin/staff/<int:uid>/delete", methods=["POST"])
@login_required
@roles_required("admin")
def api_staff_delete(uid):
    execute("DELETE FROM project_members WHERE user_id=?", (uid,))
    execute("DELETE FROM users WHERE id=? AND role NOT IN ('admin','client')", (uid,))
    return jsonify({"success": True})

@app.route("/api/admin/staff/<int:uid>/projects", methods=["GET"])
@login_required
@roles_required("admin")
def api_staff_projects(uid):
    projects = query("SELECT * FROM projects")
    assigned = [r["project_id"] for r in query("SELECT project_id FROM project_members WHERE user_id=?", (uid,))]
    return jsonify({"projects": [dict(p) for p in projects], "assigned": assigned})

@app.route("/api/admin/staff/<int:uid>/assign", methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_staff_assign(uid):
    d = request.get_json() or {}
    pids = d.get("project_ids", [])
    execute("DELETE FROM project_members WHERE user_id=?", (uid,))
    for pid in pids:
        execute("INSERT OR IGNORE INTO project_members(project_id,user_id) VALUES(?,?)", (pid, uid))
    return jsonify({"success": True})

# ─────────────────────────────────────────────
# EXPENSE CRUD
# ─────────────────────────────────────────────
@app.route("/api/admin/expense/<int:eid>/edit", methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_expense_edit(eid):
    d = request.get_json() or {}
    old = query("SELECT * FROM expenses WHERE id=?", (eid,), one=True)
    if not old:
        return jsonify({"success": False, "error": "Expense not found."})
    new_amount = float(d.get("amount", old["amount"]))
    diff = new_amount - old["amount"]
    execute("UPDATE expenses SET category=?,description=?,amount=?,expense_date=?,vendor=?,status=? WHERE id=?",
            (d.get("category", old["category"]),
             d.get("description", old["description"]),
             new_amount,
             d.get("expense_date", old["expense_date"]),
             d.get("vendor", old["vendor"]),
             d.get("status", old["status"]),
             eid))
    if diff != 0:
        execute("UPDATE projects SET spent=spent+? WHERE id=?", (diff, old["project_id"]))
    return jsonify({"success": True})

@app.route("/api/admin/expense/<int:eid>/delete", methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_expense_delete(eid):
    exp = query("SELECT * FROM expenses WHERE id=?", (eid,), one=True)
    if not exp:
        return jsonify({"success": False, "error": "Not found."})
    execute("UPDATE projects SET spent=spent-? WHERE id=?", (exp["amount"], exp["project_id"]))
    execute("DELETE FROM expenses WHERE id=?", (eid,))
    return jsonify({"success": True})

@app.route("/api/admin/expense/<int:eid>/approve", methods=["POST"])
@login_required
@roles_required("admin","project_manager")
def api_expense_approve(eid):
    execute("UPDATE expenses SET status='approved' WHERE id=?", (eid,))
    return jsonify({"success": True})

# ─────────────────────────────────────────────
# SITE MEDIA CRUD
# ─────────────────────────────────────────────
@app.route("/api/media/<int:mid>/edit", methods=["POST"])
@login_required
def api_media_edit(mid):
    m = query("SELECT * FROM site_media WHERE id=?", (mid,), one=True)
    if not m:
        return jsonify({"success": False, "error": "Media not found."})
    if session["role"] not in {"admin", "project_manager"} and session["user_id"] != m["uploaded_by"]:
        return jsonify({"success": False, "error": "Permission denied."})
    d = request.get_json() or {}
    caption = d.get("caption", m["caption"])
    location_tag = d.get("location_tag", m["location_tag"])
    execute("UPDATE site_media SET caption=?, location_tag=? WHERE id=?", (caption, location_tag, mid))
    return jsonify({"success": True})

@app.route("/api/media/<int:mid>/delete", methods=["POST"])
@login_required
def api_media_delete(mid):
    m = query("SELECT * FROM site_media WHERE id=?", (mid,), one=True)
    if not m:
        return jsonify({"success": False, "error": "Media not found."})
    if session["role"] not in {"admin", "project_manager"} and session["user_id"] != m["uploaded_by"]:
        return jsonify({"success": False, "error": "Permission denied."})
    filename = m["filename"]
    if filename:
        try:
            fp = os.path.join(UPLOAD_DIR, filename)
            if os.path.exists(fp):
                os.remove(fp)
        except Exception as e:
            print("Error deleting media file:", e)
    execute("DELETE FROM site_media WHERE id=?", (mid,))
    return jsonify({"success": True})

# ─────────────────────────────────────────────
# SITE ENGINEER DAILY REPORTS
# ─────────────────────────────────────────────
@app.route("/se/report/<int:pid>", methods=["GET"])
@login_required
@roles_required("site_engineer","admin","project_manager")
def se_report_form(pid):
    project  = query("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if project:
        project = dict(project)
        total_calculated = query("SELECT SUM(calculated_cost) as s FROM site_reports WHERE project_id=?", (pid,), one=True)
        report_spent = float(total_calculated['s'] or 0) if total_calculated else 0.0
        if report_spent > 0:
            project['total_spent'] = report_spent
        else:
            project['total_spent'] = float(project.get('spent') or 0)
        project['formatted_budget'] = format_inr(project['budget'])
        project['formatted_spent'] = format_inr(project['total_spent'])
    tasks_raw = query("SELECT * FROM tasks WHERE project_id=?", (pid,))
    tasks = []
    for t in tasks_raw:
        task = dict(t)
        try:
            task['materials'] = json.loads(task.get('materials') or '[]')
        except Exception:
            task['materials'] = []
        # Calculate previously completed sqft
        completed = query("SELECT SUM(task_progress_sqft) AS total FROM site_reports WHERE task_id=?", (t["id"],), one=True)
        task['completed_sqft'] = float(completed["total"] or 0) if completed else 0.0
        tasks.append(task)
    reports  = query(
        "SELECT sr.*,u.name AS reporter FROM site_reports sr "
        "JOIN users u ON sr.user_id=u.id "
        "WHERE sr.project_id=? ORDER BY sr.report_date DESC LIMIT 10", (pid,))
    from datetime import date as _date
    return render_template("se/report_form.html",
        project=project, tasks=tasks, reports=reports,
        today=str(_date.today()), user=current_user())

@app.route("/se/report/<int:pid>/submit", methods=["POST"])
@login_required
@roles_required("site_engineer","admin","project_manager")
def se_report_submit(pid):
    data = request.form
    cement_used = float(data.get("cement_used",0))
    steel_used = float(data.get("steel_used",0))
    sand_used = float(data.get("sand_used",0))
    bricks_used = float(data.get("bricks_used",0))
    workers_present = int(data.get("workers_present",0))

    material_names = set()
    for key in data.keys():
        if key.startswith("material_") and (key.endswith("_used") or key.endswith("_required")):
            material_name = key[len("material_"):] .replace("_used", "").replace("_required", "")
            material_names.add(material_name)

    extra_materials = {}
    for material_name in material_names:
        try:
            used_qty = float(data.get(f"material_{material_name}_used", 0) or 0)
        except ValueError:
            used_qty = 0
        try:
            required_qty = float(data.get(f"material_{material_name}_required", 0) or 0)
        except ValueError:
            required_qty = 0
        if used_qty > 0 or required_qty > 0:
            extra_materials[material_name] = used_qty

    calculated_cost = calculate_report_cost(
        cement_used, steel_used, sand_used, bricks_used, workers_present,
        extra_materials)
    rid  = execute(
        "INSERT INTO site_reports(project_id,user_id,report_date,work_done,"
        "workers_present,workers_required,cement_used,cement_required,"
        "steel_used,steel_required,sand_used,sand_required,"
        "bricks_used,bricks_required,task_id,task_progress_sqft,"
        "issues,next_day_plan,weather,notes,calculated_cost) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (pid, session["user_id"],
         data.get("report_date",""),
         data.get("work_done",""),
         workers_present,
         int(data.get("workers_required",0)),
         cement_used,
         float(data.get("cement_required",0)),
         steel_used,
         float(data.get("steel_required",0)),
         sand_used,
         float(data.get("sand_required",0)),
         bricks_used,
         float(data.get("bricks_required",0)),
         data.get("task_id") or None,
         float(data.get("task_progress_sqft",0)),
         data.get("issues",""),
         data.get("next_day_plan",""),
         data.get("weather",""),
         data.get("notes",""),
         calculated_cost
        ))

    for material_name, used_qty in extra_materials.items():
        required_qty = 0
        try:
            required_qty = float(data.get(f"material_{material_name}_required", 0) or 0)
        except ValueError:
            required_qty = 0
        execute(
            "INSERT INTO report_materials(report_id,material,quantity,unit,notes) VALUES(?,?,?,?,?)",
            (rid, material_name, used_qty, MATERIAL_UNITS.get(material_name, 'qty'),
             f"Required {required_qty} {MATERIAL_UNITS.get(material_name, 'qty')}")
        )
    # Automatically update task and project progress
    task_id = data.get("task_id")
    if task_id:
        try:
            update_task_and_project_progress(int(task_id), pid)
        except Exception as e:
            print("Error updating task progress:", e)
            
    # Handle photo uploads with report
    files = request.files.getlist("report_photos")
    for f in files:
        if f and f.filename and allowed_file(f.filename):
            import uuid
            ext      = f.filename.rsplit(".",1)[1].lower()
            new_name = f"{uuid.uuid4().hex}.{ext}"
            mtype    = "video" if ext in {"mp4","mov","avi","mkv"} else "image"
            f.save(os.path.join(UPLOAD_DIR, new_name))
            execute(
                "INSERT INTO site_media(project_id,uploaded_by,filename,original_name,"
                "media_type,caption,location_tag) VALUES(?,?,?,?,?,?,?)",
                (pid, session["user_id"], new_name, f.filename, mtype,
                 f"Daily report: {data.get('report_date','')}",
                 data.get("location_tag","")))
    flash("Daily report submitted!", "success")
    return redirect(url_for("se_report_form", pid=pid))

@app.route("/pm/reports/<int:pid>")
@login_required
@roles_required("project_manager","admin")
def pm_reports(pid):
    project = query("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    reports = [dict(r) for r in query(
        "SELECT sr.*,u.name AS reporter FROM site_reports sr "
        "JOIN users u ON sr.user_id=u.id "
        "WHERE sr.project_id=? ORDER BY sr.report_date DESC", (pid,))]
    materials_map = {}
    if reports:
        report_ids = [r['id'] for r in reports]
        placeholders = ','.join('?' for _ in report_ids)
        materials = query(
            f"SELECT * FROM report_materials WHERE report_id IN ({placeholders})", tuple(report_ids))
        for item in materials:
            item = dict(item)
            materials_map.setdefault(item['report_id'], []).append(item)
    return render_template("pm/report_detail.html",
        project=project, reports=reports, materials_map=materials_map, user=current_user())

@app.route("/api/project/<int:pid>/reports")
@login_required
def api_reports(pid):
    reports = query(
        "SELECT sr.*,u.name AS reporter FROM site_reports sr "
        "JOIN users u ON sr.user_id=u.id "
        "WHERE sr.project_id=? ORDER BY sr.report_date DESC", (pid,))
    return jsonify([dict(r) for r in reports])

@app.route("/admin/gallery/add-photo", methods=["POST"])
@login_required
@roles_required("admin","receptionist","project_manager")
def gallery_add_photo():
    title    = request.form.get("title","").strip()
    desc     = request.form.get("description","")
    category = request.form.get("category","Work")
    f        = request.files.get("photo")
    if not title:
        flash("Title is required.", "error")
        return redirect(url_for("admin_gallery"))
    if f and f.filename and allowed_file(f.filename):
        ext  = f.filename.rsplit(".",1)[1].lower()
        nm   = f"{uuid.uuid4().hex}.{ext}"
        f.save(os.path.join(UPLOAD_DIR, nm))
        execute("INSERT INTO gallery_items(title,description,filename,media_type,category,uploaded_by)"
                " VALUES(?,?,?,'image',?,?)",
                (title, desc, nm, category, session["user_id"]))
        flash("Photo uploaded!", "success")
    else:
        flash("Please select a valid image file.", "error")
    return redirect(url_for("admin_gallery"))

@app.route("/admin/gallery/add-youtube", methods=["POST"])
@login_required
@roles_required("admin","receptionist","project_manager")
def gallery_add_youtube():
    title    = request.form.get("title","").strip()
    desc     = request.form.get("description","")
    yt       = request.form.get("youtube_url","").strip()
    category = request.form.get("category","Work")
    if not title or not yt:
        flash("Title and YouTube URL are required.", "error")
        return redirect(url_for("admin_gallery"))
    execute("INSERT INTO gallery_items(title,description,youtube_url,media_type,category,uploaded_by)"
            " VALUES(?,?,?,'video',?,?)",
            (title, desc, yt, category, session["user_id"]))
    flash("YouTube video added!", "success")
    return redirect(url_for("admin_gallery"))

@app.route("/admin/gallery/delete/<int:gid>", methods=["POST"])
@login_required
@roles_required("admin","receptionist","project_manager")
def gallery_delete_item(gid):
    item = query("SELECT * FROM gallery_items WHERE id=?", (gid,), one=True)
    if item and item["filename"]:
        try:
            os.remove(os.path.join(UPLOAD_DIR, item["filename"]))
        except:
            pass
    execute("DELETE FROM gallery_items WHERE id=?", (gid,))
    return jsonify({"success": True})

# ─────────────────────────────────────────────
# BROCHURE / PDF MANAGEMENT
# ─────────────────────────────────────────────
@app.route("/brochures")
def public_brochures():
    brochures = query("SELECT b.*,u.name AS uploader FROM brochures b JOIN users u ON b.uploaded_by=u.id WHERE b.is_active=1 ORDER BY b.created_at DESC")
    return render_template("public/brochures.html", brochures=brochures)

@app.route("/admin/brochures")
@login_required
@roles_required("admin","receptionist","project_manager")
def admin_brochures():
    brochures = query("SELECT b.*,u.name AS uploader FROM brochures b JOIN users u ON b.uploaded_by=u.id ORDER BY b.created_at DESC")
    return render_template("admin/brochures.html", brochures=brochures, user=current_user())

@app.route("/admin/brochures/upload", methods=["POST"])
@login_required
@roles_required("admin","receptionist","project_manager")
def brochure_upload():
    f        = request.files.get("pdf_file")
    title    = request.form.get("title","").strip()
    desc     = request.form.get("description","")
    category = request.form.get("category","General")
    if not title:
        flash("Title is required.", "error")
        return redirect(url_for("admin_brochures"))
    if f and f.filename and f.filename.lower().endswith(".pdf"):
        nm = f"{uuid.uuid4().hex}.pdf"
        f.save(os.path.join(UPLOAD_DIR, nm))
        execute("INSERT INTO brochures(title,description,filename,category,uploaded_by) VALUES(?,?,?,?,?)",
                (title, desc, nm, category, session["user_id"]))
        flash("Brochure uploaded!", "success")
    else:
        flash("Please select a valid PDF file.", "error")
    return redirect(url_for("admin_brochures"))

@app.route("/admin/brochures/<int:bid>/toggle", methods=["POST"])
@login_required
@roles_required("admin","receptionist")
def brochure_toggle(bid):
    b = query("SELECT * FROM brochures WHERE id=?", (bid,), one=True)
    if b:
        execute("UPDATE brochures SET is_active=? WHERE id=?", (0 if b["is_active"] else 1, bid))
    return jsonify({"success": True})

@app.route("/admin/brochures/<int:bid>/delete", methods=["POST"])
@login_required
@roles_required("admin","receptionist")
def brochure_delete(bid):
    b = query("SELECT * FROM brochures WHERE id=?", (bid,), one=True)
    if b:
        try:
            os.remove(os.path.join(UPLOAD_DIR, b["filename"]))
        except:
            pass
        execute("DELETE FROM brochures WHERE id=?", (bid,))
    return jsonify({"success": True})

@app.route("/brochures/download/<int:bid>")
def brochure_download(bid):
    b = query("SELECT * FROM brochures WHERE id=? AND is_active=1", (bid,), one=True)
    if not b:
        flash("Brochure not found.", "error")
        return redirect(url_for("public_brochures"))
    from flask import send_from_directory
    return send_from_directory(UPLOAD_DIR, b["filename"],
                               as_attachment=True,
                               download_name=b["title"].replace(" ","_") + ".pdf")

@app.route("/api/admin/project/<int:pid>/comment/reply", methods=["POST"])
@login_required
@roles_required("admin","project_manager","site_engineer","civil_engineer")
def api_reply_comment(pid):
    d = request.get_json() or {}
    comment = d.get("comment","").strip()
    if comment:
        execute("INSERT INTO comments(project_id,user_id,comment) VALUES(?,?,?)",
                (pid, session["user_id"], comment))
    return jsonify({"success": True})

@app.route("/api/project/<int:pid>/comments")
@login_required
def api_comments(pid):
    comments = query(
        "SELECT c.*,u.name AS commenter,u.role AS commenter_role "
        "FROM comments c JOIN users u ON c.user_id=u.id "
        "WHERE c.project_id=? ORDER BY c.created_at DESC", (pid,))
    return jsonify([dict(c) for c in comments])

@app.route("/api/comment/<int:cid>/update", methods=["POST"])
@login_required
def api_update_comment(cid):
    d = request.get_json() or {}
    comment = query("SELECT * FROM comments WHERE id=?", (cid,), one=True)
    if not comment:
        return jsonify({"success": False, "error": "Comment not found."})
    if comment["user_id"] != session["user_id"]:
        return jsonify({"success": False, "error": "You can only edit your own comments."})
    new_text = d.get("comment", "").strip()
    if not new_text:
        return jsonify({"success": False, "error": "Comment cannot be empty."})
    execute("UPDATE comments SET comment=? WHERE id=?", (new_text, cid))
    return jsonify({"success": True})

@app.route("/api/comment/<int:cid>/delete", methods=["POST"])
@login_required
def api_delete_comment(cid):
    comment = query("SELECT * FROM comments WHERE id=?", (cid,), one=True)
    if not comment:
        return jsonify({"success": False, "error": "Comment not found."})
    if comment["user_id"] != session["user_id"]:
        return jsonify({"success": False, "error": "You can only delete your own comments."})
    execute("DELETE FROM comments WHERE id=?", (cid,))
    return jsonify({"success": True})


@app.route("/field/risks")
@login_required
@roles_required("civil_engineer","site_engineer","project_manager","admin")
def field_risks():
    uid  = session["user_id"]
    role = session["role"]
    if role in ("admin","project_manager"):
        risks    = query("SELECT r.*,p.name AS project_name FROM risks r JOIN projects p ON r.project_id=p.id ORDER BY CASE r.severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END")
        projects = query("SELECT * FROM projects")
    else:
        projects = query("SELECT p.* FROM projects p JOIN project_members pm ON pm.project_id=p.id WHERE pm.user_id=?",(uid,))
        pids = [p["id"] for p in projects]
        if pids:
            ph = ",".join("?"*len(pids))
            risks = query(f"SELECT r.*,p.name AS project_name FROM risks r JOIN projects p ON r.project_id=p.id WHERE r.project_id IN ({ph}) ORDER BY CASE r.severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END", pids)
        else:
            risks = []
    return render_template("field/risks.html", risks=risks, projects=projects, user=current_user())

@app.route("/field/risk/add", methods=["POST"])
@login_required
@roles_required("civil_engineer","site_engineer","project_manager","admin")
def field_risk_add():
    d   = request.get_json() or {}
    rid = execute("INSERT INTO risks(project_id,title,severity,probability,impact,description,mitigation) VALUES(?,?,?,?,?,?,?)",
                  (int(d["project_id"]),d["title"],d["severity"],int(d.get("probability",50)),int(d.get("impact",50)),d.get("description",""),d.get("mitigation","")))
    return jsonify({"success":True,"id":rid})

# ─────────────────────────────────────────────
# SITE REPORT COST APPROVAL & TIMELINE PREDICTION
# ─────────────────────────────────────────────
@app.route("/api/site-report/<int:rid>/approve", methods=["POST"])
@login_required
@roles_required("admin")
def api_approve_report(rid):
    d = request.get_json() or {}
    report = query("SELECT * FROM site_reports WHERE id=?", (rid,), one=True)
    if not report:
        return jsonify({"success": False, "error": "Report not found."})
    
    approved_cost = d.get("approved_cost", report["calculated_cost"])
    pm_notes = d.get("pm_notes", "")
    
    execute("UPDATE site_reports SET approval_status=?, approved_cost=?, pm_notes=?, approved_by=?, approved_at=? WHERE id=?",
            ("approved", approved_cost, pm_notes, session["user_id"], datetime.now().isoformat(), rid))
    return jsonify({"success": True})

@app.route("/api/site-report/<int:rid>/modify", methods=["POST"])
@login_required
@roles_required("admin")
def api_modify_report(rid):
    d = request.get_json() or {}
    report = query("SELECT * FROM site_reports WHERE id=?", (rid,), one=True)
    if not report:
        return jsonify({"success": False, "error": "Report not found."})
    
    cement = float(d.get("cement_used", report["cement_used"]))
    steel = float(d.get("steel_used", report["steel_used"]))
    sand = float(d.get("sand_used", report["sand_used"]))
    bricks = float(d.get("bricks_used", report.get("bricks_used",0)))
    workers = int(d.get("workers_present", report["workers_present"]))
    
    recalculated_cost = calculate_report_cost(cement, steel, sand, bricks, workers)
    pm_notes = d.get("pm_notes", "")
    
    execute("UPDATE site_reports SET cement_used=?, steel_used=?, sand_used=?, bricks_used=?, workers_present=?, "
            "calculated_cost=?, approval_status=?, pm_notes=?, approved_by=?, approved_at=? WHERE id=?",
            (cement, steel, sand, bricks, workers, recalculated_cost, "approved", pm_notes, session["user_id"], datetime.now().isoformat(), rid))
    return jsonify({"success": True, "new_cost": recalculated_cost})

@app.route("/api/project/<int:pid>/predict-completion", methods=["GET"])
@login_required
def api_predict_completion(pid):
    project = query("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if not project:
        return jsonify({"error": "Project not found"}), 404
    project = dict(project)
    
    start_date = project.get("start_date", "")
    end_date = project.get("end_date", "")
    progress = project.get("progress", 0)
    
    if not start_date or not end_date:
        return jsonify({"error": "Insufficient project data"}), 400
    
    from datetime import datetime as dt
    try:
        start = dt.fromisoformat(start_date)
        end = dt.fromisoformat(end_date)
        today = dt.now()
        
        days_elapsed = (today - start).days
        total_days = (end - start).days
        
        # Weather prediction for delays and construction cautions
        rain_delay = 0
        cautions = []
        try:
            import urllib.request
            import json
            lat, lon = 20.59, 78.96
            loc = (project.get("location") or "").lower()
            if "bengaluru" in loc or "bangalore" in loc: lat, lon = 12.97, 77.59
            elif "chennai" in loc: lat, lon = 13.08, 80.27
            elif "mysuru" in loc or "mysore" in loc: lat, lon = 12.30, 76.64
            elif "tumakuru" in loc or "tumkur" in loc: lat, lon = 13.34, 77.10
            elif "mumbai" in loc: lat, lon = 19.08, 72.88
            elif "hyderabad" in loc: lat, lon = 17.39, 78.49
            elif "pune" in loc: lat, lon = 18.52, 73.86
            elif "delhi" in loc: lat, lon = 28.61, 77.21
            
            url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=precipitation_sum,temperature_2m_max,wind_speed_10m_max,weather_code&timezone=auto&forecast_days=7"
            req = urllib.request.Request(url, headers={'User-Agent': 'SmartBuild/1.0'})
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode())
                daily = data.get("daily", {})
                times = daily.get("time", [])
                precip = daily.get("precipitation_sum", [])
                temp_max = daily.get("temperature_2m_max", [])
                wind_max = daily.get("wind_speed_10m_max", [])
                
                for idx, t in enumerate(times):
                    p_val = precip[idx] if idx < len(precip) else 0.0
                    p_val = float(p_val or 0.0)
                    if p_val > 2.0:
                        rain_delay += 1
                    
                    try:
                        from datetime import datetime as dt_class
                        dt_obj = dt_class.fromisoformat(t)
                        fmt_date = dt_obj.strftime("%d %b (%a)")
                    except Exception:
                        fmt_date = t
                    
                    # 1. Rain cautions
                    if p_val >= 5.0:
                        cautions.append({
                            "date": fmt_date,
                            "type": "danger",
                            "icon": "🌧️",
                            "title": "Concrete Pouring Risk",
                            "message": f"Heavy rain ({p_val:.1f}mm) expected. Rain degrades concrete quality and structural strength. Postpone slab, pillar, or foundation concrete pouring."
                        })
                    elif p_val > 2.0:
                        cautions.append({
                            "date": fmt_date,
                            "type": "warning",
                            "icon": "🌦️",
                            "title": "Outdoor Finish Work Delay",
                            "message": f"Light rain ({p_val:.1f}mm) forecasted. Protect cement bags and delay external plastering, painting, or roadway work."
                        })
                    
                    # 2. Wind caution
                    w_val = wind_max[idx] if idx < len(wind_max) else 0.0
                    w_val = float(w_val or 0.0)
                    if w_val >= 25.0:
                        cautions.append({
                            "date": fmt_date,
                            "type": "warning",
                            "icon": "💨",
                            "title": "Scaffolding & Crane Warning",
                            "message": f"Gusty winds up to {w_val:.1f} km/h. Secure active high-rise scaffolding systems, stop high crane operations, and review worker high-level safety harnesses."
                        })
                    
                    # 3. Heat caution
                    t_val = temp_max[idx] if idx < len(temp_max) else 28.0
                    t_val = float(t_val or 28.0)
                    if t_val >= 37.0:
                        cautions.append({
                            "date": fmt_date,
                            "type": "danger",
                            "icon": "☀️",
                            "title": "Extreme Heat Stress Warning",
                            "message": f"Peak temperature forecasted at {t_val:.1f}°C. Mandate 15-minute hydration and cooling breaks every hour. Pour concrete in early morning to avoid thermal cracks."
                        })
        except Exception as e:
            print("Weather API error in predictor:", e)
            
        if days_elapsed <= 0 or progress <= 0:
            days_needed = max(0, total_days) + rain_delay
            predicted_end = start + __import__('datetime').timedelta(days=int(days_needed))
            days_difference = rain_delay
            status = "On Track"
            return jsonify({
                "progress": max(0, progress),
                "days_elapsed": max(0, days_elapsed),
                "predicted_days_total": int(days_needed),
                "predicted_end_date": predicted_end.isoformat(),
                "original_end_date": end.isoformat(),
                "days_difference": days_difference,
                "status": status,
                "rain_delay": int(rain_delay),
                "cautions": cautions
            })
        
        # Calculate velocity: days needed per 1% progress
        velocity = days_elapsed / progress
        # Total days needed: velocity * 100%
        days_needed = velocity * 100 + rain_delay
        
        # Predicted completion
        predicted_end = start + __import__('datetime').timedelta(days=int(days_needed))
        
        # Compare with actual end date
        days_difference = (predicted_end - end).days
        if days_difference <= -5:
            status = "On Track"
        elif days_difference <= 15:
            status = "At Risk"
        else:
            status = "Delayed"
        
        return jsonify({
            "progress": progress,
            "days_elapsed": days_elapsed,
            "predicted_days_total": int(days_needed),
            "predicted_end_date": predicted_end.isoformat(),
            "original_end_date": end.isoformat(),
            "days_difference": days_difference,
            "status": status,
            "rain_delay": int(rain_delay),
            "cautions": cautions
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/project/<int:pid>/cost-summary", methods=["GET"])
@login_required
def api_cost_summary(pid):
    project = query("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if not project:
        return jsonify({"error": "Project not found"}), 404
    project = dict(project)
    
    reports = query("SELECT * FROM site_reports WHERE project_id=? ORDER BY report_date DESC", (pid,))
    
    total_calculated = sum(float(r["calculated_cost"] or 0) for r in reports)
    total_approved = sum(float(r["approved_cost"] or 0) for r in reports if r["approval_status"] == "approved")
    pending_count = len([r for r in reports if r["approval_status"] == "pending"])
    
    budget = float(project.get("budget", 0))
    if total_calculated > 0:
        spent = total_calculated
    else:
        spent = float(project.get("spent", 0))
    
    # Calculate budget utilization
    budget_used_pct = (spent / budget * 100) if budget > 0 else 0
    remaining_budget = budget - spent
    budget_status = "On Budget"
    
    # Get material forecast for remaining work
    forecast = forecast_remaining_materials(pid)
    
    # Advanced Budget Tracking: Check if (spent + forecasted_cost) > budget
    total_expected_cost = spent + forecast.get("forecasted_cost", 0)
    extra_funds_required = max(0, total_expected_cost - budget)
    
    if total_expected_cost > budget:
        budget_status = "Budget Increased"
        budget_color = "red"
        budget_used_pct = (total_expected_cost / budget * 100) if budget > 0 else 0
    elif spent > budget:
        budget_status = "Over Budget"
        budget_color = "red"
    elif budget_used_pct >= 80:
        budget_status = "Near Limit"
        budget_color = "orange"
    else:
        budget_color = "green"
        
    forecast['extra_funds_required'] = extra_funds_required
    
    return jsonify({
        "total_calculated": round(total_calculated, 0),
        "total_approved": round(total_approved, 0),
        "pending_count": pending_count,
        "budget": round(budget, 0),
        "spent": round(spent, 0),
        "remaining_budget": round(remaining_budget, 0),
        "budget_used_pct": round(budget_used_pct, 1),
        "budget_status": budget_status,
        "budget_color": budget_color,
        "material_cost_usage": "{:.1f}%".format(budget_used_pct) if budget else "0%",
        "forecast": forecast
    })

if __name__=="__main__":
    ensure_tables()   # update existing DB with any new tables
    init_db()
    print("\n"+"="*60)
    print("  SmartBuild  http://127.0.0.1:5000")
    print("  admin@smartbuild.com      / admin123")
    print("  reception@smartbuild.com  / rec123")
    print("  pm@smartbuild.com         / pm123")
    print("  site@smartbuild.com       / site123")
    print("  engineer@smartbuild.com   / eng123")
    print("  client@oberoi.com      / client123")
    print("="*60+"\n")
    app.run(debug=True,port=5000)
