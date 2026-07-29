# SmartBuild — AI-Driven Smart Construction Intelligence Platform

**M.Tech Dissertation Project**
Suprith M S · USN: 1SI24SCS06 · IV Sem M.Tech CSE
Siddaganga Institute of Technology, Tumakuru – 572103
Affiliated to VTU, Belagavi · Approved by AICTE
Guide: Dr. Savithramma R M, Assistant Professor, Dept. of CSE
Academic Year: 2025–26

---

## Project Overview

SmartBuild is a full-stack web-based construction management platform that integrates:
- **Admin ERP** — project, expense, client, and risk management
- **Client Portal** — real-time project tracking for clients
- **AI Intelligence Tools** — cost estimation, timeline prediction, risk analysis
- **Public Website** — company profile, services, and portfolio

---

## Tech Stack

| Layer              | Technology                        |
|--------------------|-----------------------------------|
| Frontend           | HTML5, CSS3, JavaScript (ES6+)    |
| Backend            | Python 3.x · Flask Framework      |
| Database           | SQLite (dev) / PostgreSQL (prod)  |
| AI / ML Module     | Python (rule-based + extendable)  |
| Authentication     | Session-based (Flask sessions)    |
| API Style          | RESTful JSON APIs                 |
| Charts             | Chart.js (optional, CDN)          |
| Fonts              | Google Fonts (Inter + Space Grotesk) |

---

## Project Structure

```
smartbuild/
├── app.py                  ← Main Flask app, all routes, DB init
├── requirements.txt        ← Python dependencies
├── README.md               ← This file
├── smartbuild.db              ← SQLite DB (auto-created on first run)
│
├── ml/
│   ├── __init__.py
│   └── ai_engine.py        ← Cost, timeline, risk AI models
│
├── static/
│   ├── css/
│   │   └── main.css        ← Full design system
│   └── js/
│       └── main.js         ← UI logic, API calls, AI tool functions
│
└── templates/
    ├── base.html            ← Base layout
    ├── public/
    │   ├── index.html       ← Homepage (hero, features, stats)
    │   ├── about.html       ← About + research gaps
    │   ├── services.html    ← Platform services
    │   ├── portfolio.html   ← Project portfolio
    │   └── contact.html     ← Contact + demo credentials
    ├── auth/
    │   └── login.html       ← Login page
    ├── admin/
    │   ├── _sidebar.html    ← Shared sidebar component
    │   ├── dashboard.html   ← Portfolio KPIs + project table
    │   ├── projects.html    ← Project card grid
    │   ├── project_detail.html  ← Tasks / Expenses / Risks tabs
    │   ├── expenses.html    ← Expense tracker
    │   ├── clients.html     ← Client accounts
    │   ├── risks.html       ← Risk register
    │   └── ai_tools.html    ← Cost · Timeline · Risk AI tools
    └── client/
        ├── dashboard.html   ← Client project overview
        └── project_detail.html  ← Work packages + budget view
```

---

## Setup & Run

### 1. Prerequisites
- Python 3.8 or higher
- pip

### 2. Install Dependencies

```bash
pip install flask werkzeug
```

> **Note:** This project uses only Flask's built-in capabilities and Python's
> stdlib `sqlite3` module — no SQLAlchemy or other ORM required.

### 3. Run the Application

```bash
cd smartbuild
python app.py
```

The app will:
1. Auto-create `smartbuild.db` with seed data
2. Start the development server at `http://127.0.0.1:5000`

### 4. Access the Platform

Open your browser and go to: **http://127.0.0.1:5000**

---

## Demo Credentials

| Role              | Email                     | Password   | Portal               |
|-------------------|---------------------------|------------|----------------------|
| Admin             | admin@smartbuild.com         | admin123   | Admin ERP            |
| Project Manager   | pm@smartbuild.com            | pm123      | PM Dashboard         |
| Site Engineer     | site@smartbuild.com          | site123    | Site Upload & Report |
| Civil Engineer    | engineer@smartbuild.com      | eng123     | CE Dashboard         |
| Receptionist      | reception@smartbuild.com     | rec123     | Gallery Manager      |
| Client (Oberoi)   | client@oberoi.com         | client123  | Client Portal        |
| Client (Horizon)  | client@horizon.com        | client123  | Client Portal        |

---

## Seed Data (Auto-loaded)

