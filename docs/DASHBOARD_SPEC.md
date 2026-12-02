# Dashboard specification: Predictive Maintenance web app

Read this whole file before writing code. It is the source of truth.

## 1. Goal
A real, multi-page, database-driven web application used by two kinds of people:
- **Supervisor**: sees machine risk, alerts and explanations, allocates technicians and parts, tracks stock, analyses performance.
- **Technician**: sees only their own jobs on a phone, starts jobs, records what they found, gets notified.

Nothing is hard-coded. Every number, list, chart, allocation and notification comes from MySQL or MongoDB. Allocation and notification logic live in the DATABASE (procedures, triggers); the web app calls them.

## 2. Hard rules
1. Do NOT change existing tables, triggers, procedures, views, roles or the `ml/` scripts. If something seems wrong, stop and tell the owner.
2. Always use parameterised SQL. Never build SQL with string formatting from user input.
3. Never print, log or commit secrets. Read them from `.env`.
4. Authorisation is enforced twice: in the app (role guard on every route) AND by the database logins described in section 4.
5. Every analytics card shows a small label of its data source, e.g. "Source: MySQL view v_machine_overview" or "Source: MongoDB pipeline on predictions".
6. Keep code simple and commented (why, not what). The owner must be able to explain every file to a mentor.
7. After each phase: run the app, open every page in a browser, fix server and console errors, then list the pages you verified. Do not claim a page works without opening it.

## 3. Existing system (reference, do not modify)

### MySQL database `pdm` (InnoDB)
- `machines(machine_id, model, age, false_alarm_cost, missed_failure_cost, computed_threshold)`: 100 machines. Alert threshold = computed_threshold.
- `components(component_id, component_name)`: comp1..comp4.
- `maintenance_log(maintenance_id, machine_id, component_id, event_time, maintenance_type ENUM('scheduled','reactive'), is_failure)`.
- `users(user_id, username, password_hash, role ENUM('supervisor','technician'), availability_status ENUM('free','busy') NULL, shift_name ENUM('morning','afternoon','night') NULL, telegram_chat_id NULL)`.
  `password_hash` format: `<salt_hex>$<hex>` where hex = PBKDF2-HMAC-SHA256(password, bytes.fromhex(salt_hex), 100000 iterations).hex(). Compare with `hmac.compare_digest`. All demo passwords are `demo123`.
- `spare_parts_inventory(part_id, component_id UNIQUE, quantity_available, reorder_level)`.
- `alerts(alert_id, machine_id, mongo_prediction_id CHAR(24), risk_score, likely_component_id, status ENUM('open','acknowledged','scheduled','in_progress','resolved'), acknowledged_by, created_at, acknowledged_at, escalated_at)`.
- `maintenance_schedule(schedule_id, alert_id UNIQUE, technician_id, part_id, scheduled_start, status ENUM('scheduled','in_progress','completed','cancelled'), started_at, completed_at, outcome ENUM('fault_confirmed','no_fault_found','failed_already'), notes)`. A CHECK forces an outcome when status is completed.
- `technician_skills(technician_id, component_id)`.
- `alert_audit(audit_id, alert_id, old_status, new_status, changed_at, changed_by)`.
- `notifications(notification_id, user_id, alert_id, kind ENUM('new_alert','job_assigned','job_completed','escalation','low_stock'), message, created_at, read_at, sent_external)`.

