# RV COLLEGE OF ENGINEERING®, BENGALURU-560059
*(Autonomous Institution Affiliated to VTU, Belagavi)*

## DEPARTMENT OF COMPUTER SCIENCE AND ENGINEERING

# Polyglot Predictive Maintenance and Automated Maintenance Allocation System

**Mini-Project Report**

*Submitted by*

**NAME OF CANDIDATE 1** — **USN**  
**NAME OF CANDIDATE 2** — **USN**

*in partial fulfillment for the requirement of 5th Semester*  
**DATABASE MANAGEMENT SYSTEMS (CD252IA)**

*Under the Guidance of*  
**[Guide Name], [Designation], Dept. of CSE, RVCE**

**Academic Year 2025 – 2026**

---

## CERTIFICATE

Certified that the project work titled **‘Polyglot Predictive Maintenance and Automated Maintenance Allocation System’** is carried out by **[Student Names] ([USNs])**, who are bonafide students of R. V. College of Engineering, Bengaluru, in partial fulfillment of the curriculum requirement of 5th Semester Database Management Systems (CD252IA) Laboratory Mini Project during the academic year 2025–2026. It is certified that all corrections/suggestions indicated for the Internal Assessment have been incorporated in the report. The report has been approved as it satisfies the academic requirements in all respects of laboratory mini-project work prescribed by the institution.

| Signature of Faculty In-charge | Head of the Department |
| :--- | :--- |
| Dept. of CSE, RVCE | Dept. of CSE, RVCE |

**External Examination**

| Name of Examiners | Signature with Date |
| :--- | :--- |
| 1. | |
| 2. | |

---

## ACKNOWLEDGEMENT

We express our sincere gratitude to **Dr. [Principal Name]**, Principal, RV College of Engineering, and **Dr. [HOD Name]**, Professor and Head, Department of Computer Science and Engineering, for providing the infrastructure and academic environment necessary to carry out this mini-project.

We are deeply indebted to our project guide, **[Guide Name]**, [Designation], Department of Computer Science and Engineering, for their continuous guidance, constructive feedback, and encouragement throughout the design and implementation of this database-driven system.

Finally, we thank our classmates, lab instructors, and families for their constant support during the completion of this work.

---

## ABSTRACT

Industrial plants generate high-frequency sensor telemetry alongside structured operational records such as maintenance logs, spare-parts inventory, technician shifts, and work-order schedules. Storing both workloads in a single database engine creates architectural tension: relational databases excel at ACID transactions, foreign-key integrity, and row-level locking, whereas document and time-series stores handle high-volume, semi-structured sensor streams and nested machine-learning explanations more naturally.

This project implements a **Polyglot Predictive Maintenance and Automated Maintenance Allocation System** combining **MySQL 8 (InnoDB)** for transactional operations and **MongoDB** for time-series telemetry (876,100 hourly readings across 100 machines), error logs (3,919 events), ML model registry metadata, and prediction documents with SHAP feature explanations (11,200 scored records). An offline scikit-learn pipeline trains and evaluates three classifiers—Logistic Regression, Random Forest, and Gradient Boosting—and computes machine-specific cost-sensitive alert thresholds. Operational allocation, audit logging, and notification delivery are enforced directly inside MySQL using stored procedures (`book_maintenance`, `start_job`, `complete_job`), row-level security views (`v_my_jobs`, `v_my_notifications`), triggers, and database roles (`pdm_supervisor`, `pdm_technician`). A multi-page FastAPI + Jinja2 + HTMX + Chart.js web portal serves both plant supervisors (desktop-first analytics, alert triage, allocation board, inventory) and field technicians (mobile-first job execution). Automated smoke tests verify role guards, cross-technician isolation, and HTTP 200 availability across all 22 application routes.

---

## TABLE OF CONTENTS

- Acknowledgement ........................................................................ i
- Abstract ....................................................................................... ii
- Table of Contents ....................................................................... iii
- List of Figures ............................................................................ iv
- 1. Introduction ............................................................................ 1
  - 1.1 Objective ............................................................................. 2
  - 1.2 Scope ................................................................................... 2
