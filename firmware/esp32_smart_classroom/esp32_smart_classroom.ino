/*
 * ============================================================================
 * Smart Classroom Comfort & Energy Optimization System
 * Fast ESP32 Firmware (Wi-Fi Keep-Alive + USB Serial JSON Auto-Bridge)
 * ============================================================================
 * Hardware:
 *   - DHT11 Temperature & Humidity -> GPIO 4
 *   - LM393 Digital Sensor         -> GPIO 27
 *   - ACS712 Current Sensor        -> GPIO 34 (12k/20k divider, gain 1.60)
 *
 * Libraries:
 *   - DHT sensor library (Adafruit) + Adafruit Unified Sensor
 *   - ArduinoJson (v7.x)
 * ============================================================================
 */

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include "config.h"

DHT dht(PIN_DHT, DHT_TYPE);

WiFiClient plainClient;
WiFiClientSecure secureClient;
HTTPClient http;

float zeroOffsetVolts = DEFAULT_ZERO_VOLTS;
unsigned long lastTelemetryMs = 0;
unsigned long lastWifiAttemptMs = 0;

float lastValidTemp = NAN;
float lastValidHum = NAN;
uint8_t dhtMissCount = 0;

// ----------------------------------------------------------------------------
// Non-blocking Fast Wi-Fi Connection
// ----------------------------------------------------------------------------
void ensureWiFiFast() {
  if (strcmp(WIFI_SSID, "YOUR_WIFI_SSID") == 0 || strlen(WIFI_SSID) == 0) return;
  if (WiFi.status() == WL_CONNECTED) return;

  unsigned long now = millis();
  if (now - lastWifiAttemptMs < 5000) return;
  lastWifiAttemptMs = now;

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false); // Disable modem sleep for lowest latency
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.println("[WiFi] Connecting in background...");
}

// ----------------------------------------------------------------------------
// Boot Zero-Current Calibration (Keep Load OFF at Boot)
// ----------------------------------------------------------------------------
void calibrateACS712Zero() {
  long mvSum = 0;
  const int N = 120;
  for (int i = 0; i < N; i++) {
    mvSum += analogReadMilliVolts(PIN_ACS712_ANALOG);
    delay(2);
  }
  float pinVolts = ((float)mvSum / (float)N) / 1000.0f;
  float measuredZero = pinVolts * ACS712_DIVIDER_GAIN;
  if (measuredZero >= 0.40f) {
    zeroOffsetVolts = measuredZero;
  }
  Serial.printf("[CAL] ACS712 Zero Offset: %.3f V\n", zeroOffsetVolts);
}

// ----------------------------------------------------------------------------
// Setup
// ----------------------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);

  pinMode(PIN_LM393_DIGITAL, INPUT);
  dht.begin();

  if (AUTO_CALIBRATE_ZERO) {
    calibrateACS712Zero();
  }

  secureClient.setInsecure(); // Allow HTTPS to Vercel without hardcoded root CA
  http.setReuse(true);        // Persistent HTTP Keep-Alive for fast telemetry
  http.setTimeout(HTTP_TIMEOUT_MS);

  ensureWiFiFast();
  Serial.println("SMART CLASSROOM FAST SYSTEM READY");
}

// ----------------------------------------------------------------------------
// Fast Main Loop (1-second cycle; prints USB JSON + posts over Wi-Fi)
// ----------------------------------------------------------------------------
void loop() {
  ensureWiFiFast();

  unsigned long now = millis();
  if (now - lastTelemetryMs < TELEMETRY_INTERVAL_MS) {
    delay(10);
    return;
  }
  lastTelemetryMs = now;

  // 1. DHT11 (cache brief single-cycle misses up to 3s to prevent dashboard flicker)
  float temperature = dht.readTemperature();
  float humidity = dht.readHumidity();
  bool dhtValid = !isnan(temperature) && !isnan(humidity);
  if (dhtValid) {
    lastValidTemp = temperature;
    lastValidHum = humidity;
    dhtMissCount = 0;
  } else if (dhtMissCount < 3 && !isnan(lastValidTemp) && !isnan(lastValidHum)) {
    dhtMissCount++;
    temperature = lastValidTemp;
    humidity = lastValidHum;
    dhtValid = true;
  }

  // 2. LM393 Digital
  int lm393Status = digitalRead(PIN_LM393_DIGITAL);

  // 3. ACS712 Current (fast 32-sample average)
  int acsRaw = analogRead(PIN_ACS712_ANALOG);
  long mvAcc = 0;
  const int SAMPLES = 32;
  for (int i = 0; i < SAMPLES; i++) {
    mvAcc += analogReadMilliVolts(PIN_ACS712_ANALOG);
  }
  float acsOutputVoltage = (((float)mvAcc / (float)SAMPLES) / 1000.0f) * ACS712_DIVIDER_GAIN;
  float currentA = fabs(acsOutputVoltage - zeroOffsetVolts) / ACS712_SENS_V_PER_A;
  if (currentA < CURRENT_NOISE_FLOOR_A) currentA = 0.0f;

  // 4. Build JSON Payload (flat + calibrated current_a)
  JsonDocument doc;
  doc["device_id"] = DEVICE_ID;
  doc["classroom_code"] = CLASSROOM_CODE;
  doc["mode"] = "LIVE";
  if (dhtValid) {
    doc["temperature_c"] = serialized(String(temperature, 2));
    doc["humidity_percent"] = serialized(String(humidity, 2));
  } else {
    doc["temperature_c"] = nullptr;
    doc["humidity_percent"] = nullptr;
  }
  doc["lm393_digital"] = lm393Status;
  doc["acs712_adc_raw"] = acsRaw;
  doc["acs712_output_voltage"] = serialized(String(acsOutputVoltage, 3));
  doc["current_a"] = serialized(String(currentA, 4));
  doc["current_zero_offset_v"] = serialized(String(zeroOffsetVolts, 3));
  doc["wifi_rssi"] = (WiFi.status() == WL_CONNECTED) ? WiFi.RSSI() : 0;
  doc["uptime_sec"] = (unsigned long)(millis() / 1000UL);

  String payload;
  serializeJson(doc, payload);

  // Always emit single-line JSON on USB Serial so scripts/usb_bridge.py ingests in <10ms
  Serial.println(payload);

  // 5. Fast HTTP POST over Wi-Fi with Keep-Alive & X-API-Key
  if (WiFi.status() == WL_CONNECTED) {
    String url = String(API_TELEMETRY_URL);
    bool begun = url.startsWith("https://")
      ? http.begin(secureClient, url)
      : http.begin(plainClient, url);
    if (begun) {
      http.addHeader("Content-Type", "application/json");
      http.addHeader("X-API-Key", DEVICE_API_KEY);
      int code = http.POST(payload);
      if (code <= 0) {
        Serial.printf("[HTTP] Error: %s\n", http.errorToString(code).c_str());
      }
      http.end();
    }
  }
}
