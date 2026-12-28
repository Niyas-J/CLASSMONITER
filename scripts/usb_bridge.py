"""USB Serial Auto-Connect Bridge for ESP32 Smart Classroom Node.

Automatically detects when an ESP32 is connected via USB, reads live sensor
output at 115200 baud (supporting both single-line JSON and the Serial text
format), and forwards readings immediately to the Python FastAPI backend
(and optionally mirrors to Vercel in a non-blocking background thread).
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import sys
import time
from dotenv import load_dotenv
import requests
import serial
import serial.tools.list_ports

load_dotenv()

LOCAL_API_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/v1/telemetry"
VERCEL_API_URL = os.getenv("VERCEL_TELEMETRY_URL", "").strip()
API_KEY = os.getenv("ESP32_API_KEY", "change-this-to-a-strong-device-key")
BAUD_RATE = int(os.getenv("ESP32_BAUD_RATE", "115200"))

_session = requests.Session()
_session.headers.update({"Content-Type": "application/json", "X-API-Key": API_KEY})
_mirror_pool = ThreadPoolExecutor(max_workers=2)


def find_esp32_port() -> str | None:
    """Auto-detect an attached ESP32 USB-UART port (CP210x, CH340, FTDI, JTAG)."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None
    preferred_keywords = ("cp210", "ch340", "ch910", "silicon labs", "usb serial", "uart", "esp32", "jtag")
    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''} {p.hwid or ''}".lower()
        if any(kw in desc for kw in preferred_keywords):
            return p.device
    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''}".lower()
        if "bluetooth" not in desc and p.device.upper() != "COM1":
            return p.device
    return ports[0].device


def _post_json(url: str, data: dict) -> tuple[int, str]:
    resp = _session.post(url, json=data, timeout=8)
    return resp.status_code, resp.text


def dispatch_payload(data: dict, port: str | None = None) -> None:
    """Send telemetry fast to local backend and mirror to Vercel asynchronously if configured."""
    data.setdefault("device_id", "ESP32_CLASSROOM_01")
    data.setdefault("classroom_code", "CR-101")
    data.setdefault("mode", "LIVE")
    if port:
        data.setdefault("wifi_ssid", f"USB ({port})")
        data.setdefault("ip_address", f"USB:{port}")

    t0 = time.perf_counter()
    try:
        code, body = _post_json(LOCAL_API_URL, data)
        ms = (time.perf_counter() - t0) * 1000.0
        print(f"[USB->LOCAL] HTTP {code} ({ms:.0f} ms) -> {body[:120]}")
    except Exception as exc:
        print(f"[USB->LOCAL] Error: {exc}")

    if VERCEL_API_URL:
        _mirror_pool.submit(_safe_mirror_vercel, dict(data))


def _safe_mirror_vercel(data: dict) -> None:
    try:
        code, _ = _post_json(VERCEL_API_URL, data)
        print(f"[USB->VERCEL] HTTP {code}")
    except Exception as exc:
        print(f"[USB->VERCEL] Skipped: {exc}")


def parse_text_block(lines: list[str]) -> dict | None:
    """Parse multi-line `SMART CLASSROOM READINGS` Serial text output into flat JSON."""
    joined = "\n".join(lines)
    if "SMART CLASSROOM READINGS" not in joined and "ACS712" not in joined:
        return None

    payload: dict = {"device_id": "ESP32_CLASSROOM_01", "mode": "LIVE"}

    m_temp = re.search(r"Temperature:\s*([-+]?\d+(?:\.\d+)?)", joined)
    m_hum = re.search(r"Humidity:\s*([-+]?\d+(?:\.\d+)?)", joined)
    m_lm = re.search(r"LM393 Digital:\s*(\d+)", joined)
    m_adc = re.search(r"ACS712 ADC:\s*(\d+)", joined)
    m_v = re.search(r"ACS712 Output:\s*([-+]?\d+(?:\.\d+)?)", joined)

    if m_temp:
        payload["temperature_c"] = float(m_temp.group(1))
    if m_hum:
        payload["humidity_percent"] = float(m_hum.group(1))
    if m_lm:
        payload["lm393_digital"] = int(m_lm.group(1))
    if m_adc:
        payload["acs712_adc_raw"] = int(m_adc.group(1))
    if m_v:
        payload["acs712_output_voltage"] = float(m_v.group(1))

    if len(payload) <= 2:
        return None
    return payload


def run_usb_bridge() -> None:
    """Main auto-connect loop monitoring USB COM ports continuously."""
    print("=== ESP32 USB Auto-Connect Bridge Started ===")
    print(f"Target Local API : {LOCAL_API_URL}")
    if VERCEL_API_URL:
        print(f"Mirror Vercel API: {VERCEL_API_URL}")

    while True:
        port = find_esp32_port()
        if not port:
            time.sleep(1.0)
            continue

        print(f"[USB] Detected ESP32 on {port} — connecting at {BAUD_RATE} baud...")
        try:
            ser = serial.Serial()
            ser.port = port
            ser.baudrate = BAUD_RATE
            ser.timeout = 0.5
            ser.dtr = False
            ser.rts = False
            ser.open()
            with ser:
                print(f"[USB] Connected to {port}! Streaming live readings...")
                text_buf: list[str] = []
                while True:
                    raw_line = ser.readline()
                    if not raw_line:
                        continue
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue

                    # 1. Fast path: single-line JSON (raw {...} or prefixed "[TELEMETRY] {...}")
                    json_candidate = None
                    if line.startswith("{") and line.endswith("}"):
                        json_candidate = line
                    elif "{" in line and line.endswith("}"):
                        idx = line.find("{")
                        json_candidate = line[idx:]

                    if json_candidate:
                        try:
                            data = json.loads(json_candidate)
                            if isinstance(data, dict) and (
                                "device_id" in data or "temperature_c" in data or "sensors" in data
                            ):
                                dispatch_payload(data, port=port)
                                text_buf.clear()
                                continue
                        except json.JSONDecodeError:
                            pass

                    # 2. Fallback path: multi-line human-readable Serial block
                    text_buf.append(line)
                    if "ACS712 Output:" in line or len(text_buf) >= 10:
                        parsed = parse_text_block(text_buf)
                        if parsed:
                            dispatch_payload(parsed, port=port)
                        text_buf.clear()

        except serial.SerialException as exc:
            print(f"[USB] Port {port} disconnected/busy ({exc}). Re-scanning in 1s...")
            time.sleep(1.0)
        except KeyboardInterrupt:
            print("\n[USB] Stopped by user.")
            sys.exit(0)


if __name__ == "__main__":
    run_usb_bridge()