- 2. Software Requirement Specification ........................................ 3
  - 2.1 Software Requirements ........................................................ 3
  - 2.2 Hardware Requirements ....................................................... 3
  - 2.3 Functional Requirements .................................................... 4
  - 2.4 Non-Functional Requirements ............................................ 5
- 3. Entity Relationship Diagram ................................................... 6
- 4. Detailed Design (Data Flow Diagrams) ................................. 8
  - 4.1 DFD Level 0 ....................................................................... 8
  - 4.2 DFD Level 1 ....................................................................... 9
- 5. Relational Schema and Normalization ................................... 10
- 6. NoSQL Database Design (MongoDB) ................................... 14
- 7. Results and Discussions ....................................................... 16
- 8. Conclusion ............................................................................ 19
- 9. References ............................................................................ 20
- 10. Appendix: Snapshots ........................................................... 21

---

## LIST OF FIGURES

- **Figure 3.1**: Entity Relationship (ER) Diagram of the MySQL `pdm` Operational Database
- **Figure 4.1**: Context-Level Data Flow Diagram (DFD Level 0)
- **Figure 4.2**: Detailed Data Flow Diagram (DFD Level 1)
- **Figure 5.1**: Normalized Relational Schema Diagram of `pdm`
- **Figure 7.1**: Model Performance Comparison (`logistic_regression`, `random_forest`, `gradient_boosting`)
- **Figure 10.1 – 10.6**: Application Interface Snapshots (Login, Supervisor Overview, Alert Detail with SHAP, Allocation Board, Analytics, Technician Mobile View)

---

## 1. INTRODUCTION

### Preamble
Unplanned equipment downtime in manufacturing plants results in severe production losses, emergency repair premiums, and safety hazards. Traditional maintenance strategies fall into two extremes: *reactive maintenance* (repairing equipment only after failure) and *time-based preventive maintenance* (servicing equipment on fixed calendar intervals regardless of actual wear). Predictive Maintenance (PdM) bridges this gap by continuously monitoring machine telemetry—voltage, rotation speed, pressure, and vibration—to forecast impending component failures before they occur.

From a Database Management Systems perspective, a real-world predictive maintenance platform is inherently **polyglot**. High-frequency sensor readings (hundreds of thousands of time-series points) and variable-length machine learning explainability payloads (such as per-feature SHAP attributions) map naturally to a document/time-series store (**MongoDB**). Conversely, maintenance work orders, technician shift schedules, component certifications, spare-parts inventory reservations, audit trails, and role-based access control demand strict ACID transactions, referential integrity, and pessimistic row locking (**MySQL InnoDB**).

**Innovative Component:** Rather than treating the database as a passive CRUD store, this system pushes critical business invariants into the database layer itself:
1. **Atomic Deadlock-Free Allocation (`book_maintenance`)**: A MySQL stored procedure acquires `FOR UPDATE` row locks in a strict canonical order (`alerts` → `spare_parts_inventory` → `users`) to atomically match an alert to a certified, free, on-shift technician and reserve one spare part.
2. **Database-Enforced Row-Level Security**: Each technician authenticates to MySQL using their own database login (`t.rao`, `a.nair`, `s.iyer`, `m.khan`, `p.das`) under the `pdm_technician` role, reading only from `SQL SECURITY DEFINER` views (`v_my_jobs`, `v_my_notifications`) filtered by `SUBSTRING_INDEX(USER(), '@', 1)`.
3. **Cost-Sensitive Thresholding & SHAP Explainability**: Each machine stores its own `computed_threshold` derived from `false_alarm_cost` vs. `missed_failure_cost`, and every flagged prediction stores plain-language SHAP feature attributions in MongoDB.

### 1.1 Objective
- Design and implement a hybrid **MySQL + MongoDB** database architecture separating transactional plant operations from high-volume sensor telemetry and ML artifacts.
- Enforce data integrity, auditability, and automated notifications at the database tier using **triggers**, **views**, **stored procedures**, and **MySQL roles**.
- Train and evaluate predictive failure models offline and store predictions, model registry metrics, and SHAP explanations in MongoDB.
- Build a role-segregated, multi-page web application using **FastAPI**, **Jinja2**, **HTMX**, and **Chart.js** for both **Supervisors** (fleet risk, allocation, inventory, analytics) and **Technicians** (mobile-first job execution).