Views: `v_open_alerts`, `v_machine_overview`, `v_technician_jobs` (all technicians' jobs), and two that filter by the logged-in DATABASE user (row-level security): `v_my_jobs`, `v_my_notifications`.

Stored procedures:
- `book_maintenance(IN alert_id INT, IN at DATETIME, OUT result VARCHAR(120))`: atomic booking with row locks. Picks a free technician who is certified for the alert's component and on shift at `at` (morning 06-14, afternoon 14-22, night 22-06), reserves one part, inserts the schedule row. Result text starts with `BOOKED`, `REFUSED` or `ERROR`. Call it with `CALL book_maintenance(%s, %s, @r)` then `SELECT @r`.
- `start_job(schedule_id)` and `complete_job(schedule_id, outcome, notes)`: only the technician who owns the job can run them (checked by DB login name).
- `mark_notification_read(id)`, `mark_all_notifications_read()`: act on the logged-in DB user's own rows.
- `escalate_stale_alerts(hours)`: service use only (worker).

Triggers already do the following automatically (do NOT reimplement in Python): audit every alert status change; on job completion resolve the alert, free the technician and add a maintenance_log row; create notifications for new alerts, job assignment, job completion and low stock.

### MongoDB database `pdm`
- `telemetry` (time-series, timeField `ts`, metaField `machine_id`): `ts, machine_id, volt, rotate, pressure, vibration`. Hourly, 100 machines, Jan 2015 to Jan 2016.
- `errors`: `machine_id, ts, error_code` (error1..error5).
- `predictions`: `machine_id, model_version, ts, risk_score (0..1), threshold, alert_id|null, top_component|null, explanation: [{feature, shap}]` (explanation present for flagged rows). Indexes: `{machine_id:1, ts:-1}`, sparse `{alert_id:1}`.
- `model_runs`: `algorithm, params, metrics{pr_auc, precision, recall, f1}, train_period, test_period, features[], created_at, is_active`.

Note on demo data: the existing predictions and alerts are a replay of 1 to 15 November 2015. Use a "data as of" date = the latest `ts` in the relevant collection for any time window (e.g. "last 7 days"), and show it in the page header. Do not use today's date for chart windows.

Feature name display: translate `vibration_mean_24h` to "Vibration, 24-hour average", `_std_24h` to "24-hour variation", `_mean_3h` to "3-hour average", `errors_24h` to "Errors in last 24 hours", `hours_since_compN` to "Hours since compN was serviced", `age` to "Machine age", `model_modelN` to "Machine model".

### Accounts and database logins
- App users (table `users`, password `demo123`): supervisor `r.sharma`; technicians `t.rao`, `a.nair`, `s.iyer`, `m.khan`, `p.das`.
- Database logins (host localhost): supervisor `r.sharma` / `sup123` (role pdm_supervisor); technicians same usernames / `tech123` (role pdm_technician); service login `pdm_user` (all privileges, from `.env`).
- Add to `.env`: `SESSION_SECRET`, `SUP_DB_USER=r.sharma`, `SUP_DB_PASSWORD=sup123`, `TECH_DB_PASSWORD=tech123`, optional `TELEGRAM_BOT_TOKEN`. Existing keys: `MYSQL_*`, `MONGO_URI`, `MONGO_DB`.

## 4. Which database login each part uses (security design, keep exactly)
- **Login check and background worker**: service login `pdm_user`.
- **Supervisor pages**: a connection opened as the supervisor's DB login. It can read most tables and views, update alert status fields and stock quantity, and call `book_maintenance`. It cannot read password hashes or delete anything.
- **Technician pages**: a connection opened AS THAT TECHNICIAN (`user = their username`, password `TECH_DB_PASSWORD`). Jobs are read only from `v_my_jobs`; actions only through `start_job` and `complete_job`; notifications only through `v_my_notifications` and the mark-read procedures. This is what makes row-level security real: the app physically cannot show another technician's jobs.
- Read-only context for a technician's job (machine sensor trend from MongoDB, the prediction's explanation, machine maintenance history) may use the service connection, but ONLY after confirming the job id appears in that technician's `v_my_jobs`.
- Open a short-lived connection per request and close it. A tiny helper module `db.py` provides: `service_conn()`, `supervisor_conn()`, `technician_conn(username)`, `mongo()`.

## 5. Tech stack (no build step)
Python 3.11, FastAPI, Jinja2 server-rendered templates (real multi-page site), HTMX for partial refresh/polling, Chart.js (CDN) for charts, plain CSS (a small CSS framework via CDN such as Pico.css is acceptable). `SessionMiddleware` with a signed cookie. Add to `requirements.txt` and install: `jinja2 python-multipart itsdangerous httpx`. Run with `uvicorn app.main:app --reload`.

