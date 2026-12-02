USE pdm;

-- =====================================================================
-- A) STOCK LEDGER: every change to part stock is recorded automatically
-- =====================================================================
CREATE TABLE IF NOT EXISTS stock_movements (
  movement_id INT AUTO_INCREMENT PRIMARY KEY,
  part_id INT NOT NULL,
  change_qty INT NOT NULL,
  qty_after INT NOT NULL,
  reason ENUM('consumed','restock') NOT NULL,
  moved_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  moved_by VARCHAR(100) NOT NULL,
  FOREIGN KEY (part_id) REFERENCES spare_parts_inventory(part_id),
  INDEX idx_move_part_time (part_id, moved_at)
) ENGINE=InnoDB;

DROP TRIGGER IF EXISTS trg_stock_ledger;
DELIMITER $$
CREATE TRIGGER trg_stock_ledger AFTER UPDATE ON spare_parts_inventory
FOR EACH ROW
BEGIN
  IF NEW.quantity_available <> OLD.quantity_available THEN
    INSERT INTO stock_movements (part_id, change_qty, qty_after, reason, moved_by)
    VALUES (NEW.part_id, NEW.quantity_available - OLD.quantity_available, NEW.quantity_available,
            IF(NEW.quantity_available < OLD.quantity_available, 'consumed', 'restock'), USER());
  END IF;
END$$
DELIMITER ;

CREATE OR REPLACE VIEW v_stock_ledger AS
SELECT m.movement_id, p.component_id, m.change_qty, m.qty_after, m.reason, m.moved_at, m.moved_by
FROM stock_movements m JOIN spare_parts_inventory p ON p.part_id = m.part_id;

-- =====================================================================
-- B) COST IMPACT (costs are SIMULATED values stored on machines)
--    cost_avoided = missed_failure_cost when a fault was confirmed
--    cost_wasted  = false_alarm_cost when no fault was found
-- =====================================================================
CREATE OR REPLACE VIEW v_cost_impact AS
SELECT s.schedule_id, a.alert_id, a.machine_id, m.model AS machine_model, s.completed_at, s.outcome,
       CASE WHEN s.outcome = 'fault_confirmed' THEN m.missed_failure_cost ELSE 0 END AS cost_avoided,
       CASE WHEN s.outcome = 'no_fault_found'  THEN m.false_alarm_cost   ELSE 0 END AS cost_wasted
FROM maintenance_schedule s
JOIN alerts a ON a.alert_id = s.alert_id
JOIN machines m ON m.machine_id = a.machine_id
WHERE s.status = 'completed' AND s.outcome IS NOT NULL;

-- =====================================================================
-- C) ALERT SLA: targets are 12 h for risk >= 0.80, otherwise 48 h
-- =====================================================================
CREATE OR REPLACE VIEW v_alert_sla AS
SELECT a.alert_id, a.machine_id, a.status, a.risk_score, a.created_at, a.acknowledged_at, s.completed_at,
       CASE WHEN a.risk_score >= 0.80 THEN 720 ELSE 2880 END AS sla_target_minutes,
       TIMESTAMPDIFF(MINUTE, a.created_at, COALESCE(s.completed_at, NOW())) AS elapsed_minutes,
       CASE WHEN TIMESTAMPDIFF(MINUTE, a.created_at, COALESCE(s.completed_at, NOW()))
                 > CASE WHEN a.risk_score >= 0.80 THEN 720 ELSE 2880 END
            THEN 1 ELSE 0 END AS sla_breached
FROM alerts a
LEFT JOIN maintenance_schedule s ON s.alert_id = a.alert_id;

-- =====================================================================
-- D) DAILY KPI SUMMARY TABLE, refreshed by a scheduled MySQL EVENT
-- =====================================================================
CREATE TABLE IF NOT EXISTS daily_kpi (
  kpi_date DATE PRIMARY KEY,
  alerts_raised INT NOT NULL,
  jobs_completed INT NOT NULL,
  faults_confirmed INT NOT NULL,
  false_alarms INT NOT NULL,
  cost_avoided DECIMAL(12,2) NOT NULL,
  cost_wasted DECIMAL(12,2) NOT NULL,
  refreshed_at DATETIME NOT NULL
) ENGINE=InnoDB;

