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

The motion API advertises `move_gimbal`, `start_move_gimbal`, `stop_move_gimbal`, `get_operation`, `cancel_operation`, and `reset_gimbal`. The queried device reported `supports_gimbal: true`, but `gimbal_position`, `pan_range`, and `tilt_range` were `null`. Physical movements, stopping, and pose/settle feedback require separate testing with the camera.
