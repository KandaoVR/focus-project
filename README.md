# Focus Project

Development workspace for the Kandao Focus Studio MCP server and gimbal-control experiments.

## Windows reference

`gimbal_controller_win.py` demonstrates gimbal controls using Tkinter and a local MCP server. It expects `focusstudio-mcp-server.exe` alongside the script.

## macOS MCP Inspector

With Kandao Focus Studio installed, run the Inspector using the bundled executable:

```sh
npx @modelcontextprotocol/inspector '/Applications/Kandao Focus Studio.app/Contents/MacOS/focusstudio-mcp-server'
```

To inspect the server's available tools from a terminal:

```sh
npx @modelcontextprotocol/inspector --cli '/Applications/Kandao Focus Studio.app/Contents/MacOS/focusstudio-mcp-server' --method tools/list
```

The Focus Studio installer and platform executables are local dependencies and are excluded from Git.

## macOS smoke test

The installed server identified itself as `focusstudio-mcp-server` v1.0.1 and negotiated MCP `2025-06-18`. Direct stdio and MCP Inspector v0.16.6 and v2.13.0 all discovered 15 tools. Both Inspector versions also completed these read-only calls against a connected Kandao Focus (firmware v1.2.3, Focus Studio reported version 1.1.0.0):

- `list_devices`
- `get_device_status`
- `get_camera_settings`
- `get_device_capabilities`

The motion API advertises `move_gimbal`, `start_move_gimbal`, `stop_move_gimbal`, `get_operation`, `cancel_operation`, and `reset_gimbal`. The queried device reported `supports_gimbal: true`, but `gimbal_position`, `pan_range`, and `tilt_range` were `null`. The live Inspector test below checks command acknowledgements and operation status.


### Live Inspector motion test

The browser-based Inspector v2.13.0 connected over stdio and negotiated MCP `2025-11-25`. The camera started in AI tracking mode (`head`, `normal`), so the test temporarily switched to manual mode.

| Request | Operation status | Settled | Result |
| --- | --- | --- | --- |
| `set_control_mode` → `manual` | succeeded | true | Manual mode confirmed |
| `move_gimbal` → right, relative 5°, speed 20, timeout 5000 ms | succeeded | false | `movement_started: true`; subsequent query still reported unsettled |
| `stop_move_gimbal` | succeeded | false | `movement_started: false` |
| `set_ai_tracking` → enabled, head, normal | succeeded | true | Original tracking settings restored |

A final `get_camera_settings` also confirmed the original zoom (20), resolution (1280×720 at 30 fps), preview state, and virtual-camera state. The actual displacement and mechanical settling could not be verified from the reported state. Treat motion `succeeded` as command acceptance until pose or settle feedback is available.
