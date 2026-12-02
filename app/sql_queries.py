"""Parameterised SQL queries and stored-procedure calls for Phase 1 (auth, notifications, technician)."""

# --- Authentication (service connection only) ---
GET_USER_FOR_LOGIN = """
    SELECT user_id, username, password_hash, role, availability_status, shift_name
    FROM users
    WHERE username = %s
    LIMIT 1
"""

# --- Notifications (uses restricted supervisor or technician DB connection -> row-level security) ---
GET_MY_NOTIFICATIONS = """
    SELECT notification_id, alert_id, kind, message, created_at, read_at
    FROM v_my_notifications
    ORDER BY (read_at IS NULL) DESC, created_at DESC
    LIMIT 100
"""

COUNT_MY_UNREAD_NOTIFICATIONS = """
    SELECT COUNT(*) AS unread_count
    FROM v_my_notifications
    WHERE read_at IS NULL
"""

CALL_MARK_NOTIFICATION_READ = "CALL mark_notification_read(%s)"
CALL_MARK_ALL_NOTIFICATIONS_READ = "CALL mark_all_notifications_read()"

# Used when a technician clicks a notification to find the matching job in their own v_my_jobs
GET_MY_JOB_BY_ALERT = """
    SELECT schedule_id
    FROM v_my_jobs
    WHERE alert_id = %s
    LIMIT 1
"""

# --- Technician pages (technician DB connection -> row-level security via v_my_jobs) ---
GET_TECH_ACTIVE_JOBS = """
    SELECT schedule_id, alert_id, machine_id, machine_model, component,
           risk_score, mongo_prediction_id, scheduled_start, started_at, status
    FROM v_my_jobs
    WHERE status IN ('scheduled', 'in_progress')
    ORDER BY scheduled_start ASC
"""

GET_TECH_JOB_DETAIL = """
    SELECT schedule_id, alert_id, machine_id, machine_model, component,
           risk_score, mongo_prediction_id, scheduled_start, started_at,
           completed_at, status, outcome, notes
    FROM v_my_jobs
    WHERE schedule_id = %s
    LIMIT 1
"""

GET_TECH_COMPLETED_JOBS = """
    SELECT schedule_id, alert_id, machine_id, machine_model, component,
           risk_score, scheduled_start, started_at, completed_at, outcome, notes
    FROM v_my_jobs
    WHERE status = 'completed'
    ORDER BY completed_at DESC
    LIMIT 100
"""

CALL_START_JOB = "CALL start_job(%s)"
CALL_COMPLETE_JOB = "CALL complete_job(%s, %s, %s)"

# --- Read-only context for a verified technician job (service connection, only after v_my_jobs check) ---
GET_MACHINE_MAINTENANCE_HISTORY = """
    SELECT l.maintenance_id, l.component_id, l.event_time, l.maintenance_type, l.is_failure
    FROM maintenance_log l
    WHERE l.machine_id = %s
    ORDER BY l.event_time DESC
    LIMIT 15
"""

# --- Technician profile (service connection, filtered strictly to logged-in username) ---
GET_TECH_PROFILE = """
    SELECT user_id, username, availability_status, shift_name
    FROM users
    WHERE username = %s AND role = 'technician'
    LIMIT 1
"""

GET_TECH_SKILLS = """
    SELECT c.component_id, c.component_name
    FROM technician_skills ts
    JOIN users u ON u.user_id = ts.technician_id
    JOIN components c ON c.component_id = ts.component_id
    WHERE u.username = %s
    ORDER BY c.component_id
"""


# ===========================================================================
# Supervisor Core (Phase 2 — uses supervisor_conn)
# ===========================================================================

