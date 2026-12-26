"""Small stdio adapter for the bundled Studio server, one request in flight."""
import base64
import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from contextlib import contextmanager

import cv2
import numpy as np

SERVER = "/Applications/Kandao Focus Studio.app/Contents/MacOS/focusstudio-mcp-server"


MEETING = Path(__file__).resolve().parent.parent / ".local" / "meeting"


def check(status):
    if MEETING.exists():
        raise RuntimeError("Meeting mode enabled")
    wrong = [text for text, bad in (
        ("camera disconnected", not status["device_connected"]), ("privacy mode", status["privacy_mode_active"] is not False),
        ("firmware upgrade", status["is_upgrading"]), ("recording", status["is_recording"]),
        ("virtual camera on", status["virtual_camera_enabled"]), ("preview off", not status["preview_enabled"]),
        (f"mode {status['current_mode']}", status["current_mode"] not in {"manual", "ai_tracking"})) if bad]
    if wrong:
        raise RuntimeError(f"Stand down: {', '.join(wrong)}. Check Focus Studio.")


class Studio:
    device = None

    def __enter__(self):
        self.proc = subprocess.Popen([os.getenv("FOCUS_SERVER", SERVER)], stdin=-1,
                                     stdout=-1, stderr=-3, text=True,
                                     env={k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "USER", "LANG") if k in os.environ})
        self.lines = queue.Queue()
        self.seq = 0
        threading.Thread(target=self.read, daemon=True).start()
        try:
            self.info = self.rpc("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                                    clientInfo=dict(name="Project Focus", version="0.1")))
            self.send({"method": "notifications/initialized"})
            return self
        except BaseException:
            self.close()
            raise

    def read(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()

    def __exit__(self, *exc):
        self.close()

    def send(self, payload):
        print(json.dumps({"jsonrpc": "2.0", **payload}), file=self.proc.stdin, flush=True)

    def rpc(self, method, params):
        self.seq += 1
        self.send(dict(id=self.seq, method=method, params=params))
        deadline = time.monotonic() + 5
        while True:
            try:
                line = self.lines.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                if method == "initialize":
                    raise TimeoutError("Studio MCP did not initialize within 5s. Check that "
                                       "Focus Studio opens and macOS has no pending launch alert.") from None
                raise TimeoutError(method) from None
            if not line:
                raise RuntimeError("Studio server closed")
            data = json.loads(line)
            if data.get("id") == self.seq:
                if "error" in data:
                    raise RuntimeError(f"{method} failed: {data['error']['code']}")
                return data["result"]

    def raw(self, name, **args):
        if self.device:
            args["device_id"] = self.device
        data = self.rpc("tools/call", dict(name=name, arguments=args))
        if data.get("isError"):
            raise RuntimeError(f"Studio rejected {name}")
        return data

    def call(self, name, **args):
        result = self.raw(name, **args)
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])

    def command(self, name, **args):
        op = self.call(name, **args)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = self.call("get_operation", operation_id=op["operation_id"])
            if state["status"] == "succeeded":
                return state  # settled can stay false forever
            if state["status"] not in {"pending", "running"}:
                raise RuntimeError(f"{name}: {state['status']}")
            time.sleep(.04)
        raise TimeoutError(name)

    def motor_running(self):
        if not hasattr(self, "_has_motor_status"):
            tools = self.rpc("tools/list", {})["tools"]
            self._has_motor_status = any(tool["name"] == "get_gimbal_status" for tool in tools)
        if self._has_motor_status:
            return self.call("get_gimbal_status")["running"]
        return None

    def guard(self):
        status = self.call("get_device_status")
        check(status)
        if status["current_mode"] != "manual" or status["device_id"] != self.device:
            raise RuntimeError("Control changed during take")

    @contextmanager
    def take(self):
        status = self.call("get_device_status")
        check(status)
        self.device = status["device_id"]
        if not self.device:
            raise RuntimeError("No camera ID")
        before = self.call("get_camera_settings")
        tracking = before["ai_tracking"] or {"enabled": False}   # Studio can report null
        self.tracking = tracking["enabled"]
        try:
            if tracking["enabled"]:
                self.command("set_control_mode", mode="manual")
            self.guard()
            yield self
        finally:
            # Hand control back only while this camera is still in manual mode.
            now = self.call("get_device_status")
            if now["current_mode"] == "manual" and now["device_connected"] and now["privacy_mode_active"] is False:
                try:
                    self.command("stop_move_gimbal")
                finally:
                    if self.tracking:           # the app may have decided against it
                        try:
                            self.command("set_ai_tracking", **{k: v for k, v in tracking.items() if v is not None})   # it reports null and refuses it
                        except (RuntimeError, TimeoutError) as error:   # must not hide why we stopped
                            print(f"Could not switch Studio's own tracking back on: {error}")
            after = self.call("get_camera_settings")
            keys = ("ai_tracking", "control_mode", "preview_enabled", "zoom_level",
                    "resolution", "fps", "virtual_camera_enabled")
            print("Settings unchanged:", all(before[k] == after[k] for k in keys))

    def frame(self):
        self.guard()
        data = self.raw("capture_snapshot", return_image=True, save_to_disk=False)
        image = next(item["data"] for item in data["content"] if item["type"] == "image")
        frame = cv2.imdecode(np.frombuffer(base64.b64decode(image), np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise RuntimeError("Empty camera frame")
        return frame

    def pan(self, degrees, speed):
        return self.move(0, degrees, speed)

    def move(self, axis, degrees, speed):
        if not 0 < abs(degrees) <= 12 or not 1 <= speed <= 50:
            raise ValueError("Outside demo envelope")
        self.guard()
        direction = (("left","right"), ("up","down"))[axis][int(degrees > 0)]
        return self.command("move_gimbal", direction=direction,
                            angle=abs(degrees), type="relative", speed=speed, timeout=2500)
