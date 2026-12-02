USE pdm;
DROP PROCEDURE IF EXISTS book_maintenance;
DELIMITER $$

CREATE PROCEDURE book_maintenance(IN p_alert_id INT, IN p_at DATETIME, OUT p_result VARCHAR(120))
proc: BEGIN
  DECLARE v_status VARCHAR(20);
  DECLARE v_comp VARCHAR(10);
  DECLARE v_part INT;
  DECLARE v_qty INT;
  DECLARE v_tech INT;
  DECLARE v_hour INT;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    SET p_result = 'ERROR: booking rolled back';
  END;

  SET v_hour = HOUR(p_at);
  START TRANSACTION;

  -- Lock order is always: alert, part, technician (avoids deadlocks)
  SELECT status, likely_component_id INTO v_status, v_comp
  FROM alerts WHERE alert_id = p_alert_id FOR UPDATE;

  IF v_status IS NULL THEN
    ROLLBACK; SET p_result = 'REFUSED: alert not found'; LEAVE proc;
  END IF;
  IF v_status NOT IN ('open', 'acknowledged') THEN
    ROLLBACK; SET p_result = CONCAT('REFUSED: alert already ', v_status); LEAVE proc;
  END IF;
  IF v_comp IS NULL THEN
    ROLLBACK; SET p_result = 'REFUSED: no component identified'; LEAVE proc;
  END IF;

  SELECT part_id, quantity_available INTO v_part, v_qty
  FROM spare_parts_inventory WHERE component_id = v_comp FOR UPDATE;

  IF v_part IS NULL OR v_qty < 1 THEN
    ROLLBACK; SET p_result = CONCAT('REFUSED: out of stock for ', v_comp); LEAVE proc;
  END IF;

  SELECT u.user_id INTO v_tech
  FROM users u
  JOIN technician_skills ts ON ts.technician_id = u.user_id AND ts.component_id = v_comp
  WHERE u.role = 'technician' AND u.availability_status = 'free'
    AND ( (u.shift_name = 'morning'   AND v_hour BETWEEN 6 AND 13)
       OR (u.shift_name = 'afternoon' AND v_hour BETWEEN 14 AND 21)
       OR (u.shift_name = 'night'     AND (v_hour >= 22 OR v_hour < 6)) )
  ORDER BY u.user_id LIMIT 1 FOR UPDATE;

  IF v_tech IS NULL THEN
    ROLLBACK; SET p_result = 'REFUSED: no certified technician free on shift'; LEAVE proc;
  END IF;

  UPDATE spare_parts_inventory SET quantity_available = quantity_available - 1 WHERE part_id = v_part;
  UPDATE users SET availability_status = 'busy' WHERE user_id = v_tech;
  INSERT INTO maintenance_schedule (alert_id, technician_id, part_id, scheduled_start, status)
  VALUES (p_alert_id, v_tech, v_part, p_at, 'scheduled');
  UPDATE alerts SET status = 'scheduled' WHERE alert_id = p_alert_id;

  COMMIT;
  SET p_result = CONCAT('BOOKED: technician ', v_tech, ', part ', v_part);
END$$

DELIMITER ;