#pragma once

// ============================================================================
// ESP32 Smart Classroom Hardware & Network Configuration
// Edit these values to match your Wi-Fi, Backend IP, and actual wiring.
// ============================================================================

// --- 1. Wi-Fi & Backend REST API ---
#define WIFI_SSID         "YOUR_WIFI_SSID"
#define WIFI_PASSWORD     "YOUR_WIFI_PASSWORD"

// Use your computer's local LAN IPv4 address (find via `ipconfig` on Windows)
#define API_TELEMETRY_URL "http://192.168.1.100:8000/api/v1/telemetry"
#define API_HEARTBEAT_URL "http://192.168.1.100:8000/api/v1/heartbeat"
#define DEVICE_API_KEY    "change-this-to-a-strong-device-key"

// --- 2. Device Identity ---
#define DEVICE_ID         "ESP32-CR101-01"
#define CLASSROOM_CODE    "CR-101"
#define BOARD_TYPE        "ESP32-DevKit-V1"
#define FIRMWARE_VERSION  "1.0.0"

// --- 3. Sampling & Transmission Timing ---
#define TELEMETRY_INTERVAL_MS 5000   // Send telemetry every 5 seconds
#define HTTP_TIMEOUT_MS       4000

// --- 4. GPIO Pin Configuration ---
// IMPORTANT: ESP32 ADC2 pins (GPIO 0, 2, 4, 12-15, 25-27) CANNOT be used for
// analogRead() while Wi-Fi is active! All analog sensors below use ADC1 pins
// (GPIO 32, 33, 34, 35, 36, 39).

#define PIN_DHT22           4        // Digital I/O (add 4.7k-10k pull-up to 3.3V if bare sensor)
#define DHT_TYPE            DHT22

#define PIN_PIR_MOTION      27       // Digital INPUT (HC-SR501 OUT -> 3.3V logic)

// LDR Sensor Mode: "ANALOG" or "DIGITAL"
#define LDR_MODE_IS_ANALOG  true
#define PIN_LDR_ANALOG      34       // ADC1_CH6 (input-only pin)
#define PIN_LDR_DIGITAL     25       // Used only if LDR_MODE_IS_ANALOG == false

// Sound Sensor Mode: "ANALOG" or "DIGITAL"
#define SOUND_MODE_IS_ANALOG true
#define PIN_SOUND_ANALOG    35       // ADC1_CH7 (input-only pin)
#define PIN_SOUND_DIGITAL   26       // Used only if SOUND_MODE_IS_ANALOG == false

// --- 5. Current Sensor Configuration & Calibration ---
// Supported models: "ACS712_5A", "ACS712_20A", "ACS712_30A", "SCT013_30A", "INA219_DC", "UNCONFIGURED"
#define CURRENT_SENSOR_MODEL "ACS712_5A"
#define PIN_CURRENT_ANALOG   32      // ADC1_CH4 (used for ACS712 / SCT013)

// Supply mode for current calculation: true for 5V/12V DC bench test, false for AC RMS
#define CURRENT_IS_DC_CIRCUIT true

// If using a 5V->3.3V voltage divider (e.g. R1=10k, R2=20k) on ACS712 VOUT,
// the divider scales sensor voltage by 20/(10+20) = 0.6667.
// Set ADC_DIVIDER_GAIN = 1.50 to recover the original sensor mV before sensitivity math.
// If connected directly at 3.3V without divider, set ADC_DIVIDER_GAIN = 1.00.
#define CURRENT_ADC_DIVIDER_GAIN 1.50f

// Auto-calibrate zero-current baseline during boot (ensure load is OFF at boot!)
#define AUTO_CALIBRATE_ZERO_ON_BOOT true
#define DEFAULT_ZERO_OFFSET_MV      1650.0f  // Fallback if auto-calibrate is false
#define CURRENT_NOISE_FLOOR_A       0.04f    // Deadband below 40 mA to suppress ADC noise

// Sensitivity in mV per Ampere (per manufacturer datasheet)
// ACS712-05B: 185.0 | ACS712-20A: 100.0 | ACS712-30A: 66.0 | SCT-013-030: 33.33
#define ACS712_5A_SENS_MV_A   185.0f
#define ACS712_20A_SENS_MV_A  100.0f
#define ACS712_30A_SENS_MV_A   66.0f
#define SCT013_30A_SENS_MV_A   33.33f