DROP PROCEDURE IF EXISTS refresh_daily_kpi;
DELIMITER $$
CREATE PROCEDURE refresh_daily_kpi()
BEGIN
  REPLACE INTO daily_kpi (kpi_date, alerts_raised, jobs_completed, faults_confirmed,
                          false_alarms, cost_avoided, cost_wasted, refreshed_at)
  SELECT DATE(a.created_at), COUNT(*),
         COALESCE(SUM(s.status = 'completed'), 0),
         COALESCE(SUM(s.outcome = 'fault_confirmed'), 0),
         COALESCE(SUM(s.outcome = 'no_fault_found'), 0),
         COALESCE(SUM(CASE WHEN s.outcome = 'fault_confirmed' THEN m.missed_failure_cost END), 0),
         COALESCE(SUM(CASE WHEN s.outcome = 'no_fault_found' THEN m.false_alarm_cost END), 0),
         NOW()
  FROM alerts a
  JOIN machines m ON m.machine_id = a.machine_id
  LEFT JOIN maintenance_schedule s ON s.alert_id = a.alert_id
  GROUP BY DATE(a.created_at);
END$$
DELIMITER ;

DROP EVENT IF EXISTS ev_refresh_daily_kpi;
CREATE EVENT ev_refresh_daily_kpi ON SCHEDULE EVERY 1 HOUR DO CALL refresh_daily_kpi();
SET PERSIST event_scheduler = ON;
CALL refresh_daily_kpi();

-- =====================================================================
-- E) FULL-TEXT SEARCH on technician notes (safe to re-run)
-- =====================================================================
SET @c = (SELECT COUNT(*) FROM information_schema.STATISTICS
          WHERE TABLE_SCHEMA = 'pdm' AND TABLE_NAME = 'maintenance_schedule' AND INDEX_NAME = 'ft_notes');
SET @s = IF(@c = 0, 'ALTER TABLE maintenance_schedule ADD FULLTEXT INDEX ft_notes (notes)', 'SELECT 1');
PREPARE st FROM @s; EXECUTE st; DEALLOCATE PREPARE st;

-- =====================================================================
-- F) TECHNICIAN MANAGEMENT with integrity rules
-- =====================================================================
DROP PROCEDURE IF EXISTS set_technician_shift;
DROP PROCEDURE IF EXISTS set_technician_skill;
DELIMITER $$

CREATE PROCEDURE set_technician_shift(IN p_user_id INT, IN p_shift VARCHAR(10))
BEGIN
  UPDATE users SET shift_name = p_shift WHERE user_id = p_user_id AND role = 'technician';
  IF ROW_COUNT() = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Technician not found or shift unchanged';
  END IF;
END$$

CREATE PROCEDURE set_technician_skill(IN p_user_id INT, IN p_component VARCHAR(10), IN p_enabled BOOLEAN)
BEGIN
  DECLARE v_is_tech INT;
  DECLARE v_certified INT;
  SELECT COUNT(*) INTO v_is_tech FROM users WHERE user_id = p_user_id AND role = 'technician';
  IF v_is_tech = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Not a technician';
  END IF;
  IF p_enabled THEN
    INSERT IGNORE INTO technician_skills (technician_id, component_id) VALUES (p_user_id, p_component);
  ELSE
    SELECT COUNT(*) INTO v_certified FROM technician_skills WHERE component_id = p_component;
    IF v_certified <= 1 THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Every component must keep at least one certified technician';
    END IF;
    DELETE FROM technician_skills WHERE technician_id = p_user_id AND component_id = p_component;
  END IF;
END$$

DELIMITER ;

-- =====================================================================
-- G) PERMISSIONS
-- =====================================================================
GRANT SELECT ON pdm.v_stock_ledger TO 'pdm_supervisor';
GRANT SELECT ON pdm.v_cost_impact TO 'pdm_supervisor';
GRANT SELECT ON pdm.v_alert_sla TO 'pdm_supervisor';
GRANT SELECT ON pdm.daily_kpi TO 'pdm_supervisor';
GRANT EXECUTE ON PROCEDURE pdm.set_technician_shift TO 'pdm_supervisor';
GRANT EXECUTE ON PROCEDURE pdm.set_technician_skill TO 'pdm_supervisor';
GRANT EXECUTE ON PROCEDURE pdm.refresh_daily_kpi TO 'pdm_supervisor';