GET_SUPERVISOR_KPIS = """
    SELECT
      (SELECT COUNT(*) FROM machines) AS total_machines,
      (SELECT COUNT(*) FROM alerts WHERE status <> 'resolved') AS open_alerts,
      (SELECT COUNT(*) FROM maintenance_schedule WHERE status IN ('scheduled', 'in_progress')) AS active_jobs,
      (SELECT COUNT(*) FROM users WHERE role = 'technician' AND availability_status = 'free') AS free_techs,
      (SELECT COUNT(*) FROM v_my_notifications WHERE read_at IS NULL) AS unread_notifs,
      (SELECT COUNT(*) FROM v_alert_sla WHERE sla_breached = 1 AND status <> 'resolved') AS sla_breaches
"""

GET_MACHINE_OVERVIEW_ALL = """
    SELECT machine_id, model, age, computed_threshold, open_alerts, last_maintenance
    FROM v_machine_overview
    ORDER BY machine_id
"""

GET_LIVE_OPEN_ALERTS = """
    SELECT alert_id, machine_id, model, risk_score, computed_threshold,
           likely_component_id, status, created_at
    FROM v_open_alerts
    ORDER BY created_at DESC, risk_score DESC
    LIMIT 15
"""

GET_ALERTS_FILTERED = """
    SELECT a.alert_id, a.machine_id, m.model, a.risk_score, m.computed_threshold,
           a.likely_component_id, a.status, a.created_at, a.acknowledged_at,
           u.username AS technician_name, ms.schedule_id
    FROM alerts a
    JOIN machines m ON m.machine_id = a.machine_id
    LEFT JOIN maintenance_schedule ms ON ms.alert_id = a.alert_id
    LEFT JOIN users u ON u.user_id = ms.technician_id
    WHERE (%s = '' OR a.status = %s)
      AND (%s IS NULL OR a.machine_id = %s)
      AND (%s IS NULL OR DATE(a.created_at) >= %s)
      AND (%s IS NULL OR DATE(a.created_at) <= %s)
    ORDER BY a.created_at DESC, a.alert_id DESC
    LIMIT 200
"""

GET_ALERT_DETAIL = """
    SELECT a.alert_id, a.machine_id, m.model, m.age, m.computed_threshold,
           a.mongo_prediction_id, a.risk_score, a.likely_component_id,
           a.status, a.acknowledged_by, ack_u.username AS acknowledged_by_name,
           a.created_at, a.acknowledged_at, a.escalated_at,
           ms.schedule_id, ms.status AS schedule_status, ms.scheduled_start,
           ms.part_id, tech_u.username AS technician_name
    FROM alerts a
    JOIN machines m ON m.machine_id = a.machine_id
    LEFT JOIN users ack_u ON ack_u.user_id = a.acknowledged_by
    LEFT JOIN maintenance_schedule ms ON ms.alert_id = a.alert_id
    LEFT JOIN users tech_u ON tech_u.user_id = ms.technician_id
    WHERE a.alert_id = %s
    LIMIT 1
"""

GET_ALERT_AUDIT_TIMELINE = """
    SELECT audit_id, alert_id, old_status, new_status, changed_at, changed_by
    FROM alert_audit
    WHERE alert_id = %s
    ORDER BY changed_at ASC, audit_id ASC
"""

ACKNOWLEDGE_ALERT = """
    UPDATE alerts
    SET status = 'acknowledged', acknowledged_by = %s, acknowledged_at = NOW()
    WHERE alert_id = %s AND status = 'open'
"""

CALL_BOOK_MAINTENANCE = "CALL book_maintenance(%s, NOW(), @r)"
SELECT_BOOK_RESULT = "SELECT @r AS res"

GET_ALLOCATION_WAITING = """
    SELECT a.alert_id, a.machine_id, m.model, a.risk_score, a.likely_component_id, a.status, a.created_at
    FROM alerts a
    JOIN machines m ON m.machine_id = a.machine_id
    LEFT JOIN maintenance_schedule ms ON ms.alert_id = a.alert_id
    WHERE a.status IN ('open', 'acknowledged') AND ms.schedule_id IS NULL
    ORDER BY a.risk_score DESC, a.created_at ASC
"""

