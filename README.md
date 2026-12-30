# Project Focus

A Kandao Focus that behaves like a cartoon lamp. It learns the room, follows you, listens, recognises you, gets bored, and pretends it was never staring. In a call it turns into a normal webcam.

## Wake it up

Start Focus Studio with the preview on and clear the space around the head. This **moves the camera**.

```sh
uv run python -m focus models                              # once
uv run python -m focus alive                               # body only, no microphone
uv run --extra voice --extra things --extra eyes python -m focus alive --voice --speak # ears, mouth and an eye for objects
```

The second form needs `SONIOX_API_KEY` and `OPENAI_API_KEY_9061` exported. Open http://localhost:8765 for the faces, a Stop button and the room map: a panorama of what it remembers, with the live view lit up inside it. The panorama stays in memory and is gone when the app quits. Ctrl-C returns the camera to its previous settings.

| Part | What it does |
| --- | --- |
| **Room** ([slam.py](focus/slam.py)) | On waking it looks around and builds a map of the room in degrees. The motor reports no angle, so the map is the encoder. It recovers after blur, and starts over if someone moves it. Rotation only, no depth. |
| **Ears** ([talk.py](focus/talk.py)) | “Hey Focus, look at me / look around / look left / dance / do a trick / stop staring / stop”. “Remember this as the door”, then “look at the door”. Chinese works too: 看我, 跳舞, 别看, 记住这里是门口, 停. Looking at the lens while you speak counts as saying its name. |
| **Conversation** ([duplex.py](focus/duplex.py)) | In Spontaneous mode it is always listening and decides when to answer, through [GPT-Live](https://developers.openai.com/api/docs/guides/live). No wake word. A session opens on sound and closes after a quiet minute, at $0.05 a minute. It cannot hear you while it talks. It remembers the last half hour of talk until you quit, and can search the web for current things. |
| **Modes** | *Spontaneous* chats and plays. *Focus* follows you and speaks only when called, using Soniox for the words. *Meeting* is off duty. Switch on the panel or say “focus mode”. |
| **Close-up vision** ([eyes.py](focus/eyes.py)) | Ask “what am I holding?” or “how many people do you see?” and it looks for itself: every move returns a picture (768 px, about 30 to 50 KB, some 400 tokens) and the map, so it can turn, aim, zoom and check until it knows. What it looks at by itself, and everything when the line is down, is described by a small vision model on this Mac, which is often wrong. Optional: `--extra eyes`, Apple silicon, 0.5 GB download once, [LFM 1.0 licence](https://huggingface.co/mlx-community/LFM2.5-VL-450M-8bit). |
| **Sleep** ([wake.py](focus/wake.py)) | After five quiet minutes, or when asked, it yawns and hangs its head. Asleep, a speech model on this Mac listens for “Hey Focus” or “wake up”. Nothing is sent and nothing is billed. |
| **Stream** | *Turn off* closes the preview and hands back the camera and microphone. *Turn on* starts the demo and opens the preview. The page itself stays up until you stop the command. |
| **Face** ([face.js](focus/face.js)) | Eyes that blink, lead the head and show how it feels. Full screen at http://localhost:8765/face, meant for a small display beside the camera. |
| **Who** ([people.py](focus/people.py)) | A voice is paired with the face whose mouth moved. After `focus enroll --name you`, strangers get a head shake, though anyone can say stop. |
| **Things** ([things.py](focus/things.py)) | Names common objects on this Mac and pins them to the map. Say “zoom into the air conditioner”, click its box in the panel, or wait until it gets curious by itself. The replies get these labels, and a picture only when you ask for something that needs a look. The first run downloads a 27 MB model. The detector, [Ultralytics YOLOE](https://docs.ultralytics.com/models/yoloe/), is AGPL-3.0, so it stays an optional extra. |
| **Mischief** ([alive.py](focus/alive.py)) | Look back at it and it snaps away, waits a second, then peeks. It also gets curious, bored, startled and sleepy. `--mischief 0` to `1`. |
| **Meetings** ([calls.py](focus/calls.py)) | When another app opens a microphone, or Studio's virtual camera is on, it stops performing and listening and hands over to Studio's own tracking. It returns four seconds after the call. “Meeting mode”, or `focus meeting`, does it by hand. |

**What leaves this Mac.** With `--voice --speak` in Spontaneous mode, everything the microphone hears goes to OpenAI while a session is open, including other people in the room. In Focus mode, sound above the noise gate goes to Soniox and only sentences addressed to Focus go to OpenAI. With them goes a list of object labels it sees, such as “lamp (left)”, and whether somebody is looking at it. In Meeting mode the microphone is off. When a session reopens, the last lines of the conversation are sent again so it keeps the thread, and web searches run at OpenAI. When you ask for something that needs a look, it moves, gets a picture, and decides again: up to five small pictures per question go to OpenAI, with its map of the room in words (labels, person numbers and angles). Whoever is in view is in it. The request asks OpenAI not to store it. No other frames are sent, but the close-up model's short answers are, such as “game controller”. Face vectors and enrolled names stay local. A call app that uses the camera without a microphone is not detected, so use meeting mode there. Face matching is a social cue, never a lock.

**Show what felt wrong.** Press Record feedback on the panel, try it, then Send or Cancel. Send writes `recording.mp4`, `timeline.md`, `moments.jpg` and `states.jsonl` to a folder in `.local/feedback`. It includes the raw microphone, not only speech meant for Focus. Cancel deletes everything. Nothing is recorded during a call.

**Who it sounds like:** pick on the page, or ask ("be a duck", "use your words"). *Marin* talks. *Focus* chimes and hums like in the film, *Duck* quacks. Both follow the rhythm and melody of the sentence, and the words are on the page. They cost the same as Marin, because the sentence is still made by the voice service.

**Make the films:** [docs/filming.md](docs/filming.md). **Tests:** `uv run python -m tests`, no camera needed.

# Rehearsal tools

The single-take commands that came first. [Measurements and history](docs/rehearsal.md).

## Try the real camera

Start Studio on macOS with the Focus preview enabled, clear the gimbal and keep one face visible. Run these with uv from the Git checkout. On Neil’s Mac the checkout is the inner folder, `~/Playground/focus-project/focus-project`. The outer workspace holds the installer and original Windows reference.

```sh
uv run python -m focus models
uv run python -m focus status
uv run python -m focus follow
```

The first command downloads and checks [OpenCV YuNet and SFace](https://github.com/opencv/opencv_zoo/tree/main/models) into the ignored .local directory. The status command checks Studio without sending motion commands. The follow command **moves the camera**. It measures a face in successive MCP JPEG previews, turns away, finds the face again, shakes its head and recenters. Ctrl-C ends the take. Studio receives a stop request and the app attempts to restore prior tracking. Check Studio after an interruption. No enrollment, microphone or frame files are needed.

## Replay or choose

Run `uv run python -m focus.showcase` with one face visible for one pass through all five gestures. The Mac announces each gesture locally. The microphone stays off. Ctrl-C stops the session.

For a short memory across takes, try `uv run python -m focus caught --cue --left --agent local`. For a model-assisted choice, see [Pi setup and duplex voice research](docs/agent.md). All agent options are opt-in.

## Pick a reaction

**Double Take** is the default for `caught` and `trick`. The former waits for a head turn. The latter plays immediately with one visible face. Both **move the camera**. For a surprise, add `--playful` to pick one of the four new reactions. Each performance plays once.

```sh
uv run python -m focus actions
uv run python -m focus preview --action busy
uv run python -m focus trick --action who-me --left
uv run python -m focus caught --cue --left
```

The first two commands print the choreography offline. Edit [actions.py](focus/actions.py) to change angles, speeds or pauses. Positive pan goes right and positive tilt goes down. A pause begins after visual stability. `--left` mirrors horizontal moves unless the live follow direction sets the side.

| Action | After looking away for one second |
| --- | --- |
| `double-take` | Peek most of the way back, flinch away, then slowly give in. |
| `busy` | Look down first, inspect the corner, then look up and slide back. |
| `who-me` | Avert the eyes, sweep across twice, then settle. |
| `dare` | Look up, tip forward into a stare, then raise the chin. |
| `classic` | One wider look away and a slow return. |

| Command after `uv run python -m focus` | Behavior |
| --- | --- |
| `preview` or no arguments | Print the planned peek without touching hardware |
| `caught` | Use `caught --cue --left --action classic` to replay the original live take with a local spoken prompt. Look to the side, then turn toward the lens. Focus follows, hides, holds for one second and peeks back. Head orientation is an approximation. [Rehearsal cues](docs/rehearsal.md#caught) |
| `peek` | Scan 5° either way and play the timed double take. Add `--left` or `--playful` for variation |
| `meeting` / `resume` | Set or clear a local lock. Active takes check it between operations. Resume leaves the app idle |
| `enroll` / `forget` | Explicitly save five local face vectors for one consenting person or remove them. Add `--owner` to require an initial match for follow and peek, or repeated checks during caught and trick |

These single takes do not detect calls. Set meeting mode before a direct webcam call. Studio recording and virtual-camera activity also block takes. The face match is an experimental cue, unsuitable for authentication. Run one take at a time.

## Optional voice on macOS

In an interactive shell with SONIOX_API_KEY and OPENAI_API_KEY_9061 exported, run `uv run --extra voice python -m focus follow --voice --speak`. The three-second cue sends microphone audio to [Soniox](https://docs.soniox.com/api-reference/stt/websocket-api). Say “look at me” or “看我” to start the selected routine, “meeting” or “开会” to lock. There is no continuous voice stop. Use Ctrl-C mid-take. With `--speak`, [OpenAI](https://developers.openai.com/api/docs/guides/text) receives a fixed prompt for one short excuse and macOS say voices the reply. The voice is synthetic. Camera frames and names stay out of those requests. Each flag works independently.

## Mirror calibration

The updated Studio build advertises 16 tools including `get_gimbal_status`. [Mirror calibration](docs/rehearsal.md#mirror-calibration) compares the motor signal to the preview and a reflected lens. The wider choreography is provisional until this hardware check passes.

## Development

`uv run python -m tests` runs offline checks. `uv run python -m focus.probe` performs a physical right-and-back 5° calibration and reports image displacement. On Windows, use `reel\run.bat build.py --draft --out renders\work\draft 1 88 110 200`; on macOS/Linux use `./reel/run.sh build.py --draft --out renders/work/draft 1 88 110 200`. Both render quick Blender stills. [docs/filming.md](docs/filming.md) covers the films.

## Windows reference

### Build the desktop EXE

On 64-bit Windows, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and make sure `uv --version` works in a new terminal. If the checkout already has `.local\uv-tool\bin\uv.exe`, the script uses that copy. From the repository root, run:

```powershell
.\package.bat
```

[package.bat](package.bat) creates a dedicated Python 3.13 environment, installs the versions in [uv.lock](uv.lock), and downloads and verifies the face and object detection models. The first build needs internet access. Later builds reuse the cached models and build files in `.local\`. Close any running copy of `Project Focus.exe` before rebuilding.

Double-click **Project Focus.exe** in the repository root to open the desktop panel. The target PC needs Microsoft Edge WebView2 Runtime and Kandao Focus Studio. Place the Studio installation folder beside the EXE as `FocusStudio\`, or set `FOCUS_SERVER` to the full path to `focusstudio-mcp-server.exe`.

Commit the build script, [PyInstaller spec](Project%20Focus.spec), application source and dependency files together. Git already ignores the generated EXE and the local build directory.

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