### 1.2 Scope
The system models a fleet of **100 industrial machines** (`model1`–`model4`), **4 maintainable components** (`comp1`–`comp4`), **1 supervisor**, and **5 shift-based technicians** across three shifts (`morning`, `afternoon`, `night`). Historical telemetry spans **January 2015 to January 2016** (876,100 hourly records), with an operational replay window of **1–15 November 2015** generating 11,200 scored predictions and 51 tracked alerts/work orders. Live telemetry ingestion (`POST /api/telemetry`) is reserved as an extension hook.

---

## 2. SOFTWARE REQUIREMENT SPECIFICATION

### Preamble
This chapter specifies the software, hardware, functional, and non-functional requirements necessary to develop, deploy, and operate the Predictive Maintenance System.

### 2.1 Software Requirements
- **Operating System**: Windows 10/11 (64-bit) or Linux
- **Programming Language**: Python 3.11+ (verified on Python 3.13.14)
- **Relational DBMS**: MySQL 8.0+ (InnoDB storage engine)
- **NoSQL DBMS**: MongoDB 6.0+ (with Time-Series collection support)
- **Web Framework & Libraries**: FastAPI, Uvicorn, Jinja2, `python-multipart`, `itsdangerous`, `httpx`, `PyMySQL`, `pymongo`, `python-dotenv`
- **Frontend Technologies**: HTML5, CSS3, HTMX 2.0 (partial polling), Chart.js 4.4 (visualizations)
- **Machine Learning Stack**: `scikit-learn`, `shap`, `pandas`, `numpy`, `joblib`
- **Testing Framework**: `pytest` with FastAPI `TestClient`

### 2.2 Hardware Requirements
- **Processor**: Dual-core 2.4 GHz or higher (Intel Core i5 / AMD Ryzen 5 recommended for ML training and SHAP computation)
- **RAM**: Minimum 8 GB (16 GB recommended when aggregating 876k+ telemetry documents)
- **Storage**: Minimum 2 GB free disk space for MySQL datafiles, MongoDB collections, and Python virtual environment
- **Display**: Desktop monitor (1280×720+) for Supervisor dashboards; mobile viewport (360 px+) for Technician interface

### 2.3 Functional Requirements
1. **Authentication & Role-Based Access Control (`auth.py`, `security.py`)**:
   - Verify user credentials against salted PBKDF2-HMAC-SHA256 hashes (`100,000` iterations) using constant-time `hmac.compare_digest`.
   - Rate-limit failed logins (5 attempts per minute per username in memory).
   - Redirect authenticated users by role (`/supervisor` or `/tech`) and enforce `403 Forbidden` on unauthorized routes.
2. **Supervisor Operations (`/supervisor`, `/alerts`, `/allocation`, `/schedule`, `/technicians`, `/inventory`)**:
   - Display real-time KPIs, sortable fleet risk table (joining MySQL `v_machine_overview` with latest MongoDB predictions), and an HTMX-polled live alert feed (every 10 seconds).
   - Filter alerts by status, machine ID, and date range; inspect SHAP feature contributions and `alert_audit` timelines; acknowledge alerts and trigger atomic booking (`CALL book_maintenance`).
   - Manage a 3-column Allocation Board (*Waiting*, *Scheduled/In progress*, *Completed recently*) with manual "Run allocation now" and background worker toggle.
   - Monitor technician shifts, skills, fault-confirmation rates, and spare-parts stock levels (triggering low-stock notifications when `quantity_available <= reorder_level`).
3. **Supervisor Analytics & System Insight (`/machines`, `/analytics`, `/models`, `/audit`, `/system`)**:
   - Inspect per-machine 14-day risk history, 7-day hourly sensor trends (voltage, rotation, pressure, vibration), 30-day error counts, and maintenance history.
   - Present 10 analytics cards (A1–A6 from MySQL, B1–B4 from MongoDB aggregation pipelines) with data-source attribution.
   - Display `model_runs` comparison charts, full `alert_audit` history, and live MySQL/MongoDB row/document counts.
4. **Technician Mobile Workflow (`/tech`, `/tech/jobs/{id}`, `/tech/history`, `/tech/profile`)**:
   - View only assigned active jobs from `v_my_jobs`, inspect top positive SHAP reasons in plain language and 3-day sensor trends, start jobs (`CALL start_job`), and complete jobs (`CALL complete_job`) with mandatory outcome and notes.
