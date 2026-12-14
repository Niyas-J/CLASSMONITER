#pragma once

// ============================================================================
// ESP32 Smart Classroom Hardware & Fast Network Configuration
// ============================================================================

// --- 1. Wi-Fi & Backend REST API ---
#define WIFI_SSID         "YOUR_WIFI_SSID"
#define WIFI_PASSWORD     "YOUR_WIFI_PASSWORD"

// Set to your Vercel deployment URL or local LAN PC IP:
// e.g. "https://smart-classroom-monitor-phi.vercel.app/api/v1/telemetry"
// or   "http://192.168.1.100:8000/api/v1/telemetry"
#define API_TELEMETRY_URL "https://smart-classroom-monitor-phi.vercel.app/api/v1/telemetry"
#define DEVICE_API_KEY    "change-this-to-a-strong-device-key"

// --- 2. Device Identity ---
#define DEVICE_ID         "ESP32_CLASSROOM_01"
#define CLASSROOM_CODE    "CR-101"
#define BOARD_TYPE        "ESP32-DevKit-V1"
#define FIRMWARE_VERSION  "1.1.0-fast"

// --- 3. Fast Sampling & Transmission Timing ---
#define TELEMETRY_INTERVAL_MS 1000   // Fast 1-second update cycle
#define HTTP_TIMEOUT_MS       2500

// --- 4. Actual GPIO Pin Configuration ---
// Matches hardware: DHT11 on GPIO 4, LM393 digital on GPIO 27, ACS712 on GPIO 34 (ADC1)
#define PIN_DHT               4
#define DHT_TYPE              DHT11

#define PIN_LM393_DIGITAL     27     // Digital comparator DO (Sound / Light / Motion trigger)
#define PIN_ACS712_ANALOG     34     // ADC1_CH6 (safe with Wi-Fi active)

// --- 5. ACS712 Calibration & Voltage Divider ---
// Divider: 12k series + 20k to GND -> (12+20)/20 = 1.60 gain to reconstruct 5V sensor output
#define ACS712_DIVIDER_GAIN   1.60f
#define ACS712_MODEL          "ACS712_5A"
#define ACS712_SENS_V_PER_A   0.185f // 185 mV/A for 5A | 0.100 for 20A | 0.066 for 30A
#define AUTO_CALIBRATE_ZERO   true
#define DEFAULT_ZERO_VOLTS    2.500f // Fallback mid-rail 2.50V when no load
#define CURRENT_NOISE_FLOOR_A 0.04f
