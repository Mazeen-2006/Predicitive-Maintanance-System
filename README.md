# Predictive Maintenance System

A polyglot (**MySQL 8** + **MongoDB**) predictive maintenance operations console with role-based access control, database-enforced row-level security, SHAP feature explanations, SLA & simulated cost tracking, DB Lab query-plan inspection, and automated technician/part allocation.

## How to run the app

1. **Start MySQL and MongoDB** locally with the `pdm` database initialized (`sql/01_scheam.sql` through `sql/07_depth.sql`) and `.env` configured (`MYSQL_*`, `MONGO_URI`, `MONGO_DB`, `SESSION_SECRET`, `SUP_DB_USER`, `SUP_DB_PASSWORD`, `TECH_DB_PASSWORD`).
2. **Install Python dependencies** (inside `.venv`):
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. **(Optional) Score telemetry** so fresh predictions and alerts exist:
   ```powershell
   .\.venv\Scripts\python.exe ml/score.py
   ```
4. **Start the web server**:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
   ```
5. Open **http://127.0.0.1:8000/login** in your browser.

### Demo Accounts (password: `demo123`)
- **Supervisor**: `r.sharma` (Overview + 10×10 Heat Map, Machines, Alerts + Trace, Allocation Board, Schedule Calendar, Technicians, Inventory + Stock Ledger, Analytics, Cost Impact, SLA Tracking, Daily Report, Models, Audit, DB Lab, System)
- **Technicians** (mobile-first PWA): `t.rao`, `a.nair`, `s.iyer`, `m.khan`, `p.das`

### Run Smoke Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_smoke.py -v
```
