# Conversation and movement

The gesture library is the boundary between an agent and the physical camera. Only Python owns the Studio session. It validates the sequence, measures movement, checks for a visible subject and handles meeting and privacy flags.

## Run a director

From the checkout, try `uv run python -m focus preview --agent local`. Replace preview with `caught --cue --left` for a physical take, or `trick --left` for immediate motion. Local mode progresses from curiosity through excuses to open defiance. It uses a fixed sequence and works offline.

For the optional model-based director, use Node 22.19+ with OPENAI_API_KEY_9061 exported in your interactive shell.

```sh
npm ci --prefix agent --ignore-scripts
uv run python -m focus preview --agent pi
uv run python -m focus caught --cue --left --agent pi
```

The preview calls the model without touching the camera. The last command runs hardware. [Pi Agent Core](https://github.com/earendil-works/pi/tree/main/packages/agent) gets one turn and one tool, `choose_gesture`. The OpenAI request contains a fixed character description, the event type, permitted names and up to three recent names. Pi receives no preview, audio, embeddings or Studio commands. Python rejects responses outside the set and blocks repeats of the last two gestures. A failed selection, missing key or ten-second timeout ends the request without a take.

Both directors keep successful agent choices in ignored `.local/gestures.json`, expire them after 20 minutes of inactivity, and leave the record unchanged on previews and failed takes. Remove that file to reset. A meeting lock suppresses agent selection. The live status check runs before planning, then Studio rechecks conditions before taking control. Voice input and spoken replies are separate opt-ins.

[PocketFlow](https://github.com/The-Pocket/PocketFlow) is the smaller Python graph option if we later need branching workflows. For the current five gestures the local sequence is enough. Use Pi when conversational context should inform a choice.

## Duplex voice research

The current three-second Soniox command and macOS speech path are separate, sequential operations. The following is a design for a future live mode.

* **First experiment:** [GPT-Live](https://developers.openai.com/api/docs/guides/live) can listen while speaking and delegate to an app-owned backend. Start with the [OpenAI Live Console](https://github.com/openai/openai-live-console) or its [Python audio example](https://github.com/openai/openai-python/tree/main/examples/live). Keep video local. Use client delegation for the existing gesture selector. A short WebSocket probe with gpt-live-1.2 and client delegation accepted synthetic speech and returned audio. The probe did not use the mic, play audio, test interruption handling or invoke Pi.
* **Body language:** [Reachy Mini conversation app](https://github.com/pollen-robotics/reachy_mini_conversation_app) is the closest reference for coordinating speech, face tracking and expressive motion. Study when to suppress gestures during a reply and when to release tracking.
* **Provider flexibility:** [Pipecat](https://github.com/pipecat-ai/pipecat) provides Python media pipelines and [Soniox Omnio](https://docs.pipecat.ai/api-reference/server/services/s2s/soniox-omnio) integration. [LiveKit Agents](https://docs.livekit.io/agents/logic/turns/adaptive-interruption-handling/) is worth evaluating for remote rooms and backchannel detection. Barge-in support by itself does not establish simultaneous listening and speaking.
* **Local research:** [Moshi](https://github.com/kyutai-labs/moshi) includes an MLX path for full-duplex inference on Mac. Benchmark language coverage and responsiveness before tying it to hardware.

Borrow two published [Skydive](https://openai.com/index/meet-skydive/) behaviors. Keep observing during actions and prioritize user intervention. Run audio, local vision and one serialized motor worker concurrently. Replace stale observations instead of queuing them. Speech interruption invalidates queued reactions by generation ID. An explicit stop also stops playback and requests a motor stop. Meeting or privacy mode blocks new capture and reactions. Measure speech onset to playback stop separately from command to visible head movement. Never let a late agent reply replay an interrupted gesture.
