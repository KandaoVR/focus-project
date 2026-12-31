"""Local dashboard. Bound to this Mac, and closed to other web pages."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import time
import urllib.request

import cv2
import numpy as np

from . import config
from .brain import MOVES
from .basic_gestures import PANEL_ACTIONS
from .talk import COMMANDS

PAGE = Path(__file__).with_name("panel.html")
PREVIEW_INTERVAL = 1 / 30
ALLOWED = {name for name, _ in COMMANDS} | set(MOVES) | PANEL_ACTIONS | {"focus", "spontaneous", "voice", "mic", "wake", "power", "character", "gimbal", "show"}


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"       # on Windows that would let two copies share one port


def running(port):
    """Is a Focus already there? If so, it brings itself to the front."""
    url = f"http://localhost:{port}"
    try:
        with urllib.request.urlopen(url + "/state", timeout=2) as reply:
            state = json.load(reply)
        if not {"boot", "power"} <= set(state):
            return False
        urllib.request.urlopen(url + "/do", b'{"name": "show"}', timeout=2).close()
        return True
    except (OSError, ValueError, TypeError):
        return False


def only(stage, port=8765):
    """The panel's address, or None when another Focus is running. There is one camera, so there is one app."""
    for at in range(port, port + 5):            # past a port some other program holds
        try:
            return serve(stage, at)
        except OSError:
            if running(at):
                print(f"Focus is already running · http://localhost:{at}", flush=True)
                return None
    raise SystemExit(f"Ports {port} to {port + 4} are all taken by other programs. Close one and try again.")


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
            if path == "/config":
                return self.reply(json.dumps(config.public()).encode())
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
            if not self.trusted() or self.path not in {"/do", "/feedback", "/config"}:
                return self.reply(b"{}", code=403)
            try:
                size = min(int(self.headers.get("Content-Length", 0)), 16000)
                data = json.loads(self.rfile.read(size))
                app = stage.app
                if self.path == "/config":
                    try:
                        told = config.save(data)
                    except ValueError as error:
                        return self.reply(json.dumps(dict(error=str(error))).encode(), code=400)
                    if app and not app.ears:
                        told += " Turn it off and on again to give it a voice."
                    return self.reply(json.dumps(dict(told=told)).encode())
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
            if name == "show":
                stage.show()
            elif name == "power" and arg == "on":
                stage.on.set()
            else:
                if name == "power":
                    stage.on.clear()        # before reading app: one that is just starting sees this
                    app = stage.app
                if app:
                    app.events.put(("panel", (name, arg), time.monotonic(), 0))
            self.reply(b"{}")

    server = Server(("127.0.0.1", port), Handler)
    port = server.server_port
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://localhost:{port}"