GET_ALLOCATION_ACTIVE = """
    SELECT ms.schedule_id, ms.alert_id, a.machine_id, a.likely_component_id, a.risk_score,
           u.username AS technician, ms.part_id, ms.scheduled_start, ms.status
    FROM maintenance_schedule ms
    JOIN alerts a ON a.alert_id = ms.alert_id
    JOIN users u ON u.user_id = ms.technician_id
    WHERE ms.status IN ('scheduled', 'in_progress')
    ORDER BY ms.scheduled_start ASC
"""

GET_ALLOCATION_COMPLETED = """
    SELECT ms.schedule_id, ms.alert_id, a.machine_id, a.likely_component_id,
           u.username AS technician, ms.completed_at, ms.outcome
    FROM maintenance_schedule ms
    JOIN alerts a ON a.alert_id = ms.alert_id
    JOIN users u ON u.user_id = ms.technician_id
    WHERE ms.status = 'completed'
    ORDER BY ms.completed_at DESC
    LIMIT 15
"""

GET_SCHEDULE_FILTERED = """
    SELECT ms.schedule_id, ms.alert_id, u.username AS technician, u.shift_name,
           a.machine_id, a.likely_component_id AS component, ms.part_id,
           ms.scheduled_start, ms.started_at, ms.completed_at, ms.status, ms.outcome
    FROM maintenance_schedule ms
    JOIN users u ON u.user_id = ms.technician_id
    JOIN alerts a ON a.alert_id = ms.alert_id
    WHERE (%s = '' OR ms.status = %s)
    ORDER BY ms.scheduled_start DESC
    LIMIT 200
"""

GET_TECHNICIANS_SUMMARY = """
    SELECT u.user_id, u.username, u.shift_name, u.availability_status,
           GROUP_CONCAT(DISTINCT ts.component_id ORDER BY ts.component_id SEPARATOR ', ') AS skills,
           COUNT(DISTINCT CASE WHEN ms.status = 'completed' THEN ms.schedule_id END) AS jobs_completed,
           ROUND(
             100.0 * SUM(CASE WHEN ms.status = 'completed' AND ms.outcome = 'fault_confirmed' THEN 1 ELSE 0 END)
             / NULLIF(COUNT(DISTINCT CASE WHEN ms.status = 'completed' THEN ms.schedule_id END), 0),
             1
           ) AS pct_fault_confirmed,
           ROUND(
             AVG(CASE WHEN ms.status = 'completed' AND ms.started_at IS NOT NULL AND ms.completed_at IS NOT NULL
                      THEN TIMESTAMPDIFF(MINUTE, ms.started_at, ms.completed_at) / 60.0 END),
             2
           ) AS avg_duration_hours
    FROM users u
    LEFT JOIN technician_skills ts ON ts.technician_id = u.user_id
    LEFT JOIN maintenance_schedule ms ON ms.technician_id = u.user_id
    WHERE u.role = 'technician'
    GROUP BY u.user_id, u.username, u.shift_name, u.availability_status
    ORDER BY u.shift_name, u.username
"""

GET_INVENTORY = """
    SELECT s.part_id, s.component_id, c.component_name, s.quantity_available, s.reorder_level
    FROM spare_parts_inventory s
    JOIN components c ON c.component_id = s.component_id
    ORDER BY s.component_id
"""

UPDATE_INVENTORY_QTY = """
    UPDATE spare_parts_inventory
    SET quantity_available = %s
    WHERE part_id = %s
"""

# ===========================================================================
# Insight Pages (Phase 3)
# ===========================================================================

GET_MACHINE_DETAIL = """
    SELECT machine_id, model, age, false_alarm_cost, missed_failure_cost, computed_threshold
    FROM machines
    WHERE machine_id = %s
    LIMIT 1
"""

