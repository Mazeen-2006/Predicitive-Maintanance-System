USE pdm;
DROP PROCEDURE IF EXISTS start_job;
DROP PROCEDURE IF EXISTS complete_job;
DELIMITER $$

CREATE PROCEDURE start_job(IN p_schedule_id INT)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_uid INT;
  SELECT user_id INTO v_uid FROM users WHERE username = SUBSTRING_INDEX(USER(), '@', 1);
  UPDATE maintenance_schedule SET status = 'in_progress', started_at = NOW()
   WHERE schedule_id = p_schedule_id AND technician_id = v_uid AND status = 'scheduled';
  IF ROW_COUNT() = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Not your job, or job is not in scheduled state';
  END IF;
  UPDATE alerts SET status = 'in_progress'
   WHERE alert_id = (SELECT alert_id FROM maintenance_schedule WHERE schedule_id = p_schedule_id);
END$$

CREATE PROCEDURE complete_job(IN p_schedule_id INT, IN p_outcome VARCHAR(20), IN p_notes TEXT)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_uid INT;
  SELECT user_id INTO v_uid FROM users WHERE username = SUBSTRING_INDEX(USER(), '@', 1);
  UPDATE maintenance_schedule
     SET status = 'completed', completed_at = NOW(), outcome = p_outcome, notes = p_notes
   WHERE schedule_id = p_schedule_id AND technician_id = v_uid AND status = 'in_progress';
  IF ROW_COUNT() = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Not your job, or job has not been started';
  END IF;
END$$

DELIMITER ;

GRANT EXECUTE ON PROCEDURE pdm.start_job TO 'pdm_technician';
GRANT EXECUTE ON PROCEDURE pdm.complete_job TO 'pdm_technician';