5. **Notifications & Background Worker (`/notifications`, `worker.py`)**:
   - Automatically poll unread counts every 15 seconds via HTMX, mark individual or all notifications read via stored procedures, auto-allocate waiting alerts every 60 seconds, escalate stale alerts (`escalate_stale_alerts(2)`), and optionally dispatch Telegram alerts.

### 2.4 Non-Functional Requirements
- **Security**: Parameterized SQL queries across all modules (zero string-formatted SQL), CSRF tokens on every POST form, `SameSite=Lax` signed session cookies, and dual-layer authorization (app role guard + restricted MySQL logins).
- **Concurrency & Atomicity**: Pessimistic row-level locking (`SELECT ... FOR UPDATE`) inside `book_maintenance` prevents double-booking technicians or overselling spare parts.
- **Responsiveness**: Clean light-theme UI responsive down to 360 px width, with text labels supplementing all color indicators.
- **Reliability**: Background worker isolates exceptions into an in-memory error log without crashing the FastAPI process; friendly 403/404/500 pages hide raw stack traces.

---

## 3. ENTITY RELATIONSHIP DIAGRAM

### Preamble
The relational database `pdm` captures all structured operational entities in MySQL (InnoDB). Figure 3.1 illustrates the 10 core tables, their primary/foreign keys, and cardinality constraints.

```mermaid
erDiagram
    MACHINES ||--o{ MAINTENANCE_LOG : "has"
    MACHINES ||--o{ ALERTS : "triggers"
    COMPONENTS ||--o{ MAINTENANCE_LOG : "serviced_in"
    COMPONENTS ||--o{ ALERTS : "suspected_in"
    COMPONENTS ||--|| SPARE_PARTS_INVENTORY : "stocked_as"
    COMPONENTS ||--o{ TECHNICIAN_SKILLS : "certified_for"
    USERS ||--o{ TECHNICIAN_SKILLS : "holds"
    USERS ||--o{ ALERTS : "acknowledges"
    USERS ||--o{ MAINTENANCE_SCHEDULE : "assigned_to"
    USERS ||--o{ NOTIFICATIONS : "receives"
    ALERTS ||--o| MAINTENANCE_SCHEDULE : "scheduled_via"
    ALERTS ||--o{ ALERT_AUDIT : "audited_in"
    ALERTS ||--o{ NOTIFICATIONS : "generates"
    SPARE_PARTS_INVENTORY ||--o{ MAINTENANCE_SCHEDULE : "reserves"

    MACHINES {
        int machine_id PK
        varchar model
        int age
        decimal false_alarm_cost
        decimal missed_failure_cost
        decimal computed_threshold
    }
    COMPONENTS {
        varchar component_id PK
        varchar component_name
    }
    USERS {
        int user_id PK
        varchar username UK
        varchar password_hash
        enum role
        enum availability_status
        enum shift_name
        varchar telegram_chat_id
    }
    SPARE_PARTS_INVENTORY {
        int part_id PK
        varchar component_id UK,FK
        int quantity_available
        int reorder_level
    }
    ALERTS {
        int alert_id PK
        int machine_id FK
        char mongo_prediction_id
        decimal risk_score
        varchar likely_component_id FK
        enum status
        int acknowledged_by FK
        datetime created_at
        datetime acknowledged_at
        datetime escalated_at
    }
    MAINTENANCE_SCHEDULE {
        int schedule_id PK
        int alert_id UK,FK
        int technician_id FK
        int part_id FK
        datetime scheduled_start
        enum status
        datetime started_at
        datetime completed_at
        enum outcome
        text notes
    }
    MAINTENANCE_LOG {
        int maintenance_id PK
        int machine_id FK
        varchar component_id FK
        datetime event_time
        enum maintenance_type
        tinyint is_failure
    }
    TECHNICIAN_SKILLS {
        int technician_id PK,FK
        varchar component_id PK,FK
    }
    ALERT_AUDIT {
        int audit_id PK
        int alert_id FK
        varchar old_status
        varchar new_status
        datetime changed_at
        varchar changed_by
    }
    NOTIFICATIONS {
        int notification_id PK
        int user_id FK
        int alert_id FK
        enum kind
        varchar message
        datetime created_at
        datetime read_at
        boolean sent_external
    }
```
*Figure 3.1: Entity Relationship (ER) Diagram of the MySQL `pdm` Operational Database.*

