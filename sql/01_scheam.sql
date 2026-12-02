USE pdm;

CREATE TABLE machines (
  machine_id INT PRIMARY KEY,
  model VARCHAR(20) NOT NULL,
  age INT NOT NULL CHECK (age >= 0),
  false_alarm_cost DECIMAL(10,2) NOT NULL CHECK (false_alarm_cost > 0),
  missed_failure_cost DECIMAL(10,2) NOT NULL CHECK (missed_failure_cost > 0),
  computed_threshold DECIMAL(5,4) GENERATED ALWAYS AS
    (false_alarm_cost / (false_alarm_cost + missed_failure_cost)) STORED
) ENGINE=InnoDB;

CREATE TABLE components (
  component_id VARCHAR(10) PRIMARY KEY,
  component_name VARCHAR(50) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE maintenance_log (
  maintenance_id INT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  component_id VARCHAR(10) NOT NULL,
  event_time DATETIME NOT NULL,
  maintenance_type ENUM('scheduled','reactive') NOT NULL,
  is_failure BOOLEAN NOT NULL,
  FOREIGN KEY (machine_id) REFERENCES machines(machine_id),
  FOREIGN KEY (component_id) REFERENCES components(component_id),
  INDEX idx_maint_machine_time (machine_id, event_time)
) ENGINE=InnoDB;

CREATE TABLE users (
  user_id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('supervisor','technician') NOT NULL,
  availability_status ENUM('free','busy') NULL,
  CHECK (role = 'supervisor' OR availability_status IS NOT NULL)
) ENGINE=InnoDB;

CREATE TABLE spare_parts_inventory (
  part_id INT AUTO_INCREMENT PRIMARY KEY,
  component_id VARCHAR(10) NOT NULL UNIQUE,
  quantity_available INT NOT NULL CHECK (quantity_available >= 0),
  FOREIGN KEY (component_id) REFERENCES components(component_id)
) ENGINE=InnoDB;

CREATE TABLE alerts (
  alert_id INT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  mongo_prediction_id CHAR(24) NULL,
  risk_score DECIMAL(5,4) NOT NULL,
  likely_component_id VARCHAR(10) NULL,
  status ENUM('open','acknowledged','scheduled','in_progress','resolved')
    NOT NULL DEFAULT 'open',
  acknowledged_by INT NULL,
  created_at DATETIME NOT NULL,
  acknowledged_at DATETIME NULL,
  FOREIGN KEY (machine_id) REFERENCES machines(machine_id),
  FOREIGN KEY (likely_component_id) REFERENCES components(component_id),
  FOREIGN KEY (acknowledged_by) REFERENCES users(user_id),
  INDEX idx_alerts_status_time (status, created_at),
  INDEX idx_alerts_machine_status (machine_id, status)
) ENGINE=InnoDB;

CREATE TABLE maintenance_schedule (
  schedule_id INT AUTO_INCREMENT PRIMARY KEY,
  alert_id INT NOT NULL UNIQUE,
  technician_id INT NOT NULL,
  part_id INT NOT NULL,
  scheduled_start DATETIME NOT NULL,
  status ENUM('scheduled','in_progress','completed','cancelled')
    NOT NULL DEFAULT 'scheduled',
  FOREIGN KEY (alert_id) REFERENCES alerts(alert_id),
  FOREIGN KEY (technician_id) REFERENCES users(user_id),
  FOREIGN KEY (part_id) REFERENCES spare_parts_inventory(part_id),
  INDEX idx_sched_tech_status (technician_id, status)
) ENGINE=InnoDB;