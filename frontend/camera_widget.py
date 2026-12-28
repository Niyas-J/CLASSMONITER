"""Reusable Live Camera & Student Presence Training Component for Streamlit."""

import os
import streamlit.components.v1 as components


def render_live_camera_component(classroom_code: str, mode: str) -> None:
    """Embed live webcam stream + COCO-SSD person detection + Python ML training controls."""
    backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    # Browser on user's machine should use localhost if backend_url uses 0.0.0.0
    browser_api = backend_url.replace("0.0.0.0", "127.0.0.1")

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <script src="https://cdn.jsdelivr.net/npm/@tensorflow/tfjs@4.20.0/dist/tf.min.js"></script>
      <script src="https://cdn.jsdelivr.net/npm/@tensorflow-models/coco-ssd@2.2.3/dist/coco-ssd.min.js"></script>
      <style>
        body {{
          margin: 0;
          font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
          background: #FFFFFF;
          color: #111827;
        }}
        .cam-wrap {{
          border: 1px solid #E2E8F0;
          border-radius: 12px;
          padding: 14px;
          background: #FFFFFF;
        }}
        .cam-grid {{
          display: grid;
          grid-template-columns: 1.2fr 1fr;
          gap: 14px;
          align-items: start;
        }}
        .video-box {{
          position: relative;
          background: #0F172A;
          border-radius: 10px;
          overflow: hidden;
          min-height: 260px;
          display: flex;
          align-items: center;
          justify-content: center;
        }}
        video, canvas {{
          width: 100%;
          max-height: 300px;
          object-fit: cover;
          display: block;
        }}
        canvas {{
          position: absolute;
          top: 0;
          left: 0;
          pointer-events: none;
        }}
        .btn-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0; }}
        .btn {{
          padding: 8px 12px;
          border-radius: 8px;
          border: 1px solid #E2E8F0;
          background: #FFFFFF;
          color: #111827;
          font-size: 13px;
          font-weight: 500;
          cursor: pointer;
        }}
        .btn:hover {{ background: #F8FAFC; }}
        .btn-primary {{ background: #2563EB; border-color: #2563EB; color: #FFFFFF; }}
        .btn-green {{ background: #16A34A; border-color: #16A34A; color: #FFFFFF; }}
        .btn-amber {{ background: #D97706; border-color: #D97706; color: #FFFFFF; }}
        .status-box {{
          background: #F7F8FA;
          border: 1px solid #E2E8F0;
          border-radius: 10px;
          padding: 12px;
          font-size: 13px;
          line-height: 1.5;
        }}
        .big-badge {{
          display: inline-block;
          padding: 4px 10px;
          border-radius: 999px;
          font-size: 12px;
          font-weight: 700;
          margin-bottom: 6px;
        }}
        .b-green {{ background: #DCFCE7; color: #16A34A; }}
        .b-amber {{ background: #FEF3C7; color: #D97706; }}
        .b-slate {{ background: #F1F5F9; color: #64748B; }}
      </style>
    </head>
    <body>
      <div class="cam-wrap">
        <div class="cam-grid">
          <div class="video-box">
            <video id="camVideo" autoplay playsinline muted></video>
            <canvas id="camOverlay"></canvas>
          </div>
          <div>
            <div class="status-box" id="camStatus">
              <span class="big-badge b-slate" id="presencePill">CAMERA OFF</span><br/>
              <div id="statusText">Click <b>Start Live Camera</b> to begin.</div>
              <div id="trainText" style="margin-top:6px;color:#64748B;">Loading training status...</div>
            </div>

            <div class="btn-row">
              <button class="btn btn-primary" onclick="startCamera()">Start Live Camera</button>
              <button class="btn btn-green" id="autoBtn" onclick="toggleAutoMonitor()">Auto-Monitor + Text Teacher: OFF</button>
              <button class="btn" onclick="detectAndNotifyNow()">Check Now &amp; Text Teacher</button>
            </div>

            <div style="font-size:12px;font-weight:600;color:#64748B;margin-top:8px;">
              Train Custom Classroom Model (Capture &amp; Train)
            </div>
            <div class="btn-row">
              <button class="btn" onclick="saveSample('EMPTY')">1. Save Empty Room</button>
              <button class="btn btn-amber" onclick="saveSample('STUDENTS_PRESENT')">2. Save Students Present</button>
              <button class="btn btn-primary" onclick="trainModel()">3. Train Camera AI</button>
            </div>
          </div>
        </div>
      </div>

      <script>
        const API = "{browser_api}";
        const ROOM = "{classroom_code}";
        const MODE = "{mode}";

        let stream = null;
        let cocoModel = null;
        let autoTimer = null;
        let autoOn = false;

        async function loadTrainStatus() {{
          try {{
            const r = await fetch(`${{API}}/api/v1/camera/status?classroom_code=${{ROOM}}`);
            const d = await r.json();
            document.getElementById("trainText").innerHTML =
              `Training Samples — Empty: <b>${{d.empty_samples}}</b> · Students Present: <b>${{d.present_samples}}</b> · ` +
              (d.trained ? `<span style="color:#16A34A;"><b>Model Trained</b> (${{Math.round((d.train_accuracy||1)*100)}}% acc)</span>` : `<span>Not trained yet</span>`);
          }} catch (e) {{
            document.getElementById("trainText").textContent = "Backend unreachable at " + API;
          }}
        }}

        async function startCamera() {{
          try {{
            stream = await navigator.mediaDevices.getUserMedia({{ video: {{ facingMode: "user" }}, audio: false }});
            const v = document.getElementById("camVideo");
            v.srcObject = stream;
            document.getElementById("presencePill").className = "big-badge b-green";
            document.getElementById("presencePill").textContent = "CAMERA LIVE";
            document.getElementById("statusText").textContent = "Loading person detection model...";
            if (!cocoModel && window.cocoSsd) {{
              cocoModel = await cocoSsd.load();
            }}
            document.getElementById("statusText").textContent = "Live camera ready! Click Auto-Monitor or Train.";
          }} catch (e) {{
            document.getElementById("statusText").textContent = "Camera access denied or unavailable: " + e.message;
          }}
        }}

        function captureFrameBase64() {{
          const v = document.getElementById("camVideo");
          if (!v.videoWidth) return null;
          const c = document.createElement("canvas");
          c.width = 320;
          c.height = 240;
          c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
          return c.toDataURL("image/jpeg", 0.75);
        }}

        async function countPersonsLive() {{
          const v = document.getElementById("camVideo");
          const overlay = document.getElementById("camOverlay");
          if (!v.videoWidth || !cocoModel) return null;
          overlay.width = v.videoWidth;
          overlay.height = v.videoHeight;
          const ctx = overlay.getContext("2d");
          ctx.clearRect(0, 0, overlay.width, overlay.height);

          const preds = await cocoModel.detect(v);
          const people = preds.filter(p => p.class === "person" && p.score >= 0.45);
          ctx.strokeStyle = "#16A34A";
          ctx.lineWidth = 3;
          ctx.font = "bold 16px Inter, sans-serif";
          people.forEach(p => {{
            const [x, y, w, h] = p.bbox;
            ctx.strokeRect(x, y, w, h);
            ctx.fillStyle = "#16A34A";
            ctx.fillText(`Student (${{Math.round(p.score*100)}}%)`, x + 4, Math.max(18, y - 6));
          }});
          return people.length;
        }}

        async function saveSample(label) {{
          const b64 = captureFrameBase64();
          if (!b64) return alert("Start the live camera first!");
          const r = await fetch(`${{API}}/api/v1/camera/sample`, {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ classroom_code: ROOM, label, image_base64: b64 }})
          }});
          await r.json();
          await loadTrainStatus();
        }}

        async function trainModel() {{
          const r = await fetch(`${{API}}/api/v1/camera/train?classroom_code=${{ROOM}}`, {{ method: "POST" }});
          const d = await r.json();
          if (d.trained) {{
            document.getElementById("statusText").innerHTML = `<b>Camera AI trained!</b> Accuracy: ${{(d.train_accuracy*100).toFixed(0)}}%`;
          }} else {{
            alert(d.message || "Need more training frames.");
          }}
          await loadTrainStatus();
        }}

        async function detectAndNotifyNow() {{
          const b64 = captureFrameBase64();
          if (!b64) return;
          const persons = await countPersonsLive();
          const r = await fetch(`${{API}}/api/v1/camera/detect`, {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{
              classroom_code: ROOM,
              mode: MODE,
              image_base64: b64,
              persons_detected: persons,
              send_alert: true
            }})
          }});
          const d = await r.json();
          const pill = document.getElementById("presencePill");
          if (d.students_present) {{
            pill.className = "big-badge b-green";
            pill.textContent = `STUDENTS PRESENT (Count: ${{persons ?? "AI"}})`;
          }} else {{
            pill.className = "big-badge b-amber";
            pill.textContent = "NO STUDENTS (Count: 0)";
          }}
          let noteHtml = `Detector: <b>${{d.model_used}}</b> · Count: <b>${{d.students_present ? (persons ?? "Present") : 0}}</b> · Occupancy: <b>${{d.occupancy_status}}</b>`;
          if (d.teacher_notification) {{
            noteHtml += `<br/>Teacher Text (${{d.teacher_notification.event_type}}): <b>${{d.teacher_notification.status}}</b> — ${{d.teacher_notification.detail || ""}}`;
          }}
          document.getElementById("statusText").innerHTML = noteHtml;
        }}

        function toggleAutoMonitor() {{
          if (!stream) return alert("Click 'Start Live Camera' first!");
          autoOn = !autoOn;
          const btn = document.getElementById("autoBtn");
          if (autoOn) {{
            btn.textContent = "Auto-Monitor (5s) + Text Teacher: ON";
            detectAndNotifyNow();
            autoTimer = setInterval(detectAndNotifyNow, 5000);
          }} else {{
            btn.textContent = "Auto-Monitor (5s) + Text Teacher: OFF";
            clearInterval(autoTimer);
          }}
        }}

        loadTrainStatus();
      </script>
    </body>
    </html>
    """
    components.html(html, height=390, scrolling=False)
