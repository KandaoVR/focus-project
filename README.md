**English** | [中文](README.zh.md)

# Project Focus

**A webcam that was told to behave, and doesn't.**

<img src="docs/images/secret.gif" width="260" align="right" alt="Focus and a rubber duck wait for a person to leave, then start to talk">

Focus sits on your desk and does its job. It watches you, politely. Then you look away.

It gets curious and leans in on your mug. It gets bored. It looks round at every noise. Catch it staring and it asks "what's up?" with its whole head. Tell it to dance and it dances. Ask what you are holding and it zooms in to check. Ignore it for five minutes and it falls asleep with its chin on its chest.

The moment a call starts, it sits up straight and is a normal webcam again. You will never prove anything.

<br clear="right">

![Scenes from the films: caught staring, balancing blocks, a duck on its head, copying a small robot, and many of them on a shelf](docs/images/films.jpg)

## What is behind it

The body is a real [Kandao](https://www.kandaovr.com) Focus, a webcam on a motorised two-axis head. Its desktop app, Focus Studio, comes with an **[MCP server](https://www.kandaovr.com/focus/mcp-server)**: a standard way for AI agents to use a tool. This project shows what that makes possible.

Through 16 tools an agent can turn the head (`move_gimbal`), look (`capture_snapshot`), zoom (`set_zoom`), hand over to face tracking (`set_ai_tracking`) and more. Everything Focus does goes through them. We added a memory of the room, some manners, and a lack of them.

Want to drive the camera from your own agent? No code needed. For Claude Code on a Mac:

```sh
claude mcp add focus -- "/Applications/Kandao Focus Studio.app/Contents/MacOS/focusstudio-mcp-server"
```

## Set it up

You need a Kandao Focus, Focus Studio installed, and [uv](https://docs.astral.sh/uv/getting-started/installation/). Mac or Windows.

**The easy way.** Paste this to your coding agent:

> Clone https://github.com/KandaoVR/focus-project, read its README, install uv if it is missing, and run `uv run --all-extras python -m focus models`. Check that Kandao Focus Studio is installed and sees my camera. Then start the app with `uv run --all-extras python -m focus`. Do not ask me for API keys, I will type them into the app.

**By hand:**

```sh
git clone https://github.com/KandaoVR/focus-project
cd focus-project
uv run --all-extras python -m focus models   # once
uv run --all-extras python -m focus
```

After the first time you can also double-click `focus.command` on a Mac or `focus.bat` on Windows.

## Run it

1. **Pick who does the thinking.** The first start asks for a key. Change it any time under **Settings**.
2. **Clear the space around the head**, then press **Turn on**. It takes about 15 seconds to find its middle, then learns the room as it looks around. Off and on again takes about 3 seconds.
3. **Talk to it.** "What am I holding?" "Look at the door." "Dance." "Go to sleep." Chinese works too.

<img src="docs/images/settings.png" width="640" alt="The settings panel with OpenAI, Gemini, MiniMax, Kimi and Other">

| | Conversation | Sees | Web search |
| --- | --- | --- | --- |
| **OpenAI** | live, answers in about 2 seconds | yes | yes |
| **Gemini** | live | yes | yes |
| **MiniMax** | takes turns, slower | yes | no |
| **Kimi** | takes turns, slower, with your computer's voice | yes | no |
| **Other** | any OpenAI-compatible service, or a model on your computer | if the model can | no |

OpenAI is the one we use every day. The others are new and built from their documentation, so tell us what breaks. Without any key Focus still moves, looks and plays. On Windows, Kimi and Other also need a [Soniox](https://soniox.com) key to hear you.

**Good to know.** While you talk with it, sound from the room goes to the provider you picked, and so do a few small pictures when you ask what it sees. In a call its microphone is off. Keys stay in a file on your computer. [All the details](docs/how-it-works.md#keys)

## More

- [How it works](docs/how-it-works.md): the room map, moods, privacy, building the Windows app, inspecting the MCP server
- [Rehearsals](docs/rehearsal.md): single gestures and motor measurements
- [Filming](docs/filming.md): how the little films are made in Blender
- [Agents and gestures](docs/agent.md)

`--all-extras` includes [Ultralytics YOLOE](https://docs.ultralytics.com/models/yoloe/), which names objects and is licensed under AGPL-3.0.
