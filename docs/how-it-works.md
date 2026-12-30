# How it works

The long version of the [README](../README.md). `python -m focus` opens the app in a window. `python -m focus alive` is the same without the window, for the terminal: add `--voice --speak` to give it ears and a mouth, then open http://localhost:8765.

The room map is a panorama of what it remembers, with the live view lit up inside it. It stays in memory and is gone when the app quits. Quitting returns the camera to its previous settings. At the start it looks around as far as it can, and a side with nothing to recognise, such as a plain wall, simply ends there.

| Part | What it does |
| --- | --- |
| **Room** ([slam.py](../focus/slam.py)) | On waking it looks around and builds a map of the room in degrees. The motor reports no angle, so the map is the encoder. It recovers after blur, and starts over if someone moves it. Rotation only, no depth. |
| **Ears** ([talk.py](../focus/talk.py)) | “Hey Focus, look at me / look around / look left / dance / do a trick / stop staring / stop”. “Remember this as the door”, then “look at the door”. Chinese works too: 看我, 跳舞, 别看, 记住这里是门口, 停. Looking at the lens while you speak counts as saying its name. |
| **Conversation** ([duplex.py](../focus/duplex.py)) | In Spontaneous mode it is always listening and decides when to answer, through [GPT-Live](https://developers.openai.com/api/docs/guides/live) or [Gemini Live](https://ai.google.dev/gemini-api/docs/live-api) ([gemini.py](../focus/gemini.py)). MiniMax, Kimi and others take turns instead ([chat.py](../focus/chat.py)). No wake word. A session opens on sound and closes after a quiet minute. OpenAI bills $0.05 a minute. It cannot hear you while it talks. It remembers the last half hour of talk until you quit, and can search the web for current things. |
| **Modes** | *Spontaneous* chats and plays. *Focus* follows you and speaks only when called, using Soniox or a small local model for the words. *Meeting* is off duty. Switch on the panel or say “focus mode”. |
| **Close-up vision** ([eyes.py](../focus/eyes.py)) | Ask “what am I holding?” or “how many people do you see?” and it looks for itself: every move returns a picture (768 px, about 30 to 50 KB, some 400 tokens) and the map, so it can turn, aim, zoom and check until it knows. What it looks at by itself, and everything when the line is down, is described by a small vision model on this Mac, which is often wrong. Optional: `--extra eyes`, Apple silicon, 0.5 GB download once, [LFM 1.0 licence](https://huggingface.co/mlx-community/LFM2.5-VL-450M-8bit). |
| **Sleep** ([wake.py](../focus/wake.py)) | After five quiet minutes, or when asked, it yawns and hangs its head. Asleep, a speech model on this Mac listens for “Hey Focus” or “wake up”. Nothing is sent and nothing is billed. |
| **Stream** | *Turn off* closes the preview and hands back the camera and microphone. *Turn on* starts the demo and opens the preview. The page itself stays up until you stop the command. |
| **Face** ([face.js](../focus/face.js)) | Eyes that blink, lead the head and show how it feels. Full screen at http://localhost:8765/face, meant for a small display beside the camera. |
| **Who** ([people.py](../focus/people.py)) | A voice is paired with the face whose mouth moved. After `focus enroll --name you`, strangers get a head shake, though anyone can say stop. |
| **Things** ([things.py](../focus/things.py)) | Names common objects on this Mac and pins them to the map. Say “zoom into the air conditioner”, click its box in the panel, or wait until it gets curious by itself. The replies get these labels, and a picture only when you ask for something that needs a look. The first run downloads a 27 MB model. The detector, [Ultralytics YOLOE](https://docs.ultralytics.com/models/yoloe/), is AGPL-3.0, so it stays an optional extra. |
| **Mischief** ([alive.py](../focus/alive.py)) | Look back at it and it snaps away, waits a second, then peeks. It also gets curious, bored, startled and sleepy. `--mischief 0` to `1`. |
| **Meetings** ([calls.py](../focus/calls.py)) | When another app opens a microphone, or Studio's virtual camera is on, it stops performing and listening and hands over to Studio's own tracking. It returns four seconds after the call. “Meeting mode”, or `focus meeting`, does it by hand. |

**What leaves this computer.** This describes OpenAI. The provider you pick in Settings takes its place, and Gemini or a compatible service may keep data under its own terms. With a key and in Spontaneous mode, everything the microphone hears goes to the provider while a session is open, including other people in the room. MiniMax gets the sound of each utterance. For Kimi and others the words are recognised by Soniox or on this Mac, and only text goes out. In Focus mode, sound above the noise gate goes to Soniox and only sentences addressed to Focus go to OpenAI. With them goes a list of object labels it sees, such as “lamp (left)”, and whether somebody is looking at it. In Meeting mode the microphone is off. When a session reopens, the last lines of the conversation are sent again so it keeps the thread, and web searches run at OpenAI. When you ask for something that needs a look, it moves, gets a picture, and decides again: up to five small pictures per question go to OpenAI, with its map of the room in words (labels, person numbers and angles). Whoever is in view is in it. The request asks OpenAI not to store it. No other frames are sent, but the close-up model's short answers are, such as “game controller”. Face vectors and enrolled names stay local. A call app that uses the camera without a microphone is not detected, so use meeting mode there. Face matching is a social cue, never a lock.

**Show what felt wrong.** Press Record feedback on the panel, try it, then Send or Cancel. Send writes `recording.mp4`, `timeline.md`, `moments.jpg` and `states.jsonl` to a folder in `.local/feedback`. It includes the raw microphone, not only speech meant for Focus. Cancel deletes everything. Nothing is recorded during a call.

**Who it sounds like:** pick on the page, or ask ("be a duck", "use your words"). *Marin* talks. *Focus* chimes and hums like in the film, *Duck* quacks. Both follow the rhythm and melody of the sentence, and the words are on the page. They cost the same as Marin, because the sentence is still made by the voice service.

## Keys

Settings writes `.local/config.json` on this computer, as plain text, readable by your user only on a Mac. Git ignores it. What you enter there wins over `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MINIMAX_API_KEY`, `MOONSHOT_API_KEY` and `SONIOX_API_KEY` in the environment. Every key is tried with one tiny request before it is saved. The page only learns that a key exists.

| | Hears | Thinks | Speaks |
| --- | --- | --- | --- |
| OpenAI | GPT-Live | GPT-Live and a GPT model with tools | GPT-Live |
| Gemini | Gemini Live | the same | the same |
| MiniMax | MiniMax, or Soniox with a key | MiniMax-M3 | MiniMax |
| Kimi | Soniox with a key, else Whisper on this Mac | Kimi K3.2 Flash | this computer |
| Other | the same as Kimi | your address and model | this computer |

The model and address of the last three can be changed in Settings, for example for an account in mainland China.

## Development

`uv run python -m tests` runs offline checks. `uv run python -m focus.probe` performs a physical right-and-back 5° calibration and reports image displacement. On Windows, use `reel\run.bat build.py --draft --out renders\work\draft 1 88 110 200`; on macOS/Linux use `./reel/run.sh build.py --draft --out renders/work/draft 1 88 110 200`. Both render quick Blender stills. [docs/filming.md](filming.md) covers the films.

## Windows reference

### Build the desktop EXE

On 64-bit Windows, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and make sure `uv --version` works in a new terminal. If the checkout already has `.local\uv-tool\bin\uv.exe`, the script uses that copy. From the repository root, run:

```powershell
.\package.bat
```

[package.bat](../package.bat) creates a dedicated Python 3.13 environment, installs the versions in [uv.lock](../uv.lock), and downloads and verifies the face and object detection models. The first build needs internet access. Later builds reuse the cached models and build files in `.local\`. Close any running copy of `Project Focus.exe` before rebuilding.

Double-click **Project Focus.exe** in the repository root to open the desktop panel. The target PC needs Microsoft Edge WebView2 Runtime and Kandao Focus Studio. Place the Studio installation folder beside the EXE as `FocusStudio\`, or set `FOCUS_SERVER` to the full path to `focusstudio-mcp-server.exe`.

Commit the build script, [PyInstaller spec](../Project%20Focus.spec), application source and dependency files together. Git already ignores the generated EXE and the local build directory.

### Capture modes

`focus.bat` (or `python -m focus alive`) uses Focus Studio snapshots by default. In snapshot mode the panel opens Studio preview for capture and closes it on shutdown. In direct mode it releases the DirectShow camera on shutdown.

Set `$env:FOCUS_CAPTURE = 'direct'` in PowerShell to opt into direct USB capture. Direct mode turns off Studio preview while it owns the stream, and the demo uses a fixed view without requesting zoom or close-ups. FFmpeg on PATH detects the DirectShow index for `Kandao Focus Camera`; set `FOCUS_CAMERA_INDEX` to skip detection.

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