### ER Description
- **`machines` & `components`**: Represent the 100 physical assets and 4 standardized sub-assemblies (`comp1`–`comp4`). Each machine stores cost parameters (`false_alarm_cost`, `missed_failure_cost`) and its derived `computed_threshold`.
- **`users` & `technician_skills`**: `users` stores both supervisors and technicians; `technician_skills` resolves the M:N certification relationship between technicians and components via a composite primary key `(technician_id, component_id)`.
- **`alerts` & `maintenance_schedule`**: `alerts` links to MongoDB via `mongo_prediction_id` (`CHAR(24)` ObjectId string). Each alert maps to at most one active/completed work order (`alert_id UNIQUE` in `maintenance_schedule`), creating a 1:0..1 relationship.
- **`spare_parts_inventory`**: Maintains a 1:1 stock record per `component_id` with a `reorder_level` threshold.
- **`alert_audit` & `notifications`**: Automatically populated by database triggers (`trg_alert_created`, `trg_alert_status_change`, `trg_notify_*`) to guarantee an immutable audit trail and timely user alerts.

---

## 4. DETAILED DESIGN (DATA FLOW DIAGRAMS)

### Preamble
Data Flow Diagrams (DFDs) model how telemetry, predictions, work orders, and notifications move between external actors, application processes, and the dual MySQL/MongoDB data stores.

### 4.1 DFD Level 0 (Context Diagram)

```mermaid
flowchart LR
    SUP["Supervisor"]
    TECH["Technician"]
    ML["Offline ML Pipeline"]
    SYS(("Predictive Maintenance<br/>& Allocation System"))

    ML -->|"Telemetry, Predictions & SHAP"| SYS
    SUP -->|"Acknowledge, Book, Restock, Filters"| SYS
    SYS -->|"Risk Overview, Analytics, Alerts"| SUP
    TECH -->|"Start Job, Complete Outcome & Notes"| SYS
    SYS -->|"Assigned Jobs, SHAP Reasons, Sensor Trends"| TECH
```
*Figure 4.1: Context-Level Data Flow Diagram (DFD Level 0).*

At Level 0, three external entities interact with the system:
1. **Offline ML Pipeline** ingests historical telemetry/errors, trains models, and writes predictions, SHAP explanations, and model metrics.
2. **Supervisor** monitors plant-wide risk, inspects alerts and analytics, triggers or toggles maintenance allocation, and manages spare-parts inventory.
3. **Technician** views their personal queue of scheduled jobs, inspects plain-language failure explanations, and records repair outcomes.

### 4.2 DFD Level 1 (Detailed Process Decomposition)

```mermaid
flowchart TD
    SUP["Supervisor"] -->|"1. Login / Actions"| P1["1.0 Auth & Role Guard"]
    TECH["Technician"] -->|"1. Login / Job Updates"| P1

    P1 -->|"Verify PBKDF2 Hash"| D_USERS[("MySQL: users")]
    P1 -->|"Supervisor Session"| P2["2.0 Alert & Allocation Engine"]
    P1 -->|"Technician Session"| P3["3.0 Technician Job Execution"]
    P1 -->|"Supervisor Session"| P4["4.0 Fleet & Analytics Engine"]

    P2 -->|"CALL book_maintenance"| D_OPS[("MySQL: alerts, schedule, inventory")]
    W["Background Worker (60s)"] -->|"Auto-book & Escalate"| P2
    D_OPS -->|"Triggers"| P5["5.0 Audit & Notification Service"]
    P5 -->|"Insert"| D_NOTIF[("MySQL: alert_audit, notifications")]

    P3 -->|"SELECT v_my_jobs / CALL start_job, complete_job"| D_OPS
    P3 -->|"Read SHAP & 3d Telemetry"| D_MONGO[("MongoDB: predictions, telemetry")]

    P4 -->|"SQL Aggregates"| D_OPS
    P4 -->|"Aggregation Pipelines"| D_MONGO
    P4 -->|"Dashboard Charts & KPIs"| SUP
    P5 -->|"HTMX Bell & List"| SUP
    P5 -->|"HTMX Bell & List"| TECH
```
*Figure 4.2: Detailed Data Flow Diagram (DFD Level 1).*