| Item          | Details                                              |
|---------------|------------------------------------------------------|
| Projects      | 4 projects (Metro Tower, Harbor Bridge, Green Valley, Industrial B2) |
| Tasks         | 8 work packages per project (32 total)               |
| Expenses      | 8 expense entries per project (32 total)             |
| Risks         | 5 risk items across projects                         |
| Users         | 1 admin + 2 clients                                  |

---

## API Endpoints

| Method | Endpoint                          | Description                  |
|--------|-----------------------------------|------------------------------|
| GET    | /api/project/<id>/tasks           | Get tasks for a project      |
| GET    | /api/project/<id>/expenses        | Get expenses for a project   |
| GET    | /api/project/<id>/risks           | Get risks for a project      |
| POST   | /api/ai/cost-estimate             | AI cost estimation           |
| POST   | /api/ai/timeline                  | AI timeline prediction       |
| GET    | /api/ai/risk-analysis/<id>        | AI risk analysis for project |
| POST   | /api/admin/project/add            | Add new project              |
| POST   | /api/admin/expense/add            | Add new expense              |

### AI Cost Estimate — POST /api/ai/cost-estimate

```json
{
  "area_sqft": 10000,
  "category": "Commercial",
  "location": "Bengaluru",
  "floors": 5,
  "quality": "Premium"
}
```

### AI Timeline Predict — POST /api/ai/timeline

```json
{
  "area_sqft": 8000,
  "category": "Residential",
  "floors": 4,
  "workers": 80
}
```

---

## Extending the AI Models

The AI models live in `ml/ai_engine.py`. To replace with real trained
Scikit-learn models:

```python
# Example replacement in ai_engine.py
import joblib

model = joblib.load('ml/models/cost_model.pkl')

def predict_cost(area_sqft, category, location, floors, quality):
    features = encode_features(area_sqft, category, location, floors, quality)
    estimated = model.predict([features])[0]
    # ... rest of response
```

---

## Switching to PostgreSQL

In `app.py`, change the `init_db()` connection line:

```python
# SQLite (default)
DB_PATH = 'smartbuild.db'

# PostgreSQL (production)
import psycopg2
conn = psycopg2.connect("dbname=smartbuild user=postgres password=secret")
```

---

## Research References

1. Adebayo et al. — AI in Construction PM: Structured Literature Review (2025)
2. Nindartin et al. — ML for cost contingency prediction (2025)
3. Heliyon — AI/ML in construction lifecycle: Comprehensive review (2024)
4. Lyu et al. — Construction material price forecasting (2025)
5. Sadikoglu & Demirkesen — ML for cost estimation review (2025)
6. Chen et al. — AI in infrastructure construction (2025)
7. Khoshkonesh et al. — Lean 5.0 & human-AI for construction (2025)
8. Khoshkonesh et al. — 4D/5D Digital Twin validation (2025)

---

## License

This project is developed for academic purposes as part of an M.Tech
dissertation at Siddaganga Institute of Technology, Tumakuru (VTU, 2025–26).

---

## New Features (v4)

### Client & Staff CRUD
- Add / Edit / Delete clients with name, email, password
- Add / Edit / Delete staff with role assignment
- Assign staff to specific projects via checkbox modal
- Expense add / edit / delete / approve per entry

### Public Gallery
- `/gallery` — public page showing all uploaded photos and YouTube videos
- `/admin/gallery` — admin/receptionist upload photos, add YouTube links, delete items
- Lightbox viewer for photos; YouTube embed for videos
- Filter by category (Work, Completed, Team, Equipment)

### Public Cost Estimator
- `/estimate` — anyone can get AI cost estimate without logging in
- Enter area, type (home/commercial/industrial), location, floors, quality
- Shows total estimate, per sq.ft rate, range, confidence, cost breakdown bars

### Site Engineer Daily Reports
- `/se/report/<pid>` — site engineer submits daily report with:
  - Work done today, plan for tomorrow
  - Workers present vs required
  - Materials used & required: Cement (bags), Steel (MT), Sand (cu.m)
  - Issues/blockers, weather, notes
  - Attach site photos with the report
- `/pm/reports/<pid>` — project manager views all reports for a project

### Receptionist Role
- Dedicated portal to manage gallery content
- Upload photos, add YouTube video links, delete gallery items
- View public website and gallery to verify content
- Login: reception@smartbuild.com / rec123
