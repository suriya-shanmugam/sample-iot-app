import cv2
import logging
import numpy as np
import os
import time

from base_camera_process import BaseCameraProcess
from config import CONFIG
from modes import Mode, Direction
from flask import Flask, Response, jsonify, request, send_file, abort
import logging

logger = logging.getLogger(__name__)


class WebServer(BaseCameraProcess):
    def __init__(self, shutdown_event, shutdown_condition, status_pipe, **kwargs):
        super().__init__(shutdown_event, shutdown_condition, status_pipe, **kwargs)
        self.mode_value = self.kwargs.get('mode_value')
        self.servo_command_queue = self.kwargs.get('servo_command_queue')

    def initialize(self):
        self.app = Flask(__name__)
        # Suppress Flask's default logging to keep the console clean
        log = logging.getLogger('werkzeug')
        log.setLevel(logging.INFO)
        # Simple in-memory cache for clip metadata: {'value': ..., 'ts': epoch_seconds}
        self._clips_cache = None
        self._clips_cache_ts = 0
        self._clips_cache_ttl = CONFIG.get('CLIPS_CACHE_TTL', 5)

    def run(self):
        self.perform_initialization()

        def generate_frames():
            last_streamed_idx = -1
            while not self.shutdown_event.is_set():
                frame, idx = self.get_latest_frame(last_streamed_idx)
                if frame is None:
                    if self.shutdown_event.is_set():
                        print("WebServer: Shutdown signal received during streaming.")
                        break  # Shutdown signal received
                    else:
                        continue

                ret, buffer = cv2.imencode('.jpg', frame)
                if not ret: continue
                frame_bytes = buffer.tobytes()
                yield (b'--frame\r\n'
                        b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

                last_streamed_idx = idx

        @self.app.route('/')
        def index():
                        # UI: live feed, clips browser/player, and controls for mode/servo
                        return Response(f"""
                                <html>
                                    <head>
                                        <title>Improved Security Camera</title>
                                        <style>
                                            body {{ font-family: Arial, sans-serif; margin: 16px; }}
                                            #clips {{ margin-top: 16px; }}
                                            .clip-item {{ cursor: pointer; padding: 6px; border-bottom: 1px solid #eee; }}
                                            .controls {{ margin-top: 12px; display:flex; gap:8px; align-items:center }}
                                            .btn {{ padding:8px 12px; border-radius:4px; border:1px solid #ccc; background:#f8f8f8; cursor:pointer }}
                                            .btn.active {{ background:#dfeffd; border-color:#8fb3ff }}
                                        </style>
                                    </head>
                                    <body>
                                        <!--<h1>Live Feed (Ring Buffer)</h1>
                                        <img src="/video_feed" width="{CONFIG['FRAME_WIDTH']}" height="{CONFIG['FRAME_HEIGHT']}">-->

                                        <h2>Controls</h2>
                                        <div class="controls">
                                            <div>
                                                <strong>Mode:</strong>
                                                <button id="mode-manual" class="btn">Manual</button>
                                                <button id="mode-sentry" class="btn">Sentry</button>
                                            </div>
                                            <div style="margin-left:20px">
                                                <strong>Servo:</strong>
                                                <button id="move-left" class="btn">◀︎ Left</button>
                                                <button id="move-right" class="btn">Right ▶︎</button>
                                            </div>
                                            <div id="mode-status" style="margin-left:20px; color:#444"></div>
                                        </div>

                                        <h2>Recorded Clips</h2>
                                        <div id="clips">Loading...</div>

                                        <h3>Player</h3>
                                        <video id="player" width="{CONFIG['FRAME_WIDTH']}" height="{CONFIG['FRAME_HEIGHT']}" controls></video>

                                        <script>
                                            // Clips list
                                            async function loadClips() {{
                                                const res = await fetch('/clips');
                                                const data = await res.json();
                                                const container = document.getElementById('clips');
                                                container.innerHTML = '';
                                                if (!data.clips || data.clips.length === 0) {{
                                                    container.innerText = 'No clips found.';
                                                    return;
                                                }}
                                                data.clips.forEach(c => {{
                                                    const el = document.createElement('div');
                                                    el.className = 'clip-item';
                                                    el.innerText = `${{c.filename}} - ${{c.size || 'n/a'}} bytes - ${{c.duration_seconds ? c.duration_seconds.toFixed(1) + 's' : 'n/a'}}`;
                                                    el.onclick = () => playClip(c.filename);
                                                    container.appendChild(el);
                                                }});
                                            }}

                                            function playClip(name) {{
                                                const player = document.getElementById('player');
                                                player.src = `/clips/${{encodeURIComponent(name)}}`;
                                                player.play();
                                            }}

                                            // Mode + Servo controls
                                            async function fetchMode() {{
                                                try {{
                                                    const res = await fetch('/api/mode');
                                                    if (!res.ok) return null;
                                                    const j = await res.json();
                                                    return j.mode || null;
                                                }} catch(e) {{ return null; }}
                                            }}

                                            async function setMode(mode) {{
                                                try {{
                                                    const res = await fetch('/api/mode', {{ method: 'POST', headers: {{'Content-Type':'application/json'}}, body: JSON.stringify({{mode}}) }});
                                                    if (!res.ok) throw new Error('set failed');
                                                    const j = await res.json();
                                                    updateModeButtons(j.mode || mode);
                                                    return true;
                                                }} catch(e) {{ console.warn('setMode error', e); return false; }}
                                            }}

                                            async function sendServo(direction) {{
                                                try {{
                                                    const res = await fetch('/api/servo/move', {{ method: 'POST', headers: {{'Content-Type':'application/json'}}, body: JSON.stringify({{direction}}) }});
                                                    if (!res.ok) throw new Error('servo failed');
                                                    const j = await res.json();
                                                    console.log('servo response', j);
                                                    return true;
                                                }} catch(e) {{ console.warn('sendServo error', e); return false; }}
                                            }}

                                            function updateModeButtons(mode) {{
                                                const manual = document.getElementById('mode-manual');
                                                const sentry = document.getElementById('mode-sentry');
                                                manual.classList.remove('active'); sentry.classList.remove('active');
                                                if (mode === 'manual') manual.classList.add('active');
                                                if (mode === 'sentry') sentry.classList.add('active');
                                                const status = document.getElementById('mode-status');
                                                status.innerText = 'Mode: ' + (mode || 'unknown');
                                            }}

                                            // Wire buttons
                                            document.addEventListener('DOMContentLoaded', async () => {{
                                                document.getElementById('mode-manual').onclick = () => setMode('manual');
                                                document.getElementById('mode-sentry').onclick = () => setMode('sentry');
                                                document.getElementById('move-left').onclick = () => sendServo('left');
                                                document.getElementById('move-right').onclick = () => sendServo('right');

                                                // Initial load
                                                loadClips();
                                                const current = await fetchMode();
                                                updateModeButtons(current);

                                                // Poll mode every 5s to reflect external changes
                                                setInterval(async () => {{
                                                    const m = await fetchMode();
                                                    updateModeButtons(m);
                                                }}, 5000);

                                                // Poll clips every 10s
                                                setInterval(loadClips, 10000);
                                            }});
                                        </script>
                                    </body>
                                </html>""")

        @self.app.route('/video_feed')
        def video_feed():
            return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

        @self.app.route('/clips')
        def list_clips():
            now = time.time()
            # Return cached value if fresh
            if self._clips_cache is not None and (now - self._clips_cache_ts) < self._clips_cache_ttl:
                return jsonify({'clips': self._clips_cache})

            clips_dir = CONFIG.get('CLIPS_DIR', 'clips')
            try:
                files = [f for f in os.listdir(clips_dir) if os.path.isfile(os.path.join(clips_dir, f))]
            except Exception:
                files = []

            files = sorted(files)

            clips = []
            for fn in files:
                path = os.path.join(clips_dir, fn)
                try:
                    size = os.path.getsize(path)
                    mtime = os.path.getmtime(path)
                    # ISO timestamp
                    mtime_iso = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(mtime))
                except Exception:
                    size = None
                    mtime_iso = None

                duration = None
                # Try to get duration via OpenCV if available (best-effort)
                try:
                    import cv2
                    cap = cv2.VideoCapture(path)
                    if cap.isOpened():
                        fps = cap.get(cv2.CAP_PROP_FPS) or 0
                        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
                        if fps > 0 and frames > 0:
                            duration = float(frames) / float(fps)
                    cap.release()
                except Exception:
                    duration = None

                clips.append({
                    'filename': fn,
                    'size': size,
                    'modified': mtime_iso,
                    'duration_seconds': duration,
                })

            # Update cache
            self._clips_cache = clips
            self._clips_cache_ts = now
            return jsonify({'clips': clips})

        # Servo / mode API
        @self.app.route('/api/mode', methods=['GET'])
        def get_mode():
            mode_obj = self.mode_value
            if mode_obj is None:
                return jsonify({'error': 'mode not available'}), 500
            try:
                mode_val = int(mode_obj.value)
                mode_name = Mode(mode_val).name.lower()
            except Exception:
                return jsonify({'error': 'invalid mode value'}), 500
            return jsonify({'mode': mode_name})

        @self.app.route('/api/mode', methods=['POST'])
        def set_mode():
            data = request.get_json(silent=True) or {}
            mode = data.get('mode')
            if not isinstance(mode, str):
                return jsonify({'error': 'mode must be a string ("manual" or "sentry")'}), 400

            mode_lower = mode.lower()
            if mode_lower not in ('manual', 'sentry'):
                return jsonify({'error': 'invalid mode'}), 400

            try:
                mode_i = Mode[mode_lower.upper()].value
            except Exception:
                return jsonify({'error': 'invalid mode'}), 400

            mode_obj = self.mode_value
            if mode_obj is None:
                return jsonify({'error': 'mode not available'}), 500
            try:
                mode_obj.value = int(mode_i)
                logger.info("WebServer: Mode set to %s by %s", mode_lower, request.remote_addr)
            except Exception as e:
                return jsonify({'error': str(e)}), 500

            return jsonify({'mode': mode_lower})

        @self.app.route('/api/servo/move', methods=['POST'])
        def servo_move():
            if int(self.mode_value.value) != Mode.MANUAL.value:
                return jsonify({'error': f'servo control only allowed in manual mode'}), 400

            data = request.get_json(silent=True) or {}
            direction = data.get('direction')
            if direction is None:
                return jsonify({'error': 'direction required'}), 400
            try:
                # normalize
                if isinstance(direction, str):
                    direction = direction.lower()
                if direction not in (Direction.LEFT.value, Direction.RIGHT.value):
                    return jsonify({'error': 'invalid direction'}), 400
            except Exception:
                return jsonify({'error': 'invalid direction'}), 400

            q = self.servo_command_queue
            if q is None:
                return jsonify({'error': 'servo queue not available'}), 500

            try:
                q.put(direction)
                logger.info("WebServer: Enqueued servo command '%s' from %s", direction, request.remote_addr)
            except Exception as e:
                return jsonify({'error': str(e)}), 500

            return jsonify({'status': 'ok', 'command': direction})

        def safe_join_clips(filename):
            # Prevent directory traversal
            clips_dir = CONFIG.get('CLIPS_DIR', 'clips')
            clips_dir_abs = os.path.abspath(clips_dir)
            requested_abs = os.path.abspath(os.path.join(clips_dir, filename))
            if not requested_abs.startswith(clips_dir_abs + os.sep) and requested_abs != clips_dir_abs:
                return None
            if not os.path.exists(requested_abs) or not os.path.isfile(requested_abs):
                return None
            return requested_abs

        def file_chunk_generator(path, start, length, chunk_size=8192):
            with open(path, 'rb') as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    read_size = min(chunk_size, remaining)
                    chunk = f.read(read_size)
                    if not chunk:
                        break
                    yield chunk
                    remaining -= len(chunk)

        def full_file_generator(path, chunk_size=8192):
            with open(path, 'rb') as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    yield chunk

        @self.app.route('/clips/<path:filename>')
        def stream_clip(filename):
            filepath = safe_join_clips(filename)
            if filepath is None:
                return abort(404)

            size = os.path.getsize(filepath)
            range_header = request.headers.get('Range', None)
            if range_header:
                # Parse Range header
                byte1, byte2 = 0, None
                try:
                    parts = range_header.replace('bytes=', '').split('-')
                    if parts[0]:
                        byte1 = int(parts[0])
                    if parts[1]:
                        byte2 = int(parts[1])
                except Exception:
                    return abort(400)

                if byte2 is None or byte2 >= size:
                    byte2 = size - 1
                if byte1 >= size:
                    return abort(416)

                length = byte2 - byte1 + 1
                gen = file_chunk_generator(filepath, byte1, length)
                rv = Response(gen, 206, mimetype='video/mp4', direct_passthrough=True)
                rv.headers.add('Content-Range', f'bytes {byte1}-{byte2}/{size}')
                rv.headers.add('Accept-Ranges', 'bytes')
                rv.headers.add('Content-Length', str(length))
                return rv

            # No range: serve the full file with proper headers
            try:
                return send_file(filepath, mimetype='video/mp4', conditional=True)
            except Exception:
                # Fallback to generator if send_file fails for some reason
                return Response(full_file_generator(filepath), mimetype='video/mp4')
        
        # Start Flask in a thread
        import threading
        server_thread = threading.Thread(target=self.app.run, kwargs={'host': '0.0.0.0', 'port': CONFIG['MJPEG_PORT'], 'threaded': True})
        server_thread.start()

        print(f"Web Server: Ready. Open http://<your_ip>:{CONFIG['MJPEG_PORT']}")

        # Periodically check for shutdown_event
        while not self.shutdown_event.is_set():
            time.sleep(0.5)

        print("WebServer: Shutdown signal received. Exiting.")
        os._exit(0)  # Force exit the process