GET_MACHINE_OPEN_ALERTS = """
    SELECT alert_id, risk_score, likely_component_id, status, created_at
    FROM alerts
    WHERE machine_id = %s AND status <> 'resolved'
    ORDER BY created_at DESC
"""

GET_AUDIT_LOG_FILTERED = """
    SELECT aa.audit_id, aa.alert_id, a.machine_id, aa.old_status, aa.new_status, aa.changed_at, aa.changed_by
    FROM alert_audit aa
    JOIN alerts a ON a.alert_id = aa.alert_id
    WHERE (%s IS NULL OR aa.alert_id = %s)
      AND (%s = '' OR aa.new_status = %s)
    ORDER BY aa.changed_at DESC, aa.audit_id DESC
    LIMIT 200
"""

# --- Analytics (MySQL cards A1..A6) ---
ANALYTICS_A1_OUTCOMES = """
    SELECT outcome, COUNT(*) AS cnt
    FROM maintenance_schedule
    WHERE status = 'completed' AND outcome IS NOT NULL
    GROUP BY outcome
"""

ANALYTICS_A2_BY_MODEL = """
    SELECT m.model,
           COUNT(*) AS total_completed,
           SUM(CASE WHEN ms.outcome = 'fault_confirmed' THEN 1 ELSE 0 END) AS fault_confirmed,
           SUM(CASE WHEN ms.outcome = 'no_fault_found' THEN 1 ELSE 0 END) AS no_fault_found,
           SUM(CASE WHEN ms.outcome = 'failed_already' THEN 1 ELSE 0 END) AS failed_already
    FROM maintenance_schedule ms
    JOIN alerts a ON a.alert_id = ms.alert_id
    JOIN machines m ON m.machine_id = a.machine_id
    WHERE ms.status = 'completed'
    GROUP BY m.model
    ORDER BY m.model
"""

ANALYTICS_A3_RESOLUTION_HOURS = """
    SELECT COALESCE(a.likely_component_id, 'unknown') AS component_id,
           COUNT(*) AS cnt,
           ROUND(AVG(TIMESTAMPDIFF(MINUTE, a.created_at, ms.completed_at) / 60.0), 2) AS avg_hours
    FROM maintenance_schedule ms
    JOIN alerts a ON a.alert_id = ms.alert_id
    WHERE ms.status = 'completed' AND ms.completed_at IS NOT NULL
    GROUP BY COALESCE(a.likely_component_id, 'unknown')
    ORDER BY component_id
"""

ANALYTICS_A4_TECH_WORKLOAD = """
    SELECT u.username, COUNT(ms.schedule_id) AS completed_jobs
    FROM users u
    LEFT JOIN maintenance_schedule ms ON ms.technician_id = u.user_id AND ms.status = 'completed'
    WHERE u.role = 'technician'
    GROUP BY u.user_id, u.username
    ORDER BY completed_jobs DESC, u.username
"""

ANALYTICS_A5_ALERTS_PER_DAY = """
    SELECT DATE(created_at) AS day, COUNT(*) AS cnt
    FROM alerts
    GROUP BY DATE(created_at)
    ORDER BY day ASC
"""

ANALYTICS_A6_LOW_STOCK = """
    SELECT s.part_id, s.component_id, c.component_name, s.quantity_available, s.reorder_level
    FROM spare_parts_inventory s
    JOIN components c ON c.component_id = s.component_id
    WHERE s.quantity_available <= s.reorder_level
    ORDER BY s.quantity_available ASC, s.component_id
"""


# ===========================================================================
# V2 Phase 2 Additions (F3 Stock Ledger, F4 Technician Management)
# ===========================================================================

GET_ALL_COMPONENTS = """
    SELECT component_id, component_name
    FROM components
    ORDER BY component_id
"""

GET_TECH_SKILL_PAIRS = """
    SELECT technician_id, component_id
    FROM technician_skills
"""

