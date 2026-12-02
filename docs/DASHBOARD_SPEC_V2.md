# Dashboard specification V2 (addendum)

This file ADDS to docs/DASHBOARD_SPEC.md. Where the two disagree, V2 wins. All "hard rules" in the first spec still apply (do not change existing database objects, parameterised SQL only, no secrets in code, source labels on analytics, per-role database logins).

## 0. Fix first
1. **Bug:** the notification bell shows an unread count (1) but the Notifications page says "No notifications yet". The count and the list must come from the same source (`v_my_notifications` through the logged-in user's own database login). Find the cause, fix it, and add a test.
2. Fix the 404 reached from the supervisor placeholder page; every link in the header and sidebar must go to a real page or be hidden until that page exists.
3. Re-skin the pages already built using section 3 below.

## 1. New database objects (already created by `sql/07_depth.sql`, do NOT modify)
- Table `stock_movements` + trigger: every change of `spare_parts_inventory.quantity_available` is logged automatically (reason `consumed` or `restock`). View `v_stock_ledger(movement_id, component_id, change_qty, qty_after, reason, moved_at, moved_by)`.
- View `v_cost_impact(schedule_id, alert_id, machine_id, machine_model, completed_at, outcome, cost_avoided, cost_wasted)`. Costs are SIMULATED values from `machines`; every page showing money must say "simulated cost values".
- View `v_alert_sla(alert_id, machine_id, status, risk_score, created_at, acknowledged_at, completed_at, sla_target_minutes, elapsed_minutes, sla_breached)`. Targets: 12 h for risk >= 0.80, else 48 h.
- Table `daily_kpi(kpi_date, alerts_raised, jobs_completed, faults_confirmed, false_alarms, cost_avoided, cost_wasted, refreshed_at)`, refreshed hourly by a MySQL EVENT; procedure `refresh_daily_kpi()` (a "Refresh now" button may call it).
- FULLTEXT index `ft_notes` on `maintenance_schedule.notes` (use `MATCH(notes) AGAINST (%s IN NATURAL LANGUAGE MODE)`).
- Procedures `set_technician_shift(user_id, shift)` and `set_technician_skill(user_id, component_id, enabled)`. The skill procedure refuses to remove the last certified technician of a component: show that database error message in the UI.
- The supervisor database login can read the new views/tables and execute the new procedures.

## 2. New and upgraded pages (supervisor unless stated)
**F1 `/cost` Cost impact**: KPI cards (total cost avoided, cost wasted, net saving, alerts that found a fault %), table by machine model, cumulative net saving over time (line chart; use SQL `SUM() OVER (ORDER BY day)`), and the `daily_kpi` table with "Refresh now". Label "simulated cost values".

**F2 `/sla` SLA tracking**: SLA compliance %, number of breached and at-risk alerts, table of breached alerts with elapsed vs target, average time to resolve by risk class. Add an "SLA breaches" KPI card on the Overview.

**F3 `/inventory/ledger` Stock ledger**: filterable table from `v_stock_ledger`, and a chart of stock consumed per component. Link it from `/inventory`.

**F4 Technician management**: on `/technicians`, an "Edit" action per technician: change shift (`set_technician_shift`) and toggle skills (`set_technician_skill`) with clear success/error toasts.

**F5 Global search** in the top bar: type a machine id/model, an alert id, or words from technician notes. Results grouped into Machines, Alerts, Job notes (full-text, show a highlighted snippet). Debounced HTMX search, keyboard shortcut `/` focuses it.

**F6 `/alerts/{id}/trace` Alert trace**: one vertical timeline for a single alert showing the data's whole journey, each step tagged with its store (colour chips "MongoDB: predictions", "MySQL: alerts", ...): prediction scored (time, model version, risk, threshold) -> alert created -> status changes (`alert_audit`) -> notifications created -> technician and part booked -> job started/completed with outcome and notes -> stock movement -> maintenance_log entry. Link from the alert page. This is the main demo of the two-database design.

**F7 `/lab` DB Lab** (read-only, predefined queries only, never free SQL):
- Index inspector: all MySQL tables with their indexes (`SHOW INDEX`) and all MongoDB collections with their indexes.
- Query plan viewer: a dropdown of 6 predefined queries (e.g. open alerts by status, a technician's jobs, telemetry for one machine for one month, latest prediction per machine, alerts search by text, stock ledger by part). Run the MySQL `EXPLAIN` or the MongoDB `explain("executionStats")` and show: index used, rows/documents examined, execution time.
- "Why two databases" table: data type, store, reason (MySQL: transactions, constraints, joins; MongoDB: huge append-only telemetry, flexible documents, aggregation).
- Measured benchmark (static, label "measured on the development laptop"): Q1 one machine one month: MySQL no index 1347 ms, MySQL with index 4.9 ms, MongoDB time-series 7.0 ms. Q2 all machines whole year: 1843 ms, 6062 ms (non-covering index made it slower), 140.5 ms.
- Last 10 booking results from the worker (in-memory) with refusal reasons.

**F8 Analytics upgrades**: add A7 rolling 7-day average of alerts per day (`AVG() OVER (ORDER BY day ROWS 6 PRECEDING)`), A8 technician ranking by completed jobs and fault-confirmation rate (`RANK() OVER`), A9 a query written with a CTE for monthly cost impact; add MongoDB B5 one-pass sensor summary using `$facet` (count, min, avg, max per sensor). Keep the source labels.

**F9 Reports and export**: "Export CSV" on alerts, schedule, stock ledger, cost impact and technicians tables (respecting current filters). Printable daily report `/reports/daily` (from `daily_kpi` plus top alerts) with a print stylesheet. Technician: printable work order `/tech/jobs/{id}/print` (machine, component, reasons, checklist boxes, notes lines). Only for jobs in their own `v_my_jobs`.

**F10 `/schedule` calendar**: a week grid, technicians as rows and days as columns, jobs as coloured blocks (status colours), click for details; previous/next week.

**F11 PWA**: `manifest.webmanifest`, app icons (generate simple SVG/PNG), theme colour, `display: standalone`, so technicians can "Add to Home screen". No offline mode required.

**F12 Theme and feedback**: light and dark theme toggle (remember in localStorage), toast messages for every action, confirmation dialog for risky actions.

## 3. UI redesign (applies to every page)
The first version looked empty and unfinished. Make it feel like a finished operations console.

**Layout (supervisor)**: dark slate left sidebar (240 px, collapses to icons, becomes a slide-over menu on mobile) with grouped sections and icons: Operations (Overview, Machines, Alerts, Allocation, Schedule), People and stock (Technicians, Inventory), Insight (Analytics, Cost impact, SLA, Models), System (Audit, DB Lab, System). Top bar: global search, "Data as of <date>" chip, notification bell, theme toggle, user menu. Each page has a header block: title, one-line subtitle, primary actions on the right.

**Visual system**: font Inter (numbers and ids in a monospace such as JetBrains Mono); icons Lucide (CDN); 4 px spacing scale; cards with 12 px radius, subtle border, soft shadow; teal accent (#0F766E); neutrals from slate; semantic colours for risk and status (red high, amber medium, green low/ok) always accompanied by a text label or icon. Define all colours and spacing as CSS variables for light and dark themes.

**Rich components, use them**:
- KPI cards with value, label, change indicator and a small SVG sparkline.
- **Fleet heat map** on the Overview: a 10 x 10 grid of tiles, one per machine, coloured by latest risk, tooltip with machine, risk and threshold, click opens the machine page.
- Status badges, risk bars with a threshold marker, progress bars for stock vs reorder level.
- Tables with sticky headers, row hover, sortable columns, pagination, and filter chips.
- Charts with a consistent palette, light gridlines, readable axes and tooltips (Chart.js).
- Skeleton loaders while HTMX content loads, helpful empty states (icon, sentence, next action), toasts, and a friendly error page.

**Technician UI (mobile-first)**: greeting with name, shift and a Free/Busy chip; a "Next job" hero card; job cards with component, machine, risk badge and planned time; large buttons (at least 48 px); bottom tab bar (Jobs, History, Alerts, Profile) with an unread badge.

Accessibility: visible focus outlines, labels on inputs, sufficient contrast in both themes, keyboard-usable menus, `aria-live` for toasts.

## 4. Phases (stop and report after each)
- **P1 finish and re-skin**: section 0 fixes, new layout and visual system, technician pages in the new design, PWA manifest.
- **P2 supervisor core**: Overview (with heat map, SLA card), alerts list and detail, allocation board, worker, technicians (with F4), inventory (with F3), notifications.
- **P3 depth**: F1 cost, F2 SLA, F6 trace, F8 analytics upgrades, Machines pages, Models, Audit.
- **P4 finish**: F5 search, F7 DB Lab, F9 export/print/daily report, F10 calendar, System page, dark mode polish, smoke tests, README "How to run".
- Still reserved for the owner's assistant: live telemetry intake and "score now". Leave a placeholder card on `/system`.

## 5. Extra acceptance checks
1. Bell count equals the number of unread rows on the Notifications page for both roles.
2. Restock a part from `/inventory`; a row appears in the stock ledger and a low-stock notification appears when stock drops to the reorder level.
3. Open an alert trace page; every step shows a store chip and real data from both databases.
4. In DB Lab, run each predefined query plan and confirm index usage is shown.
5. Edit a technician's skills; removing the last certified technician of a component shows the database's refusal message.
6. Search for a word from a job note and open the result.
7. Export a CSV from the alerts page and open it in a spreadsheet.
8. Every page works at 360 px width and in dark mode.
