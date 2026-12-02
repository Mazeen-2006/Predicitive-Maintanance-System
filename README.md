# Predictive Maintenance System

A polyglot (MySQL + MongoDB) predictive maintenance web application with role-based access control, row-level database security, SHAP explanations, and automated technician/part allocation.

## How to run the app

1. **Ensure MySQL and MongoDB are running** locally with the `pdm` database loaded and `.env` configured (`MYSQL_*`, `MONGO_URI`, `MONGO_DB`, `SESSION_SECRET`, `SUP_DB_USER`, `SUP_DB_PASSWORD`, `TECH_DB_PASSWORD`).
2. **Install dependencies** (inside `.venv`):
   ```powershell
   pip install -r requirements.txt
   ```
3. **(Optional) Score telemetry** so predictions and alerts exist:
   ```powershell
   python ml/score.py
   ```
4. **Start the web server**:
   ```powershell
   uvicorn app.main:app --reload
   ```
5. Open **http://127.0.0.1:8000/login** in your browser.

### Demo Accounts (password: `demo123`)
- **Supervisor**: `r.sharma`
- **Technicians**: `t.rao`, `a.nair`, `s.iyer`, `m.khan`, `p.das`

### Run Smoke Tests
```powershell
pytest tests/test_smoke.py
```
