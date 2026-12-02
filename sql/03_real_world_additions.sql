USE pdm;

-- Shifts: fixed hours (morning 06-14, afternoon 14-22, night 22-06)
ALTER TABLE users ADD COLUMN shift_name ENUM('morning','afternoon','night') NULL;

UPDATE users SET shift_name = 'morning'   WHERE username IN ('t.rao', 'a.nair');
UPDATE users SET shift_name = 'afternoon' WHERE username IN ('s.iyer', 'm.khan');
UPDATE users SET shift_name = 'night'     WHERE username = 'p.das';

-- Skills: which components each technician is certified to repair
CREATE TABLE technician_skills (
  technician_id INT NOT NULL,
  component_id VARCHAR(10) NOT NULL,
  PRIMARY KEY (technician_id, component_id),
  FOREIGN KEY (technician_id) REFERENCES users(user_id),
  FOREIGN KEY (component_id) REFERENCES components(component_id)
) ENGINE=InnoDB;

-- SIMULATED certifications (a real plant would enter its own)
INSERT INTO technician_skills (technician_id, component_id)
SELECT u.user_id, s.comp FROM users u JOIN (
  SELECT 't.rao' AS name, 'comp1' AS comp UNION ALL SELECT 't.rao', 'comp2'
  UNION ALL SELECT 'a.nair', 'comp2' UNION ALL SELECT 'a.nair', 'comp3'
  UNION ALL SELECT 's.iyer', 'comp3' UNION ALL SELECT 's.iyer', 'comp4'
  UNION ALL SELECT 'm.khan', 'comp1' UNION ALL SELECT 'm.khan', 'comp4'
  UNION ALL SELECT 'p.das', 'comp1' UNION ALL SELECT 'p.das', 'comp2'
  UNION ALL SELECT 'p.das', 'comp3' UNION ALL SELECT 'p.das', 'comp4'
) s ON s.name = u.username;

-- Work order completion details
ALTER TABLE maintenance_schedule
  ADD COLUMN started_at DATETIME NULL,
  ADD COLUMN completed_at DATETIME NULL,
  ADD COLUMN outcome ENUM('fault_confirmed','no_fault_found','failed_already') NULL,
  ADD COLUMN notes TEXT NULL,
  ADD CONSTRAINT chk_outcome_required
      CHECK (status <> 'completed' OR outcome IS NOT NULL);

-- Low-stock warning level
ALTER TABLE spare_parts_inventory ADD COLUMN reorder_level INT NOT NULL DEFAULT 1;