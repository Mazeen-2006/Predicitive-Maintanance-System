---
name: "dbms-predictive-maintenance-project"
description: "Mazeen's combined DBMS mini project + AIML project — predictive maintenance & maintenance resource optimization system on the Azure PdM dataset; schema, diagrams, differentiators"
---

- Doing one project that covers both the DBMS mini project and the AIML course project
- Topic: predictive maintenance for industrial machines (risk score, alert, technician + spare part scheduling)
- Dataset: Microsoft Azure Predictive Maintenance (Kaggle, 100 machines, hourly telemetry 2015); operational layer (users, alerts, stock, schedule) is simulated
- Final schema is 12 tables: MACHINES, TELEMETRY, ERRORS, COMPONENTS, MAINTENANCE_LOG, MODEL_REGISTRY, PREDICTIONS, PREDICTION_FEATURES, USERS, ALERTS, SPARE_PARTS_INVENTORY, MAINTENANCE_SCHEDULE
- Wants it to be more of a DBMS project than an AIML project
- Relational schema, Chen ER diagram, and DFD levels 0-2 are drawn and reviewed with the mentor
- Differentiators: explainable (SHAP) risk scores, cost-aware per-machine alert thresholds, transactional technician + part booking
- Evaluator asked for a progress demo; wants a simulation that is deployed/shareable, with real model training to follow later
- 2026-11-30: restarting the project from scratch; a NoSQL component is now mandatory; wants a methodology first (how and what will be done)
- 2026-11-30: decided stack: MongoDB as the NoSQL component, MySQL as the relational DB; wants the project divided into steps with how-to for each
- 2026-12-01: wants it to be a real-life tool that helps technicians in the real world; working step-by-step (Claude gives one task, user does it); keeping 5 technicians; chose Windows + MySQL + MongoDB local setup, progress so far: tables, data loaded, seed, views/triggers done