CALL_SET_TECHNICIAN_SHIFT = "CALL set_technician_shift(%s, %s)"
CALL_SET_TECHNICIAN_SKILL = "CALL set_technician_skill(%s, %s, %s)"

GET_STOCK_LEDGER_FILTERED = """
    SELECT movement_id, component_id, change_qty, qty_after, reason, moved_at, moved_by
    FROM v_stock_ledger
    WHERE (%s = '' OR component_id = %s)
      AND (%s = '' OR reason = %s)
    ORDER BY moved_at DESC, movement_id DESC
    LIMIT 200
"""

GET_STOCK_CONSUMED_BY_COMP = """
    SELECT component_id, COALESCE(SUM(ABS(change_qty)), 0) AS consumed_qty
    FROM v_stock_ledger
    WHERE reason = 'consumed'
    GROUP BY component_id
    ORDER BY component_id
"""


# ===========================================================================
# V2 Phase 3 Additions (F1 Cost, F2 SLA, F6 Trace, F8 Analytics Upgrades)
# ===========================================================================

# --- F1: Cost Impact (/cost) ---
GET_COST_KPIS = """
    SELECT
      COALESCE(SUM(cost_avoided), 0) AS total_avoided,
      COALESCE(SUM(cost_wasted), 0) AS total_wasted,
      COALESCE(SUM(cost_avoided) - SUM(cost_wasted), 0) AS net_saving,
      COUNT(*) AS total_jobs,
      ROUND(100.0 * SUM(CASE WHEN outcome = 'fault_confirmed' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS fault_pct
    FROM v_cost_impact
"""

GET_COST_BY_MODEL = """
    SELECT machine_model,
           COUNT(*) AS jobs,
           SUM(CASE WHEN outcome = 'fault_confirmed' THEN 1 ELSE 0 END) AS faults_confirmed,
           COALESCE(SUM(cost_avoided), 0) AS cost_avoided,
           COALESCE(SUM(cost_wasted), 0) AS cost_wasted,
           COALESCE(SUM(cost_avoided) - SUM(cost_wasted), 0) AS net_saving
    FROM v_cost_impact
    GROUP BY machine_model
    ORDER BY machine_model
"""

GET_COST_CUMULATIVE_SERIES = """
    WITH daily AS (
      SELECT DATE(completed_at) AS day,
             SUM(cost_avoided) - SUM(cost_wasted) AS daily_net
      FROM v_cost_impact
      WHERE completed_at IS NOT NULL
      GROUP BY DATE(completed_at)
    )
    SELECT day,
           daily_net,
           SUM(daily_net) OVER (ORDER BY day) AS cumulative_net
    FROM daily
    ORDER BY day ASC
"""

GET_DAILY_KPI_ROWS = """
    SELECT kpi_date, alerts_raised, jobs_completed, faults_confirmed, false_alarms,
           cost_avoided, cost_wasted, refreshed_at
    FROM daily_kpi
    ORDER BY kpi_date DESC
    LIMIT 30
"""

CALL_REFRESH_DAILY_KPI = "CALL refresh_daily_kpi()"

# --- F2: SLA Tracking (/sla) ---
GET_SLA_SUMMARY = """
    SELECT
      COUNT(*) AS total_alerts,
      SUM(CASE WHEN sla_breached = 0 THEN 1 ELSE 0 END) AS compliant_alerts,
      ROUND(100.0 * SUM(CASE WHEN sla_breached = 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS compliance_pct,
      SUM(CASE WHEN sla_breached = 1 THEN 1 ELSE 0 END) AS breached_count,
      SUM(CASE WHEN status <> 'resolved' AND sla_breached = 0 AND elapsed_minutes >= 0.75 * sla_target_minutes THEN 1 ELSE 0 END) AS at_risk_count
    FROM v_alert_sla
"""