---

## 5. RELATIONAL SCHEMA AND NORMALIZATION

### Preamble
All 10 tables in `pdm` are designed in **Boyce-Codd Normal Form (BCNF)** to eliminate insertion, update, and deletion anomalies while preserving fast indexed lookups for operational dashboards.

### 5.1 Normalized Relational Schema
1. **`machines`** (`<u>machine_id</u>`, `model`, `age`, `false_alarm_cost`, `missed_failure_cost`, `computed_threshold`)
2. **`components`** (`<u>component_id</u>`, `component_name`)
3. **`users`** (`<u>user_id</u>`, `username` [UQ], `password_hash`, `role`, `availability_status`, `shift_name`, `telegram_chat_id`)
4. **`technician_skills`** (`<u>technician_id</u>` [FK], `<u>component_id</u>` [FK])
5. **`spare_parts_inventory`** (`<u>part_id</u>`, `component_id` [UQ, FK], `quantity_available`, `reorder_level`)
6. **`alerts`** (`<u>alert_id</u>`, `machine_id` [FK], `mongo_prediction_id`, `risk_score`, `likely_component_id` [FK], `status`, `acknowledged_by` [FK], `created_at`, `acknowledged_at`, `escalated_at`)
7. **`maintenance_schedule`** (`<u>schedule_id</u>`, `alert_id` [UQ, FK], `technician_id` [FK], `part_id` [FK], `scheduled_start`, `status`, `started_at`, `completed_at`, `outcome`, `notes`)
8. **`maintenance_log`** (`<u>maintenance_id</u>`, `machine_id` [FK], `component_id` [FK], `event_time`, `maintenance_type`, `is_failure`)
9. **`alert_audit`** (`<u>audit_id</u>`, `alert_id` [FK], `old_status`, `new_status`, `changed_at`, `changed_by`)
10. **`notifications`** (`<u>notification_id</u>`, `user_id` [FK], `alert_id` [FK], `kind`, `message`, `created_at`, `read_at`, `sent_external`)

### 5.2 Normalization Analysis
- **First Normal Form (1NF)**: Every attribute is atomic; no repeating groups exist. Technician certifications are stored as individual rows in `technician_skills` rather than comma-separated strings in `users`.
- **Second Normal Form (2NF)**: Every non-key attribute is fully functionally dependent on the entire primary key. The only composite-key table, `technician_skills(technician_id, component_id)`, is an all-key relation with no partial dependencies.
- **Third Normal Form (3NF) & BCNF**: No transitive dependencies exist. Component names reside solely in `components` (not duplicated in `spare_parts_inventory` or `maintenance_log`), machine metadata resides solely in `machines` (not duplicated in `alerts`), and every determinant in every table is a candidate key.
- **Controlled Constraints & Active Database Objects**:
  - `CHECK (status <> 'completed' OR outcome IS NOT NULL)` on `maintenance_schedule` guarantees every completed job records a diagnostic outcome (`fault_confirmed`, `no_fault_found`, or `failed_already`).
  - **Views**: `v_open_alerts`, `v_machine_overview`, `v_technician_jobs`, and `SQL SECURITY DEFINER` row-level views `v_my_jobs` and `v_my_notifications`.
  - **Triggers**: `trg_alert_created`, `trg_alert_status_change`, `trg_schedule_completed`, `trg_notify_new_alert`, `trg_notify_job_assigned`, `trg_notify_job_done`, `trg_notify_low_stock`.
  - **Stored Procedures**: `book_maintenance`, `start_job`, `complete_job`, `mark_notification_read`, `mark_all_notifications_read`, `escalate_stale_alerts`.

---

## 6. NOSQL DATABASE DESIGN (MONGODB)

### Preamble
MongoDB (`pdm` database) complements MySQL by storing high-volume sensor streams, error logs, ML predictions, and model registry metadata that do not require multi-table ACID joins.