Suggested structure:
```
app/
  main.py            # app creation, routers, startup of the worker
  config.py          # reads .env
  db.py              # connection helpers (section 4)
  security.py        # password check, session user, role guards, CSRF token
  worker.py          # background allocation loop (section 7)
  sql_queries.py     # every SQL string used for pages and analytics, with comments
  mongo_queries.py   # every Mongo query/aggregation pipeline, with comments
  routers/ auth.py supervisor.py technician.py notifications.py
  templates/ base.html, partials/, supervisor/, technician/
  static/ css/app.css  js/charts.js
tests/test_smoke.py
```

## 6. Pages

### Public
- `/login`: username and password. On success redirect by role. Wrong login shows a friendly error. Limit repeated failures (e.g. 5 per minute per username, in memory). `/logout`.

### Supervisor (role guard: supervisor; desktop-first, responsive)
1. `/supervisor` **Overview**: KPI cards (machines, open alerts, active jobs, free technicians, unread notifications); fleet risk table (MongoDB aggregation: latest prediction per machine, joined in the app with `v_machine_overview`), sortable, risk bar, flag when risk >= threshold; live alert feed (HTMX refresh every 10 s).
2. `/machines` and `/machines/{id}`: detail page with model, age, threshold and costs; risk history chart (predictions, last 14 days of data); 4 sensor charts (telemetry, last 7 days, hourly); error counts by type (errors, last 30 days); maintenance history table (maintenance_log); open alerts.
3. `/alerts` list with filters (status, machine, date range) and `/alerts/{id}` detail: risk vs threshold, likely component (label it "estimated"), SHAP bar chart from the prediction document (use `mongo_prediction_id`), status timeline from `alert_audit`, assigned technician and part, and actions: **Acknowledge** (sets status acknowledged, acknowledged_by, acknowledged_at) and **Book technician and part** (`CALL book_maintenance(id, NOW(), @r)`; show the returned message, including refusal reasons such as no certified technician on shift or out of stock).
4. `/allocation` **Allocation board**: three columns (Waiting, Scheduled/In progress, Completed recently). Show technician availability with shift and skills. Button "Run allocation now" (books every waiting alert) and a toggle for the automatic worker. Show the last result message per waiting alert.
5. `/schedule`: jobs per technician for the coming days (from `maintenance_schedule`), plus status filter.
6. `/technicians`: name, shift, skills, current status, jobs completed, % of jobs where a fault was confirmed, average job duration (SQL aggregates).
7. `/inventory`: stock per component with reorder level and a clear low-stock flag; restock form (UPDATE quantity_available; this fires the DB trigger notifications).
8. `/analytics`: see section 8.
9. `/models`: table of `model_runs` (active one highlighted), bar chart comparing PR-AUC/precision/recall/F1, and the feature list of the active model. Add a note: "Models are trained offline; results come from the model registry in MongoDB."
10. `/audit`: `alert_audit` log with filters.
11. `/system`: proof of the two-database design: row/document counts for every MySQL table and MongoDB collection, worker status (last run time, bookings made, last errors), DB connectivity.
12. `/notifications` (shared, see below).

### Technician (role guard: technician; MOBILE-FIRST, big touch targets, bottom tab bar)
1. `/tech` **My jobs**: cards for jobs in status scheduled or in_progress from `v_my_jobs`, soonest first, with machine, component to check, risk, planned time.
2. `/tech/jobs/{id}`: job detail: why the system flagged this machine (top 3 to 5 positive SHAP reasons in plain language, section 3 name mapping), a small sensor trend chart for that machine (last 3 days of data), recent maintenance history of the machine. Actions: **Start job** (`CALL start_job`), then **Complete** form with outcome (radio buttons: "Fault confirmed and fixed", "No fault found", "Machine had already failed") and notes (`CALL complete_job`). Show clear success or error messages.
3. `/tech/history`: completed jobs (from `v_my_jobs`).
4. `/tech/profile`: shift, skills (service connection, own username only), availability.
5. `/notifications` (shared).

### Shared
- `/notifications`: list from `v_my_notifications`, unread highlighted, "mark read" and "mark all read" through the procedures. A bell icon with unread count in the header, refreshed with HTMX every 15 s. Clicking a notification opens the related alert (supervisor) or job (technician).
- Friendly 403 and 404 pages. Empty states for every list.

