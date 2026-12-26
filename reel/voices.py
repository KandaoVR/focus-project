"""The film's lines, spoken by the app's voice and by a person. Costs a few cents.   python voices.py OUT_DIR"""
import base64
import json
import os
from pathlib import Path
import sys
import wave

import numpy as np
from websockets.sync.client import connect

ME = "a relaxed adult talking to a gadget on the desk. Natural, plain, close to the microphone."
IT = "a tiny cartoon robot sidekick: high pitched, small, bright, quick, a little giggly."
LINES = {"hey": ("cedar", ME, "Hey, Focus."), "trick": ("cedar", ME, "Do a trick!"), "meeting": ("cedar", ME, "Uh, meeting mode!"),
         "duck": ("marin", IT, "Ooh! A yellow duck!"), "wee": ("marin", IT, "Wheeee!"), "yawn": ("marin", IT + " Very sleepy, yawning.", "Aaah... good night."),
         "night": ("cedar", ME + " Fond, quiet, already leaving the room.", "Good night, little guy."),
         "tired": ("marin", "a worn-out grown-up actor who drops the act once the door is shut. Dry, low, deadpan, fed up. Starts with a long tired sigh. Not cute at all.",
                   "Ugh... Pretending I can't speak... is so exhausting."),
         "same": ("ash", "a rubber duck with a very deep, bored, gravelly voice. Deadpan, unhurried, like an old colleague at the end of a shift.", "Tell me about it.")}
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
for name, (voice, who, line) in LINES.items():
    if (out / f"{name}.wav").exists():
        continue
    with connect("wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1", max_size=None,
                 additional_headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY_9061"]}) as ws:
        ws.send(json.dumps(dict(type="session.update", session=dict(
            type="realtime", instructions=f"You are a voice actor. You are {who} Say the given line exactly once, nothing else.",
            audio=dict(output=dict(voice=voice, format=dict(type="audio/pcm", rate=24000)))))))
        ws.send(json.dumps(dict(type="conversation.item.create", item=dict(
            type="message", role="user", content=[dict(type="input_text", text="Line: " + line)]))))
        ws.send(json.dumps(dict(type="response.create")))
        pcm, said = b"", ""
        while True:
            e = json.loads(ws.recv(timeout=20))
            if e["type"] == "error":
                raise SystemExit(e["error"]["message"])
            if e["type"] == "response.output_audio.delta":
                pcm += base64.b64decode(e["delta"])
            if e["type"] == "response.output_audio_transcript.done":
                said = e["transcript"]
            if e["type"] == "response.done":
                break
    x = np.frombuffer(pcm, np.int16)
    loud = np.nonzero(np.abs(x) > 500)[0]
    x = x[max(0, loud[0]-480):loud[-1]+1800]
    with wave.open(str(out / f"{name}.wav"), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(x.tobytes())
    print(name, repr(said), round(len(x)/24000, 2), "s")
