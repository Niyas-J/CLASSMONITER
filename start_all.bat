@echo off
title Smart Classroom Auto-Runner (Backend + USB Bridge + Dashboard)
cd /d "%~dp0"

echo [1/3] Starting FastAPI Backend on http://localhost:8000 ...
start "SmartClassroom-Backend" cmd /k python -m uvicorn backend.api:app --host 0.0.0.0 --port 8000

timeout /t 2 /nobreak >nul

echo [2/3] Starting ESP32 USB Auto-Connect Bridge ...
start "SmartClassroom-USB-Bridge" cmd /k python scripts/usb_bridge.py

echo [3/3] Starting Streamlit Dashboard on http://localhost:8501 ...
start "SmartClassroom-Dashboard" cmd /k python -m streamlit run frontend/app.py --server.port 8501

echo.
echo All services launched! Open http://localhost:8501 in your browser.
pause