GET_SLA_BREACHED_ALERTS = """
    SELECT alert_id, machine_id, status, risk_score, created_at, completed_at,
           sla_target_minutes, elapsed_minutes
    FROM v_alert_sla
    WHERE sla_breached = 1
    ORDER BY elapsed_minutes DESC, alert_id DESC
    LIMIT 100
"""

GET_SLA_AVG_BY_RISK_CLASS = """
    SELECT
      CASE WHEN risk_score >= 0.80 THEN 'High risk (>= 80%)' ELSE 'Standard (< 80%)' END AS risk_class,
      COUNT(*) AS total_alerts,
      SUM(CASE WHEN completed_at IS NOT NULL THEN 1 ELSE 0 END) AS resolved_alerts,
      ROUND(AVG(CASE WHEN completed_at IS NOT NULL THEN elapsed_minutes / 60.0 END), 2) AS avg_resolve_hours,
      ROUND(MAX(sla_target_minutes) / 60.0, 0) AS target_hours
    FROM v_alert_sla
    GROUP BY CASE WHEN risk_score >= 0.80 THEN 'High risk (>= 80%)' ELSE 'Standard (< 80%)' END
    ORDER BY target_hours ASC
"""

# --- F6: Alert Trace (/alerts/{id}/trace) ---
GET_TRACE_SCHEDULE_BY_ALERT = """
    SELECT ms.schedule_id, ms.technician_id, u.username AS technician_name,
           ms.part_id, ms.scheduled_start, ms.status, ms.started_at,
           ms.completed_at, ms.outcome, ms.notes
    FROM maintenance_schedule ms
    JOIN users u ON u.user_id = ms.technician_id
    WHERE ms.alert_id = %s
    LIMIT 1
"""

GET_TRACE_NOTIFICATIONS = """
    SELECT n.notification_id, u.username AS recipient, n.kind, n.message, n.created_at, n.read_at
    FROM notifications n
    JOIN users u ON u.user_id = n.user_id
    WHERE n.alert_id = %s
    ORDER BY n.created_at ASC
"""

GET_TRACE_STOCK_MOVEMENTS = """
    SELECT movement_id, component_id, change_qty, qty_after, reason, moved_at, moved_by
    FROM v_stock_ledger
    WHERE component_id = %s
    ORDER BY moved_at DESC
    LIMIT 10
"""

GET_TRACE_MAINT_LOG = """
    SELECT maintenance_id, machine_id, component_id, event_time, maintenance_type, is_failure
    FROM maintenance_log
    WHERE machine_id = %s AND (%s IS NULL OR component_id = %s)
    ORDER BY event_time DESC
    LIMIT 5
"""

# --- F8: Analytics Upgrades (A7, A8, A9) ---
ANALYTICS_A7_ROLLING_ALERTS = """
    WITH daily_alerts AS (
      SELECT DATE(created_at) AS day, COUNT(*) AS cnt
      FROM alerts
      GROUP BY DATE(created_at)
    )
    SELECT day,
           cnt,
           ROUND(AVG(cnt) OVER (ORDER BY day ROWS 6 PRECEDING), 2) AS rolling_7d_avg
    FROM daily_alerts
    ORDER BY day ASC
"""

ANALYTICS_A8_TECH_RANKING = """
    WITH tech_stats AS (
      SELECT u.username,
             COUNT(CASE WHEN ms.status = 'completed' THEN 1 END) AS completed_jobs,
             ROUND(
               100.0 * SUM(CASE WHEN ms.status = 'completed' AND ms.outcome = 'fault_confirmed' THEN 1 ELSE 0 END)
               / NULLIF(COUNT(CASE WHEN ms.status = 'completed' THEN 1 END), 0),
               1
             ) AS fault_rate
      FROM users u
      LEFT JOIN maintenance_schedule ms ON ms.technician_id = u.user_id
      WHERE u.role = 'technician'
      GROUP BY u.user_id, u.username
    )
    SELECT username,
           completed_jobs,
           COALESCE(fault_rate, 0) AS fault_rate,
           RANK() OVER (ORDER BY completed_jobs DESC, COALESCE(fault_rate, 0) DESC) AS tech_rank
    FROM tech_stats
    ORDER BY tech_rank ASC, username ASC
"""