### 6.1 Collection Design and Data Description
1. **`telemetry` (Time-Series Collection — 876,100 documents)**
   - Configured with `timeField: "ts"` and `metaField: "machine_id"`.
   - Stores hourly readings (`volt`, `rotate`, `pressure`, `vibration`) for all 100 machines from January 2015 to January 2016.
   - Time-series bucketing compresses storage and accelerates 3-day, 7-day, and 30-day range scans.
2. **`errors` (3,919 documents)**
   - Schema: `{ machine_id, ts, error_code }` (`error1`–`error5`).
   - Used for 24-hour rolling error feature engineering and 30-day per-machine error histograms.
3. **`predictions` (11,200 documents)**
   - Schema: `{ machine_id, model_version, ts, risk_score, threshold, alert_id, top_component, explanation: [{feature, shap}] }`.
   - Indexed on `{ machine_id: 1, ts: -1 }` for latest-risk lookups and sparse `{ alert_id: 1 }`.
   - Stores variable-length SHAP attribution arrays only for flagged predictions, avoiding sparse columns in MySQL.
4. **`model_runs` (3 documents)**
   - Schema: `{ algorithm, params, metrics: { pr_auc, precision, recall, f1 }, train_period, test_period, features[], created_at, is_active }`.
   - Serves as the offline ML model registry displayed on `/models`.

### 6.2 Key Aggregation Pipelines
- **Latest Risk per Machine**: `$sort` `{machine_id: 1, ts: -1}` → `$group` by `$machine_id` using `$first` (joined in Python with MySQL `v_machine_overview`).
- **Risk Buckets (B1)**: `$bucket` over `[0.0, 0.2, 0.5, 0.8, 1.01]` on latest machine risk scores.
- **Rising Vibration (B2)**: `$match` last 14 days → `$group` by `{machine_id, period}` → `$arrayToObject` → `$sort` by delta descending (`$limit 5`).
- **Fleet Daily Averages (B3) & Daily Flagged Share (B4)**: `$dateToString` daily grouping across 30 days of `telemetry` and `predictions`.

---

## 7. RESULTS AND DISCUSSIONS

### Preamble
This chapter evaluates the implemented system across three dimensions: (1) offline machine learning model performance and cost-sensitive thresholding, (2) live MySQL and MongoDB operational metrics, and (3) security, concurrency, and end-to-end web verification.

### 7.1 Machine Learning Model Comparison
Three classification algorithms were trained on `2015-01 to 2015-08` and evaluated on the out-of-time test window `2015-09 to 2015-12` (stored in MongoDB `model_runs`):

| Algorithm | Active | PR-AUC | Precision | Recall | F1-Score |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `logistic_regression` | No | 0.8127 | 0.5950 | **0.9994** | 0.7459 |
| `random_forest` | **Yes** | **0.9971** | 0.9364 | 0.9967 | 0.9656 |
| `gradient_boosting` | No | 0.9963 | **0.9457** | 0.9950 | **0.9697** |

**Discussion:** Because component failures are rare events, **PR-AUC** is far more informative than raw accuracy. Logistic Regression achieved near-perfect recall (`0.9994`) but suffered from high false-positive rates (precision `0.5950`), which would overwhelm technicians with unnecessary inspections. Both tree-ensemble models improved PR-AUC to `> 0.996` and precision to `> 0.936`. `random_forest` was selected as the active scoring model (`PR-AUC = 0.9971`), generating `11,200` predictions during the 15-day November 2015 replay.

### 7.2 Database & Operational Metrics
Live inspection of the dual database stores confirms the following operational footprint:
- **MySQL (`pdm`)**: 100 machines (`model1`: 16, `model2`: 17, `model3`: 35, `model4`: 32; mean thresholds `0.199`–`0.205`), 4 components, 6 users (1 supervisor, 5 technicians), 12 skill certifications, 4,098 historical maintenance logs, 51 alerts, 51 maintenance schedules, and 154 `alert_audit` state-transition records.
- **Work Order Outcomes**: Across the 51 completed work orders, **26** (`51.0%`) resulted in `fault_confirmed` and **25** (`49.0%`) in `no_fault_found`, demonstrating realistic alert triage where cost-sensitive thresholds intentionally trade moderate false-alarm cost against high missed-failure cost.
- **Inventory & Notifications**: Spare-parts stock (`comp1`: 3, `comp2`: 5, `comp3`: 6, `comp4`: 4; `reorder_level = 1`) is decremented atomically on booking, and `trg_notify_low_stock` fires automatically when stock reaches `<= reorder_level`.