## 7. Background worker (`worker.py`)
Started with the app (FastAPI lifespan), runs every 60 seconds, uses the service login, never crashes the app (catch and record errors):
1. **Auto-allocation**: for every alert with status `open` or `acknowledged` and no schedule, call `book_maintenance(alert_id, NOW(), @r)`. Keep counts and the latest result message per alert in memory for `/allocation` and `/system`. Can be switched off from `/allocation`.
2. `CALL escalate_stale_alerts(2)`.
3. **External notifications (Phase 3, optional)**: if `TELEGRAM_BOT_TOKEN` is set, send unsent notifications (`sent_external = 0`) to users with a `telegram_chat_id` via the Telegram Bot API with `httpx`, then set `sent_external = 1`.

## 8. Analytics page (`/analytics`)
Each card: title, chart or table, one-line takeaway, and a data-source label. Use SQL for operational facts and MongoDB for sensor/prediction facts.

MySQL cards:
- A1 Alert accuracy: completed jobs by outcome (donut) and % fault_confirmed.
- A2 Accuracy by machine model: outcomes grouped by `machines.model`.
- A3 Average time from alert creation to job completion (hours), overall and per component.
- A4 Technician workload: completed jobs per technician (bar).
- A5 Alerts per day (line).
- A6 Components at or below reorder level.

MongoDB cards (aggregation pipelines):
- B1 Risk distribution of the latest prediction per machine (`$bucket`).
- B2 Top 5 machines with rising vibration: last 7 days of data vs the 7 days before (`$group` by machine and period, `$arrayToObject`, `$sort`).
- B3 Fleet-wide daily average of each sensor, last 30 days of data.
- B4 Predictions per day and share above threshold.

## 9. UI and quality requirements
- Clean, consistent design; one accent colour; light theme (dark mode optional). Responsive down to 360 px width. Never rely on colour alone (use text labels like "High risk").
- Sensible loading and error messages. No raw stack traces shown to users.
- Protect every POST form with a CSRF token. Use `SameSite=Lax` cookies. Escape all output (Jinja autoescape stays on).
- Timestamps shown as `DD Mon YYYY HH:MM`.
- Add `tests/test_smoke.py` (pytest, FastAPI TestClient): login works for each role, role guards return 403, technician cannot open another technician's job, every page returns 200 for the right role.

## 10. Phases (stop and report after each one)
- **Phase 1 foundation**: config, db helpers, security, base layout, login/logout, notifications (bell + page), technician pages (jobs, detail with start and complete, history, profile). Verify the full technician loop.
- **Phase 2 supervisor core**: overview, alerts list and detail with actions, allocation board, schedule, technicians, inventory, worker. Verify auto-allocation and notifications end to end.
- **Phase 3 insight**: machine pages, analytics, models, audit, system page.
- **Phase 4 polish**: responsive fixes, empty states, error pages, smoke tests, README section "How to run the app".
- **Reserved for later (the owner's assistant will provide)**: a live telemetry intake endpoint `POST /api/telemetry` and a "score now" action. Leave a clearly commented placeholder, do not invent them.

## 11. End-to-end acceptance scenario (run it and report results)
1. Run `python ml/score.py` once so predictions and alerts exist.
2. Log in as `r.sharma`: Overview shows KPIs and fleet table; open an alert and see its SHAP chart and audit timeline.
3. In MySQL Workbench insert a test alert (machine 7, comp2, status 'open', risk 0.9, created_at NOW()). Within 15 seconds the supervisor bell shows a "New alert" notification. Within about a minute the worker books it and the assigned technician receives a "New job" notification.
4. On a phone-width window log in as that technician: see the job, press Start, then Complete with an outcome. The supervisor receives "Job finished", the alert becomes resolved, the technician becomes free.
5. A technician opening `/supervisor` gets 403. A technician opening another technician's job id gets 403 or 404.
6. Restock a part from `/inventory`; a low-stock notification appears when a part drops to its reorder level.
7. `/analytics`, `/models` and `/system` load with real data and source labels.