ANALYTICS_A9_MONTHLY_COST_CTE = """
    WITH monthly AS (
      SELECT DATE_FORMAT(completed_at, '%%Y-%%m') AS month_key,
             COUNT(*) AS jobs,
             SUM(cost_avoided) AS cost_avoided,
             SUM(cost_wasted) AS cost_wasted
      FROM v_cost_impact
      WHERE completed_at IS NOT NULL
      GROUP BY DATE_FORMAT(completed_at, '%%Y-%%m')
    )
    SELECT month_key,
           jobs,
           cost_avoided,
           cost_wasted,
           (cost_avoided - cost_wasted) AS net_saving
    FROM monthly
    ORDER BY month_key ASC
"""


# ===========================================================================
# V2 Phase 4 Additions (F5 Search, F9 Reports/Export, F10 Calendar)
# ===========================================================================

SEARCH_MACHINES = """
    SELECT machine_id, model, age
    FROM machines
    WHERE CAST(machine_id AS CHAR) LIKE %s OR model LIKE %s
    ORDER BY machine_id
    LIMIT 6
"""

SEARCH_ALERTS = """
    SELECT a.alert_id, a.machine_id, a.likely_component_id, a.status, a.risk_score
    FROM alerts a
    WHERE CAST(a.alert_id AS CHAR) LIKE %s
       OR CAST(a.machine_id AS CHAR) LIKE %s
       OR COALESCE(a.likely_component_id, '') LIKE %s
    ORDER BY a.created_at DESC
    LIMIT 6
"""

SEARCH_JOB_NOTES_FT = """
    SELECT ms.schedule_id, ms.alert_id, a.machine_id, u.username AS technician, ms.notes
    FROM maintenance_schedule ms
    JOIN alerts a ON a.alert_id = ms.alert_id
    JOIN users u ON u.user_id = ms.technician_id
    WHERE ms.notes IS NOT NULL
      AND MATCH(ms.notes) AGAINST (%s IN NATURAL LANGUAGE MODE)
    LIMIT 6
"""

GET_COST_EXPORT_ROWS = """
    SELECT schedule_id, alert_id, machine_id, machine_model, completed_at, outcome, cost_avoided, cost_wasted
    FROM v_cost_impact
    ORDER BY completed_at DESC
"""

GET_LATEST_SCHEDULE_DATE = """
    SELECT DATE(MAX(scheduled_start)) AS latest_day
    FROM maintenance_schedule
"""

GET_SCHEDULE_WEEK = """
    SELECT ms.schedule_id, ms.alert_id, ms.technician_id, u.username AS technician,
           a.machine_id, a.likely_component_id AS component,
           ms.scheduled_start, ms.status
    FROM maintenance_schedule ms
    JOIN users u ON u.user_id = ms.technician_id
    JOIN alerts a ON a.alert_id = ms.alert_id
    WHERE ms.scheduled_start >= %s AND ms.scheduled_start < %s
    ORDER BY ms.scheduled_start ASC
"""

GET_DAILY_REPORT_KPI = """
    SELECT kpi_date, alerts_raised, jobs_completed, faults_confirmed, false_alarms,
           cost_avoided, cost_wasted, refreshed_at
    FROM daily_kpi
    ORDER BY kpi_date DESC
    LIMIT 1
"""

GET_DAILY_REPORT_TOP_ALERTS = """
    SELECT a.alert_id, a.machine_id, m.model, a.risk_score, a.likely_component_id, a.status, a.created_at
    FROM alerts a
    JOIN machines m ON m.machine_id = a.machine_id
    ORDER BY a.risk_score DESC, a.created_at DESC
    LIMIT 15
"""
