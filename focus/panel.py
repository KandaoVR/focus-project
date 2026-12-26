"""Local dashboard. Bound to this Mac, and closed to other web pages."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

import cv2

from .brain import MOVES
from .talk import COMMANDS

PAGE = Path(__file__).with_name("panel.html")
ALLOWED = {name for name, _ in COMMANDS} | set(MOVES) | {"focus", "spontaneous", "voice", "mic", "wake", "power", "character"}


def serve(stage, port=8765):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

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

        def do_GET(self):
            if not self.trusted():
                return self.reply(b"{}", code=403)
            path = self.path.split("?")[0]
            if path == "/":
                return self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")
            if path in {"/face", "/face.js"}:
                script = path.endswith(".js")
                return self.reply(PAGE.with_name("face.js" if script else "face.html").read_bytes(),
                                  "text/javascript" if script else "text/html; charset=utf-8")
            if path == "/state":
                return self.reply(json.dumps(stage.state()).encode())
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
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://localhost:{port}"
