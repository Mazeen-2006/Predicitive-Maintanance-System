USE pdm;

-- Audit table: history of every alert status change
CREATE TABLE IF NOT EXISTS alert_audit (
  audit_id INT AUTO_INCREMENT PRIMARY KEY,
  alert_id INT NOT NULL,
  old_status VARCHAR(20) NULL,
  new_status VARCHAR(20) NOT NULL,
  changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  changed_by VARCHAR(100) NOT NULL DEFAULT (CURRENT_USER()),
  FOREIGN KEY (alert_id) REFERENCES alerts(alert_id),
  INDEX idx_audit_alert (alert_id, changed_at)
) ENGINE=InnoDB;

-- Views
CREATE OR REPLACE VIEW v_open_alerts AS
SELECT a.alert_id, a.machine_id, m.model, a.risk_score, m.computed_threshold,
       a.likely_component_id, a.status, a.created_at
FROM alerts a JOIN machines m ON m.machine_id = a.machine_id
WHERE a.status <> 'resolved';

-- MySQL has no per-user row filter, so the app/login filters by technician_id
CREATE OR REPLACE VIEW v_technician_jobs AS
SELECT s.schedule_id, u.user_id AS technician_id, u.username AS technician,
       a.machine_id, a.likely_component_id AS component,
       s.scheduled_start, s.status
FROM maintenance_schedule s
JOIN users u ON u.user_id = s.technician_id
JOIN alerts a ON a.alert_id = s.alert_id;

CREATE OR REPLACE VIEW v_machine_overview AS
SELECT m.machine_id, m.model, m.age, m.computed_threshold,
       (SELECT COUNT(*) FROM alerts a
         WHERE a.machine_id = m.machine_id AND a.status <> 'resolved') AS open_alerts,
       (SELECT MAX(l.event_time) FROM maintenance_log l
         WHERE l.machine_id = m.machine_id) AS last_maintenance
FROM machines m;

-- Triggers
DROP TRIGGER IF EXISTS trg_alert_created;
DROP TRIGGER IF EXISTS trg_alert_status_change;
DROP TRIGGER IF EXISTS trg_schedule_completed;

DELIMITER $$

CREATE TRIGGER trg_alert_created AFTER INSERT ON alerts
FOR EACH ROW
BEGIN
  INSERT INTO alert_audit (alert_id, old_status, new_status)
  VALUES (NEW.alert_id, NULL, NEW.status);
END$$

CREATE TRIGGER trg_alert_status_change AFTER UPDATE ON alerts
FOR EACH ROW
BEGIN
  IF OLD.status <> NEW.status THEN
    INSERT INTO alert_audit (alert_id, old_status, new_status)
    VALUES (NEW.alert_id, OLD.status, NEW.status);
  END IF;
END$$

CREATE TRIGGER trg_schedule_completed AFTER UPDATE ON maintenance_schedule
FOR EACH ROW
BEGIN
  IF OLD.status <> 'completed' AND NEW.status = 'completed' THEN
    UPDATE alerts SET status = 'resolved' WHERE alert_id = NEW.alert_id;
    UPDATE users SET availability_status = 'free' WHERE user_id = NEW.technician_id;
    INSERT INTO maintenance_log (machine_id, component_id, event_time, maintenance_type, is_failure)
    SELECT a.machine_id, a.likely_component_id, NOW(), 'scheduled', 0
    FROM alerts a
    WHERE a.alert_id = NEW.alert_id AND a.likely_component_id IS NOT NULL;
  END IF;
END$$

DELIMITER ;