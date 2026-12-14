# AI-Based Smart Classroom Comfort & Energy Optimization System

A production-grade IoT monitoring platform built with **ESP32 (Arduino C++)**, **FastAPI (Python)**, **MySQL 8.0**, **Scikit-learn (Isolation Forest)**, and **Streamlit + Plotly**.

---

## Key Features

- **Real Hardware Integration (ESP32 over Wi-Fi REST API):**
  - **DHT22:** Temperature (°C) & Relative Humidity (%) with NaN/disconnect detection.
  - **LDR:** Light intensity (ADC1 analog or digital DO).
  - **PIR Motion Sensor:** Classroom presence/movement detection (`ACTIVE` / `INACTIVE` with configurable 5-minute inactivity timeout).
  - **Sound Sensor:** Acoustic noise monitoring (ADC1 peak-to-peak envelope or digital DO).
  - **Current Sensor:** Configurable calibration for `ACS712_5A/20A/30A`, `SCT013_30A`, or `INA219_DC` with honest power ($P = V \cdot I$) and $\text{kWh}$ integration.
- **Strict Mode Isolation (`LIVE` vs `DEMO`):**
  - `LIVE HARDWARE MODE` only accepts and displays genuine ESP32 telemetry.
  - `DEMO / SIMULATION MODE` provides one-click realistic scenarios without ever mixing simulated readings into live hardware tables.
- **AI Anomaly Detection (`IsolationForest`):**
  - Multivariate Scikit-learn Isolation Forest trained on historical power, current, occupancy, hour-of-day, rolling mean, and power delta.
  - Safely reports `INSUFFICIENT_DATA` until minimum baseline samples (`30`) are collected—never generates fake AI alerts.
- **Indicative Comfort Index (0–100):** Weighted breakdown of Temperature (45%), Humidity (30%), and Light (25%) with clear project-metric disclaimer.
- **Smart Recommendations & Real-Time Alerts:** Automated energy-waste detection (`INACTIVE` classroom still consuming power), thermal/lighting/noise alerts, and hardware offline watchdog.

---

## Project Structure

```text
CM/
├── backend/
│   ├── api.py                      # FastAPI REST endpoints & background watchdog
│   ├── config.py                   # Pydantic environment settings
│   ├── db.py                       # SQLAlchemy MySQL engine & session management
│   ├── models.py                   # ORM models matching MySQL schema
│   ├── schemas.py                  # Telemetry & API Pydantic schemas
│   └── services/
│       ├── alerts.py               # Deduplicated alerts & offline watchdog
│       ├── anomaly_detection.py    # Scikit-learn Isolation Forest engine
│       ├── comfort.py              # Indicative comfort score breakdown
│       ├── energy.py               # Current sensor specs & kWh integration
│       ├── ingestion.py            # Unified telemetry pipeline
│       ├── occupancy.py            # PIR occupancy + timeout state machine
│       ├── recommendations.py      # Sensor-backed smart recommendations
│       ├── simulator.py            # Isolated DEMO mode generator
│       └── validation.py           # Sensor fault & range validation
├── database/
│   ├── schema.sql                  # MySQL 8.0 tables & indexes
│   └── seed.sql                    # Default CR-101 classroom, device & settings
├── docs/
│   └── HARDWARE_WIRING_GUIDE.md    # GPIO pinout, safety rules & calibration
├── firmware/
│   └── esp32_smart_classroom/
│       ├── config.h                # Wi-Fi, API key, GPIO pins, sensor models
│       └── esp32_smart_classroom.ino
├── frontend/
│   ├── api_client.py               # Backend HTTP client
│   ├── app.py                      # Streamlit entry point (11 sidebar pages)
│   ├── pages_core.py               # Pages 1–6 (Overview, Live, Occupancy, Energy, AI, Comfort)
│   ├── pages_ops.py                # Pages 7–11 (Recommendations, Alerts, Reports, Hardware, Settings)
│   └── styles.py                   # Dark-navy glassmorphic theme
├── tests/
│   └── test_system.py              # Comprehensive pytest suite
├── docker-compose.yml              # MySQL 8.0 container with auto-schema init
├── .env.example
└── requirements.txt
```

---

## Installation & Execution

### 1. Configure Environment
```powershell
copy .env.example .env
```
Edit `.env` to set your `ESP32_API_KEY` and MySQL credentials if needed.

### 2. Start MySQL 8.0 (Docker Compose)
```powershell
docker compose up -d
```
*(Or import `database/schema.sql` and `database/seed.sql` into your local MySQL 8.0 server.)*

### 3. Install Python Dependencies
```powershell
pip install -r requirements-local.txt
```

### 4. Start the Python FastAPI Backend
```powershell
uvicorn backend.api:app --host 0.0.0.0 --port 8000
```
Verify backend health at `http://localhost:8000/api/v1/health` (or interactive Swagger docs at `http://localhost:8000/docs`).

### 5. Start the Streamlit Dashboard
In a second terminal:
```powershell
streamlit run frontend/app.py
```
Open the URL printed by Streamlit (usually `http://localhost:8501`).

### 6. Connect Physical ESP32 Hardware
Follow [`docs/HARDWARE_WIRING_GUIDE.md`](docs/HARDWARE_WIRING_GUIDE.md) to wire your sensors, update `firmware/esp32_smart_classroom/config.h` with your Wi-Fi credentials and PC LAN IP (`ipconfig`), upload `esp32_smart_classroom.ino`, and switch the dashboard to **LIVE** mode in **System Settings**.

---

## Running Automated Tests
```powershell
pytest -v
```

## Database Backup & Recovery
See [`docs/DATABASE_BACKUP_GUIDE.md`](docs/DATABASE_BACKUP_GUIDE.md) for MySQL `mysqldump`, restore, and Docker volume backup procedures.

## Deploying to Vercel (FastAPI Serverless + Web UI)
- `api/index.py` wraps the FastAPI backend (`backend/api.py`) for Vercel Python Serverless Functions.
- `public/index.html` provides the lightweight web dashboard calling `/api/v1/...`.
- Set `DATABASE_URL` (hosted MySQL) and `ESP32_API_KEY` in Vercel Project Environment Variables for persistent `LIVE` hardware telemetry across serverless invocations.