### 7.3 Security, Concurrency, and Functional Verification
Automated smoke testing (`pytest tests/test_smoke.py -v`) executed against the FastAPI application and live MySQL/MongoDB instances passed **4/4 test suites** in `7.29 s`:
1. **Role-Based Access Control (`test_login_and_role_guards`)**: Supervisor (`r.sharma`) redirects to `/supervisor` and receives `403` on `/tech`; technician (`m.khan`) redirects to `/tech` and receives `403` on `/supervisor`, `/alerts`, `/allocation`, `/analytics`, `/inventory`, and `/system`.
2. **Row-Level Database Security (`test_technician_cannot_open_other_technicians_job`)**: Logging in as `t.rao` and requesting `m.khan`'s job (`/tech/jobs/58`) returns `404` because `t.rao`'s MySQL connection physically filters `v_my_jobs` by `USER()`.
3. **Full Route Coverage**: All **16 supervisor/shared routes** and **6 technician/shared routes** returned HTTP `200` with live database queries, Chart.js payloads, and CSRF-protected forms.

**Discussion of Architectural Trade-offs:**
- *Polyglot Split vs. Single DB*: Joining MongoDB `predictions` with MySQL `v_machine_overview` in Python (`supervisor.py`) adds a minor in-memory merge step for 100 machines, which is negligible (`< 5 ms`) while keeping 876,100 telemetry rows out of MySQL InnoDB.
- *Database-Side Business Logic*: Placing `book_maintenance`, `start_job`, `complete_job`, and notification triggers in MySQL ensures invariants hold even if rows are inserted directly via MySQL Workbench or background workers.

---

## 8. CONCLUSION

The **Polyglot Predictive Maintenance and Automated Maintenance Allocation System** successfully demonstrates how relational and NoSQL databases can be combined cleanly without compromising transactional safety or analytical flexibility. MySQL InnoDB enforces ACID work-order allocation, immutable audit trails, trigger-driven notifications, and database-level row security, while MongoDB powers high-volume time-series telemetry, error logs, model registry tracking, and SHAP explainability. The resulting FastAPI + HTMX + Chart.js web portal provides both plant supervisors and mobile field technicians with an end-to-end, verified operational workflow.

---

## 9. REFERENCES

1. R. Silberschatz, H. F. Korth, and S. Sudarshan, *Database System Concepts*, 7th ed. New York, NY, USA: McGraw-Hill, 2019.
2. Oracle Corporation, *MySQL 8.0 Reference Manual: Stored Programs, Views, Triggers, and InnoDB Locking*, 2024.
3. MongoDB Inc., *MongoDB Manual: Time Series Collections and Aggregation Pipeline*, 2024.
4. S. M. Lundberg and S.-I. Lee, "A Unified Approach to Interpreting Model Predictions," in *Advances in Neural Information Processing Systems (NeurIPS)*, vol. 30, pp. 4765–4774, 2017.
5. L. Breiman, "Random Forests," *Machine Learning*, vol. 45, no. 1, pp. 5–32, Oct. 2001.
6. S. Ramírez, *FastAPI Documentation*, 2024. [Online]. Available: https://fastapi.tiangolo.com/

---

## 10. APPENDIX: SNAPSHOTS

*(Capture and insert screenshots from `http://127.0.0.1:8000` into the final `.docx` document for the following views:)*
- **Figure 10.1**: Login Page (`/login`)
- **Figure 10.2**: Supervisor Fleet Overview (`/supervisor`) showing KPIs, live alert feed, and fleet risk table
- **Figure 10.3**: Alert Detail (`/alerts/14`) showing SHAP horizontal bar chart and `alert_audit` timeline
- **Figure 10.4**: Allocation Board (`/allocation`) showing 3-column workflow and technician availability
- **Figure 10.5**: Analytics Dashboard (`/analytics`) showing MySQL (A1–A6) and MongoDB (B1–B4) cards
- **Figure 10.6**: Technician Mobile View (`/tech` and `/tech/jobs/58` at 360 px width)
