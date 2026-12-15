-- ==============================================================================
-- AI-Based Smart Classroom Comfort & Energy Optimization System
-- MySQL 8.0 Database Schema
-- ==============================================================================

CREATE DATABASE IF NOT EXISTS smart_classroom
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE smart_classroom;

-- 1. Classrooms & Threshold Configuration
CREATE TABLE IF NOT EXISTS classrooms (
    id INT AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(32) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    building VARCHAR(120) NOT NULL DEFAULT 'Main Academic Block',
    floor VARCHAR(32) NOT NULL DEFAULT '1st Floor',
    capacity INT NOT NULL DEFAULT 60,
    -- Electrical supply configuration (e.g., 12.0V DC bench test or 230.0V AC mains)
    nominal_voltage_v DECIMAL(8, 2) NOT NULL DEFAULT 12.00,
    supply_type ENUM('DC', 'AC') NOT NULL DEFAULT 'DC',
    power_factor DECIMAL(4, 2) NOT NULL DEFAULT 1.00,
    standby_power_threshold_w DECIMAL(8, 2) NOT NULL DEFAULT 2.00,
    -- Comfort & Environmental thresholds
    comfort_temp_min DECIMAL(5, 2) NOT NULL DEFAULT 20.00,
    comfort_temp_max DECIMAL(5, 2) NOT NULL DEFAULT 26.00,
    comfort_humidity_min DECIMAL(5, 2) NOT NULL DEFAULT 35.00,
    comfort_humidity_max DECIMAL(5, 2) NOT NULL DEFAULT 65.00,
    comfort_lux_min DECIMAL(8, 2) NOT NULL DEFAULT 300.00,
    ldr_raw_min INT NOT NULL DEFAULT 1200,
    noise_raw_threshold INT NOT NULL DEFAULT 2400,
    noise_db_threshold DECIMAL(6, 2) NOT NULL DEFAULT 70.00,
    -- Occupancy state machine timeout (default 300s = 5 minutes)
    occupancy_timeout_sec INT NOT NULL DEFAULT 300,
    current_occupancy_status ENUM('ACTIVE', 'INACTIVE', 'UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
    last_motion_at DATETIME NULL,
    is_monitored TINYINT(1) NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Hardware Devices (ESP32 Nodes & Sensor Diagnostics)
CREATE TABLE IF NOT EXISTS devices (
    id INT AUTO_INCREMENT PRIMARY KEY,
    device_id VARCHAR(64) NOT NULL UNIQUE,
    classroom_id INT NOT NULL,
    board_type VARCHAR(64) NOT NULL DEFAULT 'ESP32-DevKit-V1',
    firmware_version VARCHAR(32) NOT NULL DEFAULT '1.0.0',
    current_sensor_model ENUM('ACS712_5A', 'ACS712_20A', 'ACS712_30A', 'SCT013_30A', 'INA219_DC', 'UNCONFIGURED') NOT NULL DEFAULT 'ACS712_5A',
    current_zero_offset_mv DECIMAL(8, 2) NOT NULL DEFAULT 1650.00,
    ldr_mode ENUM('ANALOG', 'DIGITAL') NOT NULL DEFAULT 'ANALOG',
    sound_mode ENUM('ANALOG', 'DIGITAL') NOT NULL DEFAULT 'ANALOG',
    wifi_ssid VARCHAR(64) NULL,
    wifi_rssi INT NULL,
    ip_address VARCHAR(45) NULL,
    uptime_sec BIGINT NOT NULL DEFAULT 0,
    last_seen_at DATETIME NULL,
    last_telemetry_at DATETIME NULL,
    connection_status ENUM('ONLINE', 'OFFLINE', 'NEVER_CONNECTED') NOT NULL DEFAULT 'NEVER_CONNECTED',
    -- Explicit distinction: hardware-reported vs software-inferred status
    dht_status ENUM('OK', 'DISCONNECTED_OR_NAN', 'OUT_OF_RANGE', 'UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
    ldr_status ENUM('SIGNAL_ACTIVE', 'RAIL_LOW_OR_OPEN', 'RAIL_HIGH_SATURATED', 'DIGITAL_TRIGGER', 'UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
    pir_status ENUM('SIGNAL_ACTIVE', 'UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
    sound_status ENUM('SIGNAL_ACTIVE', 'RAIL_LOW_OR_OPEN', 'RAIL_HIGH_SATURATED', 'DIGITAL_TRIGGER', 'UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
    current_sensor_status ENUM('OK', 'CALIBRATION_NEEDED', 'OUT_OF_RANGE', 'NOT_CONNECTED', 'UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
    pin_config_json JSON NULL,
    diagnostics_json JSON NULL,
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_devices_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_devices_classroom (classroom_id),
    INDEX idx_devices_status (connection_status, mode)
) ENGINE=InnoDB;

-- 3. Sensor Readings (Time-series Telemetry)
CREATE TABLE IF NOT EXISTS sensor_readings (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    device_id VARCHAR(64) NOT NULL,
    recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    -- Environmental
    temperature_c DECIMAL(6, 2) NULL,
    humidity_pct DECIMAL(6, 2) NULL,
    ldr_raw INT NULL,
    ldr_mode ENUM('ANALOG', 'DIGITAL') NOT NULL DEFAULT 'ANALOG',
    ldr_digital_state TINYINT(1) NULL,
    estimated_lux DECIMAL(8, 2) NULL,
    sound_raw INT NULL,
    sound_mode ENUM('ANALOG', 'DIGITAL') NOT NULL DEFAULT 'ANALOG',
    sound_digital_state TINYINT(1) NULL,
    estimated_db DECIMAL(6, 2) NULL,
    -- Occupancy (PIR presence/movement only, never headcount)
    motion_detected TINYINT(1) NOT NULL DEFAULT 0,
    occupancy_status ENUM('ACTIVE', 'INACTIVE') NOT NULL DEFAULT 'INACTIVE',
    -- Electrical
    current_raw INT NULL,
    current_a DECIMAL(8, 4) NULL,
    voltage_v DECIMAL(8, 2) NULL,
    power_w DECIMAL(10, 3) NULL,
    energy_wh_delta DECIMAL(12, 6) NULL,
    -- Derived metrics
    comfort_score DECIMAL(5, 2) NULL,
    -- Data quality & validation flags
    dht_valid TINYINT(1) NOT NULL DEFAULT 1,
    ldr_valid TINYINT(1) NOT NULL DEFAULT 1,
    sound_valid TINYINT(1) NOT NULL DEFAULT 1,
    current_valid TINYINT(1) NOT NULL DEFAULT 1,
    data_quality_status ENUM('VALID', 'PARTIAL', 'INVALID') NOT NULL DEFAULT 'VALID',
    validation_notes VARCHAR(500) NULL,
    raw_payload_json JSON NULL,
    CONSTRAINT fk_readings_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_readings_lookup (classroom_id, mode, recorded_at),
    INDEX idx_readings_device (device_id, recorded_at)
) ENGINE=InnoDB;

-- 4. Occupancy Records (State Transitions & Sessions)
CREATE TABLE IF NOT EXISTS occupancy_records (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    status ENUM('ACTIVE', 'INACTIVE') NOT NULL,
    started_at DATETIME NOT NULL,
    ended_at DATETIME NULL,
    last_motion_at DATETIME NULL,
    duration_sec INT NULL,
    trigger_source VARCHAR(64) NOT NULL DEFAULT 'PIR_SENSOR',
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    CONSTRAINT fk_occ_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_occ_lookup (classroom_id, mode, started_at)
) ENGINE=InnoDB;

-- 5. Energy Consumption & AI Anomaly Log
CREATE TABLE IF NOT EXISTS energy_consumption (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    reading_id BIGINT NULL,
    recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    current_a DECIMAL(8, 4) NULL,
    voltage_v DECIMAL(8, 2) NULL,
    power_w DECIMAL(10, 3) NULL,
    energy_kwh_interval DECIMAL(12, 8) NOT NULL DEFAULT 0.00000000,
    cumulative_kwh DECIMAL(14, 6) NOT NULL DEFAULT 0.000000,
    is_occupied TINYINT(1) NOT NULL DEFAULT 0,
    anomaly_score DECIMAL(10, 6) NULL,
    is_anomaly TINYINT(1) NOT NULL DEFAULT 0,
    ai_status ENUM('NORMAL', 'ANOMALY', 'INSUFFICIENT_DATA', 'SKIPPED_INVALID') NOT NULL DEFAULT 'INSUFFICIENT_DATA',
    anomaly_reason VARCHAR(500) NULL,
    CONSTRAINT fk_energy_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    CONSTRAINT fk_energy_reading FOREIGN KEY (reading_id) REFERENCES sensor_readings(id) ON DELETE SET NULL,
    INDEX idx_energy_lookup (classroom_id, mode, recorded_at),
    INDEX idx_energy_anomaly (classroom_id, mode, is_anomaly, recorded_at)
) ENGINE=InnoDB;

-- 6. Real-Time Alerts & Notification Center
CREATE TABLE IF NOT EXISTS alerts (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    device_id VARCHAR(64) NULL,
    category ENUM('ENVIRONMENTAL', 'OCCUPANCY', 'ENERGY', 'HARDWARE', 'AI_ANOMALY') NOT NULL,
    severity ENUM('INFO', 'WARNING', 'CRITICAL') NOT NULL DEFAULT 'WARNING',
    rule_code VARCHAR(64) NOT NULL,
    title VARCHAR(200) NOT NULL,
    description TEXT NOT NULL,
    suggested_action TEXT NOT NULL,
    is_read TINYINT(1) NOT NULL DEFAULT 0,
    is_resolved TINYINT(1) NOT NULL DEFAULT 0,
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at DATETIME NULL,
    CONSTRAINT fk_alerts_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_alerts_lookup (mode, is_resolved, is_read, created_at),
    INDEX idx_alerts_dedup (classroom_id, rule_code, mode, is_resolved)
) ENGINE=InnoDB;

-- 7. Smart Recommendations
CREATE TABLE IF NOT EXISTS recommendations (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    rule_code VARCHAR(64) NOT NULL,
    category ENUM('ENERGY_SAVING', 'THERMAL_COMFORT', 'LIGHTING', 'ACOUSTIC', 'AI_INSIGHT') NOT NULL,
    priority ENUM('LOW', 'MEDIUM', 'HIGH') NOT NULL DEFAULT 'MEDIUM',
    title VARCHAR(200) NOT NULL,
    description TEXT NOT NULL,
    evidence_summary VARCHAR(500) NOT NULL,
    estimated_impact VARCHAR(200) NULL,
    is_dismissed TINYINT(1) NOT NULL DEFAULT 0,
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_rec_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_rec_lookup (classroom_id, mode, is_dismissed, created_at)
) ENGINE=InnoDB;

-- 8. AI Anomaly Records (Dedicated Isolation Forest Log)
CREATE TABLE IF NOT EXISTS anomaly_records (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    energy_id BIGINT NULL,
    detected_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    power_w DECIMAL(10, 3) NULL,
    current_a DECIMAL(8, 4) NULL,
    is_occupied TINYINT(1) NOT NULL DEFAULT 0,
    anomaly_score DECIMAL(10, 6) NULL,
    reason VARCHAR(500) NOT NULL,
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    CONSTRAINT fk_anom_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_anom_lookup (classroom_id, mode, detected_at)
) ENGINE=InnoDB;

-- 9. Teacher SMS / WhatsApp Notification Logs
CREATE TABLE IF NOT EXISTS notification_logs (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    event_type VARCHAR(48) NOT NULL,
    channel VARCHAR(32) NOT NULL,
    recipient_masked VARCHAR(64) NOT NULL,
    message_body TEXT NOT NULL,
    delivery_status VARCHAR(32) NOT NULL,
    provider_response VARCHAR(500) NULL,
    mode ENUM('LIVE', 'DEMO') NOT NULL DEFAULT 'LIVE',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_notif_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_notif_lookup (classroom_id, mode, created_at)
) ENGINE=InnoDB;

-- 10. Camera Training Samples
CREATE TABLE IF NOT EXISTS camera_samples (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    classroom_id INT NOT NULL,
    label ENUM('EMPTY', 'STUDENTS_PRESENT') NOT NULL,
    feature_vector_json JSON NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_cam_classroom FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
    INDEX idx_cam_lookup (classroom_id, label, created_at)
) ENGINE=InnoDB;

-- 11. System Settings (Key-Value Store)
CREATE TABLE IF NOT EXISTS system_settings (
    setting_key VARCHAR(64) PRIMARY KEY,
    setting_value VARCHAR(512) NOT NULL,
    description VARCHAR(255) NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;
