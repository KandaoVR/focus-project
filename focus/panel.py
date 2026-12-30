"""Local dashboard. Bound to this Mac, and closed to other web pages."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

import cv2
import numpy as np

from .brain import MOVES
from .talk import COMMANDS

PAGE = Path(__file__).with_name("panel.html")
PREVIEW_INTERVAL = 1 / 30
ALLOWED = {name for name, _ in COMMANDS} | set(MOVES) | {"focus", "spontaneous", "voice", "mic", "wake", "power", "character", "gimbal"}


def serve(stage, port=8765):
    frame_lock = threading.Lock()
    empty_jpeg = cv2.imencode(".jpg", np.zeros((360, 640, 3), np.uint8))[1].tobytes()
    encoded_frame, preview_jpeg = None, empty_jpeg

    def latest_preview():
        nonlocal encoded_frame, preview_jpeg
        with frame_lock:
            app = stage.app
            frame = app.frame if app else None
            if frame is not encoded_frame:
                preview_jpeg = (empty_jpeg if frame is None else
                                cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])[1].tobytes())
                encoded_frame = frame
            return preview_jpeg

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def trusted(self):
            # Host stops DNS rebinding. Origin and Sec-Fetch-Site stop other sites.
            origin = self.headers.get("Origin")
            return (self.headers.get("Host") in hosts
                    and (origin is None or origin.removeprefix("http://") in hosts)
                    and self.headers.get("Sec-Fetch-Site", "none") in {"none", "same-origin"})

        def reply(self, body, kind="application/json", code=200):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def stream_preview(self):
            self.connection.settimeout(2)
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=focus")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            last, sent_at = None, 0
            while True:
                start = time.monotonic()
                jpeg = latest_preview()
                # Repeat an unchanged frame only as a heartbeat to detect closed tabs.
                if jpeg is not last or start - sent_at >= 2:
                    self.wfile.write(b"--focus\r\nContent-Type: image/jpeg\r\n"
                                     + f"Content-Length: {len(jpeg)}\r\n\r\n".encode() + jpeg + b"\r\n")
                    last, sent_at = jpeg, start
                time.sleep(max(0, PREVIEW_INTERVAL - (time.monotonic() - start)))

        def do_GET(self):
            if not self.trusted():
                return self.reply(b"{}", code=403)
            path = self.path.split("?")[0]
            if path == "/":
                return self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")
            if path == "/gimbal.js":
                return self.reply(PAGE.with_name("gimbal.js").read_bytes(), "text/javascript")
            if path in {"/face", "/face.js"}:
                script = path.endswith(".js")
                return self.reply(PAGE.with_name("face.js" if script else "face.html").read_bytes(),
                                  "text/javascript" if script else "text/html; charset=utf-8")
            if path == "/state":
                return self.reply(json.dumps(stage.state()).encode())
            if path == "/preview.mjpg":
                try:
                    return self.stream_preview()
                except (ConnectionError, TimeoutError):
                    return
            app = stage.app
            if path == "/frame.jpg":
                frame = app and app.frame
                if frame is None:
                    return self.reply(b"", "image/jpeg", 204)
                return self.reply(cv2.imencode(".jpg", frame)[1].tobytes(), "image/jpeg")
            if path == "/map.jpg":
                if app is None:
                    return self.reply(b"", "image/jpeg", 204)
                return self.reply(cv2.imencode(".jpg", app.map_picture())[1].tobytes(), "image/jpeg")
            self.reply(b"{}", code=404)

        def do_POST(self):
            if not self.trusted() or self.path not in {"/do", "/feedback"}:
                return self.reply(b"{}", code=403)
            try:
                size = min(int(self.headers.get("Content-Length", 0)), 16000)
                data = json.loads(self.rfile.read(size))
                app = stage.app
                if self.path == "/feedback":
                    action, note = data["action"], data.get("note", "")
                    if action not in {"start", "send", "cancel"} or not isinstance(note, str):
                        raise ValueError
                    if app:
                        app.events.put(("feedback", (action, note[:3000]), time.monotonic(), 0))
                    return self.reply(b"{}")
                name, arg = data["name"], data.get("arg")
                if name not in ALLOWED or not (arg is None or isinstance(arg, str) and 0 < len(arg) <= 20):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return self.reply(b"{}", code=400)
            if app:
                app.events.put(("panel", (name, arg), time.monotonic(), 0))
            elif name == "power" and arg == "on":
                stage.on.set()
            self.reply(b"{}")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    port = server.server_port
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://localhost:{port}"
