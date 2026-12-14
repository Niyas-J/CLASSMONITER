-- ==============================================================================
-- Seed Data for Initial Classroom, Hardware Node, and System Settings
-- ==============================================================================

USE smart_classroom;

INSERT INTO classrooms (
    code, name, building, floor, capacity,
    nominal_voltage_v, supply_type, power_factor, standby_power_threshold_w,
    comfort_temp_min, comfort_temp_max,
    comfort_humidity_min, comfort_humidity_max,
    comfort_lux_min, ldr_raw_min,
    noise_raw_threshold, noise_db_threshold,
    occupancy_timeout_sec, current_occupancy_status
) VALUES (
    'CR-101', 'Smart Classroom Lab 101', 'Engineering Block A', '1st Floor', 60,
    12.00, 'DC', 1.00, 1.50,
    20.00, 26.00,
    35.00, 65.00,
    300.00, 1400,
    2400, 70.00,
    300, 'UNKNOWN'
)
ON DUPLICATE KEY UPDATE name = VALUES(name);

INSERT INTO devices (
    device_id, classroom_id, board_type, firmware_version,
    current_sensor_model, current_zero_offset_mv,
    ldr_mode, sound_mode, connection_status, mode
)
SELECT
    'ESP32-CR101-01', id, 'ESP32-DevKit-V1', '1.0.0',
    'ACS712_5A', 1650.00,
    'ANALOG', 'ANALOG', 'NEVER_CONNECTED', 'LIVE'
FROM classrooms WHERE code = 'CR-101'
ON DUPLICATE KEY UPDATE board_type = VALUES(board_type);

INSERT INTO system_settings (setting_key, setting_value, description) VALUES
    ('app_mode', 'DEMO', 'Active dashboard mode: LIVE (real ESP32 only) or DEMO (simulated telemetry)'),
    ('device_offline_timeout_sec', '30', 'Seconds without ESP32 telemetry before marking node OFFLINE'),
    ('ai_min_samples', '30', 'Minimum valid energy samples before Isolation Forest activates'),
    ('ai_contamination', '0.05', 'Isolation Forest expected anomaly proportion')
ON DUPLICATE KEY UPDATE description = VALUES(description);
