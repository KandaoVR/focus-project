"""Small stdio adapter for the bundled Studio server, one request in flight."""
import base64
import json
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from contextlib import contextmanager

import cv2
import numpy as np

SERVER = "/Applications/Kandao Focus Studio.app/Contents/MacOS/focusstudio-mcp-server"
if os.name == "nt":
    SERVER = str(Path(__file__).resolve().parents[1] / "FocusStudio" / "focusstudio-mcp-server.exe")


MEETING = Path(__file__).resolve().parent.parent / ".local" / "meeting"


def check(status, *, direct=False):
    if MEETING.exists():
        raise RuntimeError("Meeting mode enabled")
    if (not status["device_connected"] or status["privacy_mode_active"] is not False
            or status["is_upgrading"] or status["is_recording"]
            or status["virtual_camera_enabled"]
            or (not status["preview_enabled"] and not direct)
            or status["current_mode"] not in {"manual", "ai_tracking"}):
        raise RuntimeError("Stand down. Check meeting, privacy, preview and Studio mode.")


class Studio:
    device = None

    def __init__(self):
        mode = os.getenv("FOCUS_CAPTURE", "snapshot").lower()
        if mode not in {"direct", "snapshot"}:
            raise RuntimeError("FOCUS_CAPTURE must be direct or snapshot")
        if mode == "direct" and os.name != "nt":
            raise RuntimeError("Direct camera capture is currently supported on Windows only")
        self.direct_capture = mode == "direct"
        self.capture = None
        self._restore_preview = False

    def __enter__(self):
        self.proc = subprocess.Popen([os.getenv("FOCUS_SERVER", SERVER)], stdin=-1,
                                     stdout=-1, stderr=-3, text=True, encoding="utf-8",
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

    @staticmethod
    def _camera_index():
        index = os.getenv("FOCUS_CAMERA_INDEX")
        if index:
            if not index.isascii() or not index.isdecimal():
                raise RuntimeError("FOCUS_CAMERA_INDEX must be a non-negative integer")
            return int(index)
        name = os.getenv("FOCUS_CAMERA_NAME", "Kandao Focus Camera")
        # Enumerate in DirectShow order, not the order of Windows PnP devices.
        try:
            result = subprocess.run(["ffmpeg", "-hide_banner", "-list_devices", "true",
                                     "-f", "dshow", "-i", "dummy"], capture_output=True,
                                    encoding="utf-8", errors="replace", timeout=5)
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError("Set FOCUS_CAMERA_INDEX or put FFmpeg on PATH for camera detection") from error
        cameras = re.findall(r'^\[.*?\]\s+"([^"\r\n]+)" \(video\)\s*$', result.stderr, re.MULTILINE)
        matches = [i for i, camera in enumerate(cameras) if camera.casefold() == name.casefold()]
        if len(matches) != 1:
            raise RuntimeError(f"Could not uniquely identify {name!r}; set FOCUS_CAMERA_INDEX")
        return matches[0]

    def _open_capture(self):
        status = self.guard()
        index = self._camera_index()
        try:
            if status["preview_enabled"]:
                self._restore_preview = True
                self._set_preview(False)
            self.capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            if not self.capture.isOpened():
                raise RuntimeError(f"Could not open DirectShow camera index {index}")
            self.capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            self.capture.set(cv2.CAP_PROP_FPS, 30)
            print(f"Direct camera capture: index {index}, "
                  f"{self.capture.get(cv2.CAP_PROP_FPS):g} fps requested/negotiated", flush=True)
        except BaseException:
            self.pause_capture()
            raise

    def _set_preview(self, enabled):
        try:
            self.raw("set_preview", enabled=enabled)
        except TimeoutError as error:
            # Studio can apply a preview change before its MCP reply arrives.
            try:
                status = self.call("get_device_status")
            except (TimeoutError, RuntimeError) as status_error:
                raise error from status_error
            if status["preview_enabled"] != enabled:
                raise error

    def pause_capture(self):
        if self.capture is not None:
            self.capture.release()
            self.capture = None
        if self._restore_preview:
            try:
                self._set_preview(True)
                self._restore_preview = False
            except Exception as error:
                print(f"Could not restore Studio preview: {error}", flush=True)

    def read(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def close(self):
        self.pause_capture()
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

    def rpc(self, method, params, timeout=5):
        self.seq += 1
        self.send(dict(id=self.seq, method=method, params=params))
        deadline = time.monotonic() + timeout
        while True:
            try:
                line = self.lines.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                if method == "initialize":
                    raise TimeoutError(f"Studio MCP did not initialize within {timeout}s. Check that "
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
        attempts = 3 if name == "capture_snapshot" else 1
        timeout = {"capture_snapshot": 10, "set_preview": 15}.get(name, 5)
        for attempt in range(attempts):
            try:
                data = self.rpc("tools/call", dict(name=name, arguments=args), timeout=timeout)
            except TimeoutError as error:
                raise TimeoutError(f"Studio {name} did not respond within {timeout}s") from error
            if not data.get("isError"):
                return data
            if attempt + 1 < attempts:
                time.sleep(.25)
        detail = data.get("structuredContent") or data.get("content", [{}])[0].get("text", "")
        raise RuntimeError(f"Studio rejected {name}: {detail}")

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

    def ensure_manual(self):
        status = self.call("get_device_status")
        check(status, direct=True)
        if status["current_mode"] == "manual":
            return
        temporary = self.direct_capture and not status["preview_enabled"]
        if not status["preview_enabled"]:
            if self.capture is not None:
                self.pause_capture()
            self._set_preview(True)
        try:
            self.command("set_control_mode", mode="manual")
        finally:
            if temporary:
                self._set_preview(False)

    def guard(self):
        status = self.call("get_device_status")
        check(status, direct=self.direct_capture)
        if status["current_mode"] != "manual" or status["device_id"] != self.device:
            raise RuntimeError("Control changed during take")
        return status

    @contextmanager
    def preview_for_zoom(self):
        """Temporarily hand the camera to Studio for a direct-mode lens change."""
        self.guard()
        self.pause_capture()
        restore_off = not self.guard()["preview_enabled"]
        try:
            if restore_off:
                self._set_preview(True)
            yield
        finally:
            if restore_off:
                self._set_preview(False)

    @contextmanager
    def panel_stream(self):
        """Own the selected video source for one panel on/off cycle."""
        if self.direct_capture:
            try:
                yield
            finally:
                self.pause_capture()
            return
        status = self.call("get_device_status")
        check(status, direct=True)  # preview may be off before opening the stream
        self.device = status["device_id"]
        if not self.device:
            raise RuntimeError("No camera ID")
        try:
            if not status["preview_enabled"]:
                self._set_preview(True)
            yield
        finally:
            self._set_preview(False)

    @contextmanager
    def take(self):
        status = self.call("get_device_status")
        check(status, direct=self.direct_capture)
        self.device = status["device_id"]
        if not self.device:
            raise RuntimeError("No camera ID")
        before = self.call("get_camera_settings")
        tracking = before.get("ai_tracking")
        restore_tracking = isinstance(tracking, dict) and tracking.get("enabled") is True
        if status["current_mode"] == "ai_tracking" and not restore_tracking:
            raise RuntimeError("Tracking settings unavailable. Switch Focus Studio to manual mode and retry.")
        temporary_preview = self.direct_capture and restore_tracking and not status["preview_enabled"]
        try:
            if temporary_preview:
                # Studio requires preview for mode changes, even when frames come from USB.
                self._set_preview(True)
            with self._manual_take(tracking if restore_tracking else None):
                yield self
        finally:
            if temporary_preview:
                try:
                    self._set_preview(False)
                except (RuntimeError, TimeoutError) as error:
                    print(f"Could not restore Studio preview: {error}", flush=True)
        after = self.call("get_camera_settings")
        keys = ("ai_tracking", "control_mode", "preview_enabled", "zoom_level",
                "resolution", "fps", "virtual_camera_enabled")
        changed = [key for key in keys if before.get(key) != after.get(key)]
        print("Studio settings changed: " + ", ".join(changed) if changed else "Settings unchanged: True")

    @contextmanager
    def _manual_take(self, tracking):
        try:
            if tracking is not None:
                self.command("set_control_mode", mode="manual")
            self.guard()
            yield self
        finally:
            self.pause_capture()
            # Hand control back only while this camera is still in manual mode.
            now = self.call("get_device_status")
            if (now["current_mode"] == "manual" and now["device_connected"]
                    and now["privacy_mode_active"] is False and now["device_id"] == self.device):
                try:
                    self.command("stop_move_gimbal")
                except Exception as error:
                    print(f"Cleanup warning: stop_move_gimbal failed: {error}", flush=True)
                finally:
                    if tracking is not None:
                        try:
                            self.command("set_ai_tracking", enabled=True,
                                         **{key: tracking[key] for key in ("framing", "speed") if tracking.get(key) is not None})
                        except Exception as error:
                            print(f"Cleanup warning: set_ai_tracking failed: {error}", flush=True)

    def frame(self):
        if self.direct_capture:
            if self.capture is None:
                self._open_capture()
            ok, frame = self.capture.read()
            if not ok or frame is None:
                raise RuntimeError("Direct camera did not return a frame")
            return frame
        self.guard()
        data = self.rpc("tools/call", dict(name="capture_snapshot",
                                            arguments=dict(return_image=True, save_to_disk=False)), timeout=10)
        if data.get("isError"):
            raise RuntimeError("Studio rejected capture_snapshot")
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
