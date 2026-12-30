"""Run the local hardware test page with python -m focus.gimbal_test."""
import json
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import UUID

from .studio import Studio


def serve():
    address = "127.0.0.1:8766"
    studio = None
    with ExitStack() as stack:
        class Handler(BaseHTTPRequestHandler):
            def reply(self, body, mime, status=200):
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/operation/") and studio is not None:
                    try:
                        operation_id = str(UUID(self.path.removeprefix("/operation/")))
                        state = studio.call("get_operation", operation_id=operation_id)
                    except (ValueError, RuntimeError, TimeoutError) as error:
                        state = {"error": str(error)}
                    return self.reply(json.dumps(state).encode(), "application/json")
                pages = {"/": ("gimbal_test.html", "text/html; charset=utf-8"),
                         "/gimbal.js": ("gimbal.js", "text/javascript")}
                if self.path not in pages:
                    return self.send_error(404)
                filename, mime = pages[self.path]
                self.reply(Path(__file__).with_name(filename).read_bytes(), mime)

            def do_POST(self):
                nonlocal studio
                if (self.path != "/move" or self.headers.get("Host") != address
                        or self.headers.get("Origin") != "http://" + address):
                    return self.send_error(403)
                try:
                    action = self.rfile.read(min(32, int(self.headers["Content-Length"]))).decode()
                    direction, _, mode = action.partition(":")
                    if action != "stop" and (direction not in {"left", "right", "up", "down"}
                                              or mode not in {"step", "10", "20", "60"}):
                        return self.send_error(400)
                    if studio is None:
                        studio = stack.enter_context(Studio())
                    if action != "stop":
                        studio.ensure_manual()
                    if action == "stop":
                        result = studio.call("stop_move_gimbal")
                    elif mode == "step":
                        result = studio.call("move_gimbal", direction=direction, type="relative",
                                             angle=4, speed=20 if direction in ("left", "right") else 10, timeout=4000)
                    else:
                        result = studio.call("start_move_gimbal", direction=direction, speed=int(mode), time=-1)
                except Exception as error:
                    return self.reply(json.dumps({"error": str(error)}).encode(), "application/json", 502)
                # Another move (including a stop) can invalidate this ID. Read
                # it once before the server accepts the next movement request.
                if result.get("operation_id"):
                    try:
                        result = studio.call("get_operation", operation_id=result["operation_id"])
                    except (RuntimeError, TimeoutError) as error:
                        result["query_error"] = str(error)
                self.reply(json.dumps(result).encode(), "application/json")

        server = stack.enter_context(HTTPServer(("127.0.0.1", 8766), Handler))
        print("Gimbal test: http://" + address, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    serve()
