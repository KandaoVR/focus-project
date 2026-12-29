"""Small Tkinter GUI for controlling a Focus Studio camera through MCP."""

from __future__ import annotations

import json
import queue
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any


SERVER = Path(__file__).resolve().parent / "FocusStudio" / "focusstudio-mcp-server.exe"


class McpClient:
    def __init__(self) -> None:
        self.process = subprocess.Popen(
            [str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
        )
        self.request_id = 0
        self.lock = threading.Lock()
        self.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "focusstudio-gimbal-controller", "version": "1.0"},
        })
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.process.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self.process.poll() is not None:
                raise RuntimeError("MCP server is not running")
            self.request_id += 1
            request_id = self.request_id
            assert self.process.stdin is not None and self.process.stdout is not None
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}) + "\n")
            self.process.stdin.flush()
            while True:
                line = self.process.stdout.readline()
                if not line:
                    raise RuntimeError("MCP server closed its output")
                try:
                    response = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if response.get("id") == request_id:
                    if "error" in response:
                        raise RuntimeError(str(response["error"]))
                    return response.get("result", {})

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            details = result.get("content", [{"text": "MCP tool error"}])
            raise RuntimeError(details[0].get("text", "MCP tool error"))
        return result

    def close(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()


class GimbalController:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Focus Studio 云台控制")
        self.root.resizable(False, False)
        self.client: McpClient | None = None
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.busy = False
        self.status_poll_inflight = False
        self.active_operation_id: str | None = None

        self.device_id = tk.StringVar()
        self.angle = tk.StringVar(value="20")
        self.speed = tk.StringVar(value="60")
        self.angle_type = tk.StringVar(value="相对")
        self.status = tk.StringVar(value="正在连接 MCP…")

        panel = ttk.Frame(root, padding=16)
        panel.grid()
        ttk.Label(panel, text="设备 ID").grid(row=0, column=0, sticky="w")
        ttk.Entry(panel, textvariable=self.device_id, width=25).grid(row=0, column=1, columnspan=3, sticky="ew", padx=(8, 0))
        ttk.Label(panel, text="角度（°）").grid(row=1, column=0, sticky="w", pady=(10, 0))
        ttk.Spinbox(panel, from_=0, to=270, textvariable=self.angle, width=8).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(10, 0))
        ttk.Label(panel, text="速度 1–100").grid(row=1, column=2, sticky="e", padx=(14, 0), pady=(10, 0))
        ttk.Spinbox(panel, from_=1, to=100, textvariable=self.speed, width=8).grid(row=1, column=3, sticky="e", padx=(8, 0), pady=(10, 0))

        self.buttons: list[ttk.Button] = []
        ttk.Combobox(panel, textvariable=self.angle_type, values=("相对", "绝对"),
                     state="readonly", width=8).grid(row=2, column=0, sticky="w")
        ttk.Label(panel, text="上下 ≤ 180° · 左右 ≤ 270°").grid(row=2, column=2, columnspan=2)
        self._button(panel, "↑ 上", 2, 1, lambda: self.move("up"))
        self._button(panel, "← 左", 3, 0, lambda: self.move("left"))
        self._button(panel, "■ 停止", 3, 1, self.stop_move)
        self._button(panel, "→ 右", 3, 2, lambda: self.move("right"))
        self._button(panel, "↓ 下", 4, 1, lambda: self.move("down"))
        ttk.Separator(panel).grid(row=5, column=0, columnspan=4, sticky="ew", pady=12)
        self._button(panel, "持续向上", 6, 0, lambda: self.start_move("up"))
        self._button(panel, "持续向下", 6, 1, lambda: self.start_move("down"))
        self._button(panel, "持续向左", 6, 2, lambda: self.start_move("left"))
        self._button(panel, "持续向右", 6, 3, lambda: self.start_move("right"))
        self._button(panel, "停止移动", 7, 0, self.stop_move, columnspan=4)
        ttk.Label(panel, textvariable=self.status, wraplength=360).grid(row=8, column=0, columnspan=4, sticky="w", pady=(12, 0))
        self.device_status = tk.StringVar(value="操作状态：暂无")
        ttk.Label(panel, textvariable=self.device_status, anchor="e", justify="right", wraplength=360).grid(
            row=9, column=0, columnspan=4, sticky="e", pady=(8, 0)
        )

        self.root.after(20, self.poll_events)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self.connect, daemon=True).start()

    def _button(self, parent: ttk.Frame, label: str, row: int, column: int, command: Any, columnspan: int = 1) -> None:
        button = ttk.Button(parent, text=label, command=command)
        button.grid(row=row, column=column, columnspan=columnspan, sticky="ew", padx=3, pady=3)
        self.buttons.append(button)

    def connect(self) -> None:
        try:
            if not SERVER.is_file():
                raise RuntimeError(f"找不到 MCP 服务端：{SERVER}")
            self.client = McpClient()
            self.events.put(("connected", "MCP 已连接。可填写设备 ID 后控制云台。"))
        except Exception as error:
            self.events.put(("error", f"MCP 连接失败：{error}"))

    def invoke(self, tool: str, arguments: dict[str, Any], success: str) -> None:
        if self.busy:
            return
        if self.client is None:
            messagebox.showerror("MCP 未连接", "MCP 服务尚未连接成功。")
            return
        if self.device_id.get().strip():
            arguments["device_id"] = self.device_id.get().strip()
        self.busy = True
        for button in self.buttons:
            button.state(["disabled"])
        self.status.set("正在发送指令…")

        def run() -> None:
            try:
                result = self.client.call_tool(tool, arguments)
                content = result.get("content", [])
                payload = json.loads(content[0].get("text", "{}")) if content else {}
                if payload.get("operation_id"):
                    self.events.put(("operation", payload["operation_id"]))
                self.events.put(("done", success))
            except Exception as error:
                self.events.put(("error", f"操作失败：{error}"))

        threading.Thread(target=run, daemon=True).start()

    def read_speed(self) -> int | None:
        try:
            speed = int(self.speed.get())
            if 1 <= speed <= 100:
                return speed
        except ValueError:
            pass
        self.status.set("速度必须是 1 到 100 之间的整数。")
        return None

    def move(self, direction: str) -> None:
        speed = self.read_speed()
        if speed is None:
            return
        limit = 180 if direction in ("up", "down") else 270
        try:
            angle = float(self.angle.get())
            if not 0 < angle <= limit:
                raise ValueError
        except ValueError:
            self.status.set(f"该方向角度必须大于 0° 且不超过 {limit}°。")
            return
        mode = "relative" if self.angle_type.get() == "相对" else "absolute"
        self.invoke(
            "move_gimbal",
            {"type": mode, "direction": direction, "angle": angle, "speed": speed},
            f"已发送：{direction} · {self.angle_type.get()} {angle}° · speed={speed}",
        )

    def start_move(self, direction: str) -> None:
        speed = self.read_speed()
        if speed is not None:
            self.invoke("start_move_gimbal", {"direction": direction, "speed": speed},
                        f"已发送：持续移动 {direction} · speed={speed}")

    def stop_move(self) -> None:
        self.invoke("stop_move_gimbal", {}, "已发送停止移动指令。")

    def poll_events(self) -> None:
        try:
            while True:
                kind, message = self.events.get_nowait()
                if kind == "status":
                    self.device_status.set(message)
                elif kind == "operation":
                    self.active_operation_id = message
                    self.device_status.set("操作状态：等待查询")
                elif kind == "operation_complete":
                    self.active_operation_id = None
                else:
                    self.status.set(message)
                if kind in {"done", "error"}:
                    self.busy = False
                    for button in self.buttons:
                        button.state(["!disabled"])
        except queue.Empty:
            pass
        if self.client is not None and self.active_operation_id and not self.status_poll_inflight:
            self.status_poll_inflight = True
            arguments = {**self._device_arguments(), "operation_id": self.active_operation_id}

            def read_status() -> None:
                try:
                    result = self.client.call_tool("get_operation", arguments)
                    content = result.get("content", [])
                    payload = json.loads(content[0].get("text", "{}")) if content else {}
                    self.events.put(("status", f"settled: {str(payload.get('settled')).lower()}｜status: {payload.get('status', 'unknown')}"))
                    if payload.get("settled") is True:
                        self.events.put(("operation_complete", ""))
                except Exception as error:
                    self.events.put(("status", f"设备状态：读取失败（{error}）"))
                finally:
                    self.status_poll_inflight = False

            threading.Thread(target=read_status, daemon=True).start()
        self.root.after(20, self.poll_events)

    def _device_arguments(self) -> dict[str, Any]:
        device_id = self.device_id.get().strip()
        return {"device_id": device_id} if device_id else {}

    def close(self) -> None:
        if self.client is not None:
            threading.Thread(target=self.client.close, daemon=True).start()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    GimbalController(root)
    root.mainloop()


if __name__ == "__main__":
    main()
