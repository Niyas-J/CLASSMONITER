"""Browser Web Serial USB Connector & Live Camera Enumerator for Streamlit."""

import os
import streamlit.components.v1 as components


def render_usb_and_device_connector(classroom_code: str) -> None:
    """Render Web Serial API USB connector + browser camera detector."""
    backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    browser_api = backend_url.replace("0.0.0.0", "127.0.0.1")

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <style>
        body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif; color: #111827; }}
        .box {{
          background: #FFFFFF;
          border: 1px solid #E2E8F0;
          border-radius: 12px;
          padding: 14px 16px;
        }}
        .row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 10px; }}
        .btn {{
          padding: 8px 13px;
          border-radius: 8px;
          border: 1px solid #E2E8F0;
          background: #FFFFFF;
          color: #111827;
          font-size: 13px;
          font-weight: 500;
          cursor: pointer;
        }}
        .btn-primary {{ background: #2563EB; border-color: #2563EB; color: #FFFFFF; }}
        .btn-red {{ background: #DC2626; border-color: #DC2626; color: #FFFFFF; }}
        input {{
          padding: 7px 10px;
          border: 1px solid #E2E8F0;
          border-radius: 8px;
          font-size: 13px;
          width: 240px;
        }}
        .log {{
          background: #F7F8FA;
          border: 1px solid #E2E8F0;
          border-radius: 8px;
          padding: 10px;
          font-family: ui-monospace, monospace;
          font-size: 12px;
          height: 110px;
          overflow-y: auto;
          white-space: pre-wrap;
        }}
        .cam-list {{ font-size: 13px; color: #64748B; margin-bottom: 8px; }}
      </style>
    </head>
    <body>
      <div class="box">
        <div class="cam-list" id="camInfo">Scanning browser-connected cameras...</div>
        <div class="row">
          <input id="apiKeyInput" type="password" placeholder="Enter ESP32 X-API-Key" />
          <button class="btn btn-primary" onclick="connectUsbSerial()">Connect USB Device (Browser COM Port)</button>
          <button class="btn btn-red" onclick="disconnectUsb()" id="discBtn" style="display:none;">Disconnect USB</button>
          <span id="usbState" style="font-size:13px;color:#64748B;">Not connected in browser</span>
        </div>
        <div class="log" id="serialLog">Click "Connect USB Device" in Chrome/Edge to stream directly from any plugged-in ESP32 COM port (remember to close Arduino IDE Serial Monitor first).</div>
      </div>

      <script>
        const API = "{browser_api}";
        const ROOM = "{classroom_code}";
        let port = null;
        let reader = null;
        let keepReading = false;
        let textBuf = [];
        let pktCount = 0;

        function appendLog(msg) {{
          const el = document.getElementById("serialLog");
          el.textContent = (el.textContent + "\\n" + msg).split("\\n").slice(-20).join("\\n");
          el.scrollTop = el.scrollHeight;
        }}

        async function detectCameras() {{
          try {{
            if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) {{
              document.getElementById("camInfo").textContent = "Camera enumeration not supported in this browser.";
              return;
            }}
            const devs = await navigator.mediaDevices.enumerateDevices();
            const cams = devs.filter(d => d.kind === "videoinput");
            if (!cams.length) {{
              document.getElementById("camInfo").innerHTML = "<b>Detected Cameras:</b> None found";
            }} else {{
              const names = cams.map((c, i) => c.label || `Camera #${{i+1}}`).join(", ");
              document.getElementById("camInfo").innerHTML = `<b>Detected Cameras (${{cams.length}}):</b> <span style="color:#16A34A;">${{names}}</span>`;
            }}
          }} catch (e) {{
            document.getElementById("camInfo").textContent = "Camera scan: " + e.message;
          }}
        }}

        function parseTextBlock(lines) {{
          const joined = lines.join("\\n");
          if (!joined.includes("SMART CLASSROOM READINGS") && !joined.includes("ACS712")) return null;
          const p = {{ device_id: "ESP32_CLASSROOM_01", classroom_code: ROOM, mode: "LIVE" }};
          const mT = joined.match(/Temperature:\\s*([-+]?\\d+(?:\\.\\d+)?)/);
          const mH = joined.match(/Humidity:\\s*([-+]?\\d+(?:\\.\\d+)?)/);
          const mL = joined.match(/LM393 Digital:\\s*(\\d+)/);
          const mA = joined.match(/ACS712 ADC:\\s*(\\d+)/);
          const mV = joined.match(/ACS712 Output:\\s*([-+]?\\d+(?:\\.\\d+)?)/);
          if (mT) p.temperature_c = parseFloat(mT[1]);
          if (mH) p.humidity_percent = parseFloat(mH[1]);
          if (mL) p.lm393_digital = parseInt(mL[1]);
          if (mA) p.acs712_adc_raw = parseInt(mA[1]);
          if (mV) p.acs712_output_voltage = parseFloat(mV[1]);
          return Object.keys(p).length > 3 ? p : null;
        }}

        async function forwardTelemetry(obj) {{
          const key = document.getElementById("apiKeyInput").value.trim() || "change-this-to-a-strong-device-key";
          obj.classroom_code = obj.classroom_code || ROOM;
          obj.mode = "LIVE";
          obj.wifi_ssid = obj.wifi_ssid || "USB (Browser WebSerial)";
          obj.ip_address = obj.ip_address || "USB:WebSerial";
          const r = await fetch(`${{API}}/api/v1/telemetry`, {{
            method: "POST",
            headers: {{ "Content-Type": "application/json", "X-API-Key": key }},
            body: JSON.stringify(obj)
          }});
          if (r.ok) {{
            pktCount += 1;
            document.getElementById("usbState").innerHTML = `<b style="color:#16A34A;">USB LIVE (${{pktCount}} pkts)</b>`;
            appendLog(`[LIVE #${{pktCount}}] T=${{obj.temperature_c ?? "—"}}°C H=${{obj.humidity_percent ?? "—"}}% I=${{obj.current_a ?? "—"}}A`);
          }} else {{
            const errTxt = await r.text();
            appendLog(`[POST ${{r.status}}] ${{errTxt.slice(0, 120)}}`);
          }}
        }}

        async function connectUsbSerial() {{
          if (!("serial" in navigator)) {{
            alert("Web Serial API requires Chrome or Edge over localhost or HTTPS.");
            return;
          }}
          try {{
            port = await navigator.serial.requestPort();
            await port.open({{ baudRate: 115200 }});
            keepReading = true;
            document.getElementById("usbState").innerHTML = '<b style="color:#16A34A;">Connected via USB</b>';
            document.getElementById("discBtn").style.display = "inline-block";
            appendLog("[USB] Connected at 115200 baud. Listening...");

            const decoder = new TextDecoderStream();
            port.readable.pipeTo(decoder.writable);
            reader = decoder.readable.getReader();

            let carry = "";
            while (keepReading) {{
              const {{ value, done }} = await reader.read();
              if (done) break;
              if (!value) continue;
              carry += value;
              const lines = carry.split(/\\r?\\n/);
              carry = lines.pop() || "";
              for (const raw of lines) {{
                const line = raw.trim();
                if (!line) continue;
                if (line.startsWith("{{") && line.endsWith("}}")) {{
                  try {{
                    const obj = JSON.parse(line);
                    await forwardTelemetry(obj);
                    textBuf = [];
                    continue;
                  }} catch (e) {{}}
                }}
                textBuf.push(line);
                if (line.includes("ACS712 Output:") || textBuf.length >= 10) {{
                  const parsed = parseTextBlock(textBuf);
                  if (parsed) await forwardTelemetry(parsed);
                  textBuf = [];
                }}
              }}
            }}
          }} catch (e) {{
            appendLog("[USB Error] " + e.message);
          }}
        }}

        async function disconnectUsb() {{
          keepReading = false;
          try {{ if (reader) await reader.cancel(); }} catch (e) {{}}
          try {{ if (port) await port.close(); }} catch (e) {{}}
          document.getElementById("usbState").textContent = "Disconnected";
          document.getElementById("discBtn").style.display = "none";
        }}

        detectCameras();
      </script>
    </body>
    </html>
    """
    components.html(html, height=235, scrolling=False)
