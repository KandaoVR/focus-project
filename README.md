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
