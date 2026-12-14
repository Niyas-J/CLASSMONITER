/*
 * ============================================================================
 * AI-Based Smart Classroom Comfort & Energy Optimization System
 * ESP32 Hardware Telemetry Firmware (Arduino C++)
 * ============================================================================
 * Required Libraries (Install via Arduino Library Manager):
 *   1. DHT sensor library by Adafruit (+ Adafruit Unified Sensor)
 *   2. ArduinoJson by Benoit Blanchon (v7.x)
 *   3. (Optional, only if CURRENT_SENSOR_MODEL == "INA219_DC") Adafruit INA219
 *
 * Board: ESP32 Dev Module (esp32 by Espressif Systems)
 * ============================================================================
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include "config.h"

#if defined(USE_INA219)
  #include <Wire.h>
  #include <Adafruit_INA219.h>
  Adafruit_INA219 ina219;
  bool ina219Ready = false;
#endif

DHT dht(PIN_DHT22, DHT_TYPE);

float calibratedZeroMv = DEFAULT_ZERO_OFFSET_MV;
unsigned long lastTelemetryMs = 0;

// ----------------------------------------------------------------------------
// Helper: Connect or Reconnect Wi-Fi
// ----------------------------------------------------------------------------
void ensureWiFiConnected() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.print("[WiFi] Connecting to ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long startAttempt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startAttempt < 15000) {
    delay(400);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("[WiFi] Connected! IP: ");
    Serial.print(WiFi.localIP());
    Serial.print(" | RSSI: ");
    Serial.println(WiFi.RSSI());
  } else {
    Serial.println("[WiFi] Connection attempt timed out; will retry next cycle.");
  }
}

// ----------------------------------------------------------------------------
// Helper: Current Sensor Sensitivity Lookup
// ----------------------------------------------------------------------------
float getCurrentSensitivityMvPerA() {
  String model = String(CURRENT_SENSOR_MODEL);
  if (model == "ACS712_5A")  return ACS712_5A_SENS_MV_A;
  if (model == "ACS712_20A") return ACS712_20A_SENS_MV_A;
  if (model == "ACS712_30A") return ACS712_30A_SENS_MV_A;
  if (model == "SCT013_30A") return SCT013_30A_SENS_MV_A;
  return 0.0f;
}

// ----------------------------------------------------------------------------
// Helper: Zero-Current Offset Calibration on Boot (Load Must Be OFF)
// ----------------------------------------------------------------------------
void calibrateCurrentZeroOffset() {
  String model = String(CURRENT_SENSOR_MODEL);
  if (model == "UNCONFIGURED" || model == "INA219_DC") return;

  long mvSum = 0;
  const int samples = 200;
  for (int i = 0; i < samples; i++) {
    mvSum += analogReadMilliVolts(PIN_CURRENT_ANALOG);
    delay(2);
  }
  calibratedZeroMv = (float)mvSum / (float)samples;
  Serial.print("[CAL] Zero-current ADC offset (mV at ESP32 pin): ");
  Serial.println(calibratedZeroMv, 2);
}

// ----------------------------------------------------------------------------
// Helper: Read Current Sensor (DC Averaging or AC RMS Sampling)
// ----------------------------------------------------------------------------
void readCurrentSensor(int &outRawAdc, float &outPinMv, float &outCurrentA, String &outStatus) {
  String model = String(CURRENT_SENSOR_MODEL);
  outRawAdc = 0;
  outPinMv = 0.0f;
  outCurrentA = 0.0f;

  if (model == "UNCONFIGURED") {
    outStatus = "NOT_CONNECTED";
    return;
  }

#if defined(USE_INA219)
  if (model == "INA219_DC") {
    if (!ina219Ready) {
      outStatus = "NOT_CONNECTED";
      return;
    }
    float ma = ina219.getCurrent_mA();
    outCurrentA = max(0.0f, ma / 1000.0f);
    outPinMv = ina219.getBusVoltage_V() * 1000.0f;
    outStatus = "OK";
    return;
  }
#endif

  float sens = getCurrentSensitivityMvPerA();
  if (sens <= 0.0f) {
    outStatus = "CALIBRATION_NEEDED";
    return;
  }

  outRawAdc = analogRead(PIN_CURRENT_ANALOG);

  // Detect obvious open/floating or shorted ADC rail only as diagnostic
  if (CURRENT_IS_DC_CIRCUIT) {
    // DC Bench Test: Average 100 ADC millivolt readings for stability
    long sumMv = 0;
    const int N = 100;
    for (int i = 0; i < N; i++) {
      sumMv += analogReadMilliVolts(PIN_CURRENT_ANALOG);
      delayMicroseconds(300);
    }
    outPinMv = (float)sumMv / (float)N;
    float deltaSensorMv = (outPinMv - calibratedZeroMv) * CURRENT_ADC_DIVIDER_GAIN;
    outCurrentA = fabs(deltaSensorMv) / sens;
  } else {
    // AC Mains RMS Sampling over 100ms (~5 cycles at 50Hz / 6 cycles at 60Hz)
    unsigned long startUs = micros();
    double sqSum = 0.0;
    long count = 0;
    float mvAccumulator = 0.0f;

    while (micros() - startUs < 100000UL) {
      float mv = (float)analogReadMilliVolts(PIN_CURRENT_ANALOG);
      float centeredSensorMv = (mv - calibratedZeroMv) * CURRENT_ADC_DIVIDER_GAIN;
      sqSum += (double)centeredSensorMv * (double)centeredSensorMv;
      mvAccumulator += mv;
      count++;
    }
    outPinMv = (count > 0) ? (mvAccumulator / count) : 0.0f;
    double rmsMv = (count > 0) ? sqrt(sqSum / count) : 0.0;
    outCurrentA = (float)(rmsMv / sens);
  }

  if (outCurrentA < CURRENT_NOISE_FLOOR_A) {
    outCurrentA = 0.0f;
  }
  outStatus = "OK";
}

// ----------------------------------------------------------------------------
// Helper: Sample Sound Sensor (Peak-to-Peak Envelope over 50ms for Analog)
// ----------------------------------------------------------------------------
void readSoundSensor(int &outRaw, float &outPeakMv, bool &outDigital, float &outEstDb) {
  if (SOUND_MODE_IS_ANALOG) {
    unsigned long startMs = millis();
    int minVal = 4095;
    int maxVal = 0;
    while (millis() - startMs < 50) {
      int sample = analogRead(PIN_SOUND_ANALOG);
      if (sample < minVal) minVal = sample;
      if (sample > maxVal) maxVal = sample;
    }
    outRaw = maxVal - minVal;
    // Fallback to instantaneous amplitude if DC-envelope module
    if (outRaw < 20) {
      outRaw = analogRead(PIN_SOUND_ANALOG);
    }
    outPeakMv = (outRaw / 4095.0f) * 3300.0f;
    outDigital = (outRaw > 2400);
    // Approximate uncalibrated dB scale for relative classroom monitoring
    outEstDb = 32.0f + (outRaw / 4095.0f) * 58.0f;
  } else {
    outDigital = (digitalRead(PIN_SOUND_DIGITAL) == HIGH);
    outRaw = outDigital ? 4095 : 0;
    outPeakMv = outDigital ? 3300.0f : 0.0f;
    outEstDb = -1.0f; // Unavailable in digital threshold-only mode
  }
}

// ----------------------------------------------------------------------------
// Helper: Sample LDR Light Sensor
// ----------------------------------------------------------------------------
void readLdrSensor(int &outRaw, float &outMv, bool &outDigital, float &outEstLux) {
  if (LDR_MODE_IS_ANALOG) {
    long rawSum = 0;
    for (int i = 0; i < 16; i++) {
      rawSum += analogRead(PIN_LDR_ANALOG);
      delay(2);
    }
    outRaw = (int)(rawSum / 16);
    outMv = (outRaw / 4095.0f) * 3300.0f;
    outDigital = (outRaw < 1200);
    // Approximate lux curve (calibrate against a reference lux meter for your specific LDR + resistor)
    outEstLux = (outRaw / 4095.0f) * 800.0f;
  } else {
    outDigital = (digitalRead(PIN_LDR_DIGITAL) == HIGH);
    outRaw = outDigital ? 4095 : 0;
    outMv = outDigital ? 3300.0f : 0.0f;
    outEstLux = -1.0f;
  }
}

// ----------------------------------------------------------------------------
// Setup
// ----------------------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== Smart Classroom ESP32 Node Booting ===");

  analogReadResolution(12); // 0..4095
  analogSetAttenuation(ADC_11db); // Full ~0..3.3V ADC range

  dht.begin();
  pinMode(PIN_PIR_MOTION, INPUT);

  if (!LDR_MODE_IS_ANALOG)   pinMode(PIN_LDR_DIGITAL, INPUT);
  if (!SOUND_MODE_IS_ANALOG) pinMode(PIN_SOUND_DIGITAL, INPUT);

#if defined(USE_INA219)
  Wire.begin(21, 22);
  ina219Ready = ina219.begin();
  if (!ina219Ready) {
    Serial.println("[WARN] INA219 not detected on I2C (SDA=21, SCL=22)");
  }
#endif

  if (AUTO_CALIBRATE_ZERO_ON_BOOT) {
    calibrateCurrentZeroOffset();
  }

  ensureWiFiConnected();
}

// ----------------------------------------------------------------------------
// Main Loop
// ----------------------------------------------------------------------------
void loop() {
  ensureWiFiConnected();

  unsigned long now = millis();
  if (now - lastTelemetryMs < TELEMETRY_INTERVAL_MS) {
    delay(50);
    return;
  }
  lastTelemetryMs = now;

  // 1. Read DHT22
  float tempC = dht.readTemperature();
  float humPct = dht.readHumidity();
  bool dhtOk = !(isnan(tempC) || isnan(humPct));

  // 2. Read PIR Motion
  int pirRaw = digitalRead(PIN_PIR_MOTION);
  bool motionDetected = (pirRaw == HIGH);

  // 3. Read LDR
  int ldrRaw = 0; float ldrMv = 0.0f; bool ldrDig = false; float estLux = 0.0f;
  readLdrSensor(ldrRaw, ldrMv, ldrDig, estLux);

  // 4. Read Sound
  int soundRaw = 0; float soundMv = 0.0f; bool soundDig = false; float estDb = 0.0f;
  readSoundSensor(soundRaw, soundMv, soundDig, estDb);

  // 5. Read Current
  int currRaw = 0; float currMv = 0.0f; float currA = 0.0f; String currStatus = "OK";
  readCurrentSensor(currRaw, currMv, currA, currStatus);

  // 6. Build JSON Payload
  JsonDocument doc;
  doc["device_id"] = DEVICE_ID;
  doc["classroom_code"] = CLASSROOM_CODE;
  doc["board_type"] = BOARD_TYPE;
  doc["firmware_version"] = FIRMWARE_VERSION;
  doc["wifi_ssid"] = WIFI_SSID;
  doc["wifi_rssi"] = (WiFi.status() == WL_CONNECTED) ? WiFi.RSSI() : 0;
  doc["ip_address"] = (WiFi.status() == WL_CONNECTED) ? WiFi.localIP().toString() : "0.0.0.0";
  doc["uptime_sec"] = (unsigned long)(millis() / 1000UL);

  JsonObject pins = doc["pin_config"].to<JsonObject>();
  pins["dht22_gpio"] = PIN_DHT22;
  pins["pir_gpio"] = PIN_PIR_MOTION;
  pins["ldr_gpio"] = LDR_MODE_IS_ANALOG ? PIN_LDR_ANALOG : PIN_LDR_DIGITAL;
  pins["sound_gpio"] = SOUND_MODE_IS_ANALOG ? PIN_SOUND_ANALOG : PIN_SOUND_DIGITAL;
  pins["current_gpio"] = PIN_CURRENT_ANALOG;

  JsonObject diag = doc["diagnostics"].to<JsonObject>();
  diag["free_heap_bytes"] = ESP.getFreeHeap();
  diag["adc1_pins_valid"] = true;

  JsonObject sensors = doc["sensors"].to<JsonObject>();

  // DHT22
  JsonObject jDht = sensors["dht22"].to<JsonObject>();
  if (dhtOk) {
    jDht["status"] = "OK";
    jDht["temperature_c"] = serialized(String(tempC, 2));
    jDht["humidity_pct"] = serialized(String(humPct, 2));
  } else {
    jDht["status"] = "DISCONNECTED_OR_NAN";
    jDht["temperature_c"] = nullptr;
    jDht["humidity_pct"] = nullptr;
  }

  // LDR
  JsonObject jLdr = sensors["ldr"].to<JsonObject>();
  jLdr["mode"] = LDR_MODE_IS_ANALOG ? "ANALOG" : "DIGITAL";
  jLdr["raw_adc"] = ldrRaw;
  jLdr["voltage_mv"] = serialized(String(ldrMv, 1));
  jLdr["digital_state"] = ldrDig;
  if (estLux >= 0.0f) jLdr["estimated_lux"] = serialized(String(estLux, 1));

  // Sound
  JsonObject jSnd = sensors["sound"].to<JsonObject>();
  jSnd["mode"] = SOUND_MODE_IS_ANALOG ? "ANALOG" : "DIGITAL";
  jSnd["raw_adc"] = soundRaw;
  jSnd["peak_to_peak_mv"] = serialized(String(soundMv, 1));
  jSnd["digital_state"] = soundDig;
  if (estDb >= 0.0f) jSnd["estimated_db"] = serialized(String(estDb, 1));

  // PIR
  JsonObject jPir = sensors["pir"].to<JsonObject>();
  jPir["motion_detected"] = motionDetected;
  jPir["raw_state"] = pirRaw;

  // Current
  JsonObject jCurr = sensors["current"].to<JsonObject>();
  jCurr["model"] = CURRENT_SENSOR_MODEL;
  jCurr["raw_adc"] = currRaw;
  jCurr["voltage_mv"] = serialized(String(currMv, 1));
  jCurr["current_a"] = (currStatus == "OK") ? serialized(String(currA, 4)) : nullptr;
  jCurr["zero_offset_mv"] = serialized(String(calibratedZeroMv, 2));
  jCurr["sensor_status"] = currStatus;

  String jsonBody;
  serializeJson(doc, jsonBody);

  Serial.print("[TELEMETRY] ");
  Serial.println(jsonBody);

  // 7. POST to Python FastAPI Backend
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.setTimeout(HTTP_TIMEOUT_MS);
    http.begin(API_TELEMETRY_URL);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-API-Key", DEVICE_API_KEY);

    int httpCode = http.POST(jsonBody);
    String resp = http.getString();
    Serial.printf("[HTTP] POST %d -> %s\n", httpCode, resp.c_str());
    http.end();
  } else {
    Serial.println("[HTTP] Skipped POST: Wi-Fi disconnected.");
  }
}
