USE pdm;

-- ---------- extra columns (safe to re-run) ----------
SET @c = (SELECT COUNT(*) FROM information_schema.COLUMNS
          WHERE TABLE_SCHEMA = 'pdm' AND TABLE_NAME = 'users' AND COLUMN_NAME = 'telegram_chat_id');
SET @s = IF(@c = 0, 'ALTER TABLE users ADD COLUMN telegram_chat_id VARCHAR(30) NULL', 'SELECT 1');
PREPARE st FROM @s; EXECUTE st; DEALLOCATE PREPARE st;

SET @c = (SELECT COUNT(*) FROM information_schema.COLUMNS
          WHERE TABLE_SCHEMA = 'pdm' AND TABLE_NAME = 'alerts' AND COLUMN_NAME = 'escalated_at');
SET @s = IF(@c = 0, 'ALTER TABLE alerts ADD COLUMN escalated_at DATETIME NULL', 'SELECT 1');
PREPARE st FROM @s; EXECUTE st; DEALLOCATE PREPARE st;

-- ---------- notifications table ----------
CREATE TABLE IF NOT EXISTS notifications (
  notification_id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  alert_id INT NULL,
  kind ENUM('new_alert','job_assigned','job_completed','escalation','low_stock') NOT NULL,
  message VARCHAR(255) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  read_at DATETIME NULL,
  sent_external BOOLEAN NOT NULL DEFAULT FALSE,
  FOREIGN KEY (user_id) REFERENCES users(user_id),
  FOREIGN KEY (alert_id) REFERENCES alerts(alert_id),
  INDEX idx_notif_user_unread (user_id, read_at, created_at)
) ENGINE=InnoDB;

-- ---------- triggers that create notifications ----------
DROP TRIGGER IF EXISTS trg_notify_new_alert;
DROP TRIGGER IF EXISTS trg_notify_job_assigned;
DROP TRIGGER IF EXISTS trg_notify_job_done;
DROP TRIGGER IF EXISTS trg_notify_low_stock;

DELIMITER $$

CREATE TRIGGER trg_notify_new_alert AFTER INSERT ON alerts
FOR EACH ROW
BEGIN
  INSERT INTO notifications (user_id, alert_id, kind, message)
  SELECT user_id, NEW.alert_id, 'new_alert',
         CONCAT('New alert: machine ', NEW.machine_id, ', risk ', ROUND(NEW.risk_score * 100), '%')
  FROM users WHERE role = 'supervisor';
END$$

CREATE TRIGGER trg_notify_job_assigned AFTER INSERT ON maintenance_schedule
FOR EACH ROW
BEGIN
  INSERT INTO notifications (user_id, alert_id, kind, message)
  SELECT NEW.technician_id, NEW.alert_id, 'job_assigned',
         CONCAT('New job: machine ', a.machine_id, ', check ',
                COALESCE(a.likely_component_id, '?'), ', planned ',
                DATE_FORMAT(NEW.scheduled_start, '%d %b %H:%i'))
  FROM alerts a WHERE a.alert_id = NEW.alert_id;
END$$

CREATE TRIGGER trg_notify_job_done AFTER UPDATE ON maintenance_schedule
FOR EACH ROW
BEGIN
  IF OLD.status <> 'completed' AND NEW.status = 'completed' THEN
    INSERT INTO notifications (user_id, alert_id, kind, message)
    SELECT user_id, NEW.alert_id, 'job_completed',
           CONCAT('Job finished for alert ', NEW.alert_id, ': ', COALESCE(NEW.outcome, 'no outcome'))
    FROM users WHERE role = 'supervisor';
  END IF;
END$$

CREATE TRIGGER trg_notify_low_stock AFTER UPDATE ON spare_parts_inventory
FOR EACH ROW
BEGIN
  IF NEW.quantity_available <= NEW.reorder_level AND OLD.quantity_available > NEW.reorder_level THEN
    INSERT INTO notifications (user_id, alert_id, kind, message)
    SELECT user_id, NULL, 'low_stock',
           CONCAT('Low stock: ', NEW.component_id, ' (', NEW.quantity_available, ' left)')
    FROM users WHERE role = 'supervisor';
  END IF;
END$$

DELIMITER ;

-- ---------- views: each login sees only their own rows ----------
CREATE OR REPLACE SQL SECURITY DEFINER VIEW v_my_notifications AS
SELECT n.notification_id, n.alert_id, n.kind, n.message, n.created_at, n.read_at
FROM notifications n
JOIN users u ON u.user_id = n.user_id
WHERE u.username = SUBSTRING_INDEX(USER(), '@', 1);

-- richer version of v_my_jobs (adds machine model, prediction id, timings, outcome)
CREATE OR REPLACE SQL SECURITY DEFINER VIEW v_my_jobs AS
SELECT s.schedule_id, s.alert_id, a.machine_id, m.model AS machine_model,
       a.likely_component_id AS component, a.risk_score, a.mongo_prediction_id,
       s.scheduled_start, s.started_at, s.completed_at, s.status, s.outcome, s.notes
FROM maintenance_schedule s
JOIN users u ON u.user_id = s.technician_id
JOIN alerts a ON a.alert_id = s.alert_id
JOIN machines m ON m.machine_id = a.machine_id
WHERE u.username = SUBSTRING_INDEX(USER(), '@', 1);

-- ---------- procedures ----------
DROP PROCEDURE IF EXISTS mark_notification_read;
DROP PROCEDURE IF EXISTS mark_all_notifications_read;
DROP PROCEDURE IF EXISTS escalate_stale_alerts;

DELIMITER $$

CREATE PROCEDURE mark_notification_read(IN p_id INT)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_uid INT;
  SELECT user_id INTO v_uid FROM users WHERE username = SUBSTRING_INDEX(USER(), '@', 1);
  UPDATE notifications SET read_at = NOW()
   WHERE notification_id = p_id AND user_id = v_uid AND read_at IS NULL;
END$$

CREATE PROCEDURE mark_all_notifications_read()
SQL SECURITY DEFINER
BEGIN
  DECLARE v_uid INT;
  SELECT user_id INTO v_uid FROM users WHERE username = SUBSTRING_INDEX(USER(), '@', 1);
  UPDATE notifications SET read_at = NOW() WHERE user_id = v_uid AND read_at IS NULL;
END$$

-- called by the background worker: warn supervisors about alerts nobody has scheduled
CREATE PROCEDURE escalate_stale_alerts(IN p_hours INT)
BEGIN
  INSERT INTO notifications (user_id, alert_id, kind, message)
  SELECT u.user_id, a.alert_id, 'escalation',
         CONCAT('Alert ', a.alert_id, ' on machine ', a.machine_id, ' has had no technician for over ', p_hours, ' h')
  FROM alerts a JOIN users u ON u.role = 'supervisor'
  WHERE a.status IN ('open', 'acknowledged') AND a.escalated_at IS NULL
    AND a.created_at < NOW() - INTERVAL p_hours HOUR;

  UPDATE alerts SET escalated_at = NOW()
   WHERE status IN ('open', 'acknowledged') AND escalated_at IS NULL
     AND created_at < NOW() - INTERVAL p_hours HOUR;
END$$

DELIMITER ;

-- ---------- permissions ----------
GRANT SELECT ON pdm.v_my_notifications TO 'pdm_technician', 'pdm_supervisor';
GRANT EXECUTE ON PROCEDURE pdm.mark_notification_read TO 'pdm_technician', 'pdm_supervisor';
GRANT EXECUTE ON PROCEDURE pdm.mark_all_notifications_read TO 'pdm_technician', 'pdm_supervisor';