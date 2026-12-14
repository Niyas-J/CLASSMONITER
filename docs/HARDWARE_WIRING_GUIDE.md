# Hardware Wiring, GPIO Pinout & Calibration Guide

This guide covers connecting the **ESP32** to all 5 physical classroom sensors safely and accurately.

---

## 1. Critical ESP32 Engineering Rules

1. **ADC1 vs ADC2 Rule (Wi-Fi Conflict):**
   On ESP32, **ADC2** pins (`GPIO 0, 2, 4, 12–15, 25–27`) **cannot perform `analogRead()` while Wi-Fi is enabled**.
   Therefore, all analog sensors (LDR, Sound AO, Current Sensor) are mapped strictly to **ADC1** pins (`GPIO 32, 33, 34, 35, 36, 39`).
2. **3.3V Logic & ADC Limit:**
   ESP32 GPIO pins are **3.3V max** (not 5V tolerant!). If any sensor module (such as ACS712) is powered from 5V (`VIN`) and outputs up to 5V analog, you **must** step down its `OUT` pin using a resistive voltage divider (e.g., `R1 = 10 kΩ` from Sensor OUT to GPIO32, `R2 = 20 kΩ` from GPIO32 to GND -> scales 5V to 3.33V max).
3. **Electrical Safety (AC Mains vs DC Bench Demo):**
   - **Never** connect ESP32 GPIO pins directly to AC mains (`120V/230V`).
   - For your **5V/12V DC bench demonstration**, place an `ACS712` (or `INA219`) in series with the positive DC load wire powering your classroom demo lamp/fan.
   - If ever deployed on AC mains in a real classroom, use a **galvanically isolated non-invasive CT clamp** (`SCT-013`) with a 1.65V mid-rail bias circuit.

---

## 2. Default GPIO Pin Assignment Table

These match `firmware/esp32_smart_classroom/config.h` and can be adjusted there if your wiring differs:

| Component | Signal Type | ESP32 GPIO | Pin Notes |
|---|---|---|---|
| **DHT22** (Temp & Humidity) | Digital 1-Wire | **GPIO 4** | Power: `3.3V`, `GND`. Bare 4-pin DHT22 needs a `4.7kΩ–10kΩ` pull-up resistor between DATA and `3.3V` (3-pin PCB modules usually include one). |
| **PIR Motion** (HC-SR501) | Digital Input | **GPIO 27** | Power module `VCC` to `5V (VIN)` (regulator onboard outputs 3.3V logic on `OUT`), `GND` to `GND`. Set sensitivity & time delay pots to minimum so the backend handles the 5-minute timeout cleanly. |
| **LDR Light Sensor** | Analog (`ADC1_CH6`) | **GPIO 34** | Input-only ADC1 pin. Connect `AO` here (powered at `3.3V`). If using a digital-only `DO` module, set `LDR_MODE_IS_ANALOG false` in `config.h` and wire `DO` to **GPIO 25**. |
| **Sound Sensor** (KY-037 / MAX4466) | Analog (`ADC1_CH7`) | **GPIO 35** | Input-only ADC1 pin. Connect `AO` here (powered at `3.3V`). If using digital trigger `DO`, set `SOUND_MODE_IS_ANALOG false` in `config.h` and wire `DO` to **GPIO 26**. |
| **Current Sensor** (ACS712 / SCT013) | Analog (`ADC1_CH4`) | **GPIO 32** | For `ACS712`: power `VCC` at `5V (VIN)` + `10kΩ/20kΩ` divider on `OUT` -> GPIO 32. For `INA219_DC`: connect via I2C `SDA=GPIO 21`, `SCL=GPIO 22`. |

---

## 3. Current Sensor Calibration Procedure

1. Select your exact sensor model in `config.h` (`CURRENT_SENSOR_MODEL`):
   - `ACS712_5A` (`185 mV/A`) — best resolution for 5V/12V DC bench loads (0.1A – 4.5A)
   - `ACS712_20A` (`100 mV/A`)
   - `ACS712_30A` (`66 mV/A`)
   - `SCT013_30A` (`33.33 mV/A`, AC isolated CT clamp)
   - `INA219_DC` (I2C digital high-side DC current/voltage sensor)
2. Keep `AUTO_CALIBRATE_ZERO_ON_BOOT true` in `config.h`.
3. **Ensure the test load is switched OFF** when resetting/booting the ESP32. The firmware takes 200 samples to measure the exact zero-current offset in millivolts (`calibratedZeroMv`).
4. Set your bench supply voltage (e.g., `12.0 V` or `5.0 V`, `DC`) in the dashboard's **System Settings** page so Power ($P = V \times I$) and integrated Energy ($\text{kWh}$) reflect real physical circuit measurements.

---

## 4. Arduino IDE Setup & Flashing

1. Install **ESP32 Board Package** (`esp32 by Espressif Systems`) in Arduino IDE Boards Manager.
2. Install required libraries via Library Manager:
   - `DHT sensor library` by Adafruit (accept installing `Adafruit Unified Sensor`)
   - `ArduinoJson` by Benoit Blanchon (v7+)
   - `Adafruit INA219` (only if using `INA219_DC`)
3. Open `firmware/esp32_smart_classroom/esp32_smart_classroom.ino`.
4. Edit `config.h`:
   - Set `WIFI_SSID` and `WIFI_PASSWORD` (ESP32 requires **2.4 GHz Wi-Fi**).
   - Run `ipconfig` on your PC and set `API_TELEMETRY_URL` to `http://<YOUR_PC_LAN_IP>:8000/api/v1/telemetry`.
   - Ensure `DEVICE_API_KEY` matches `ESP32_API_KEY` in your `.env` file.
5. Select **ESP32 Dev Module**, upload, and open **Serial Monitor at 115200 baud** to verify live JSON transmission and `HTTP 200` acknowledgments.
