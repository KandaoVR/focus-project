"""One short command per take. Only the local Python process holds credentials."""
from contextlib import contextmanager
import json
import os
import re
import subprocess
import time
import urllib.request


def intent(text):
    words = re.sub(r"[^a-z\u4e00-\u9fff]", "", text.lower())
    if any(w in words for w in ("stop", "meeting", "quiet", "开会", "会议", "停", "安静")):
        return "meeting"
    if words in {"peek", "lookatme", "focuslookatme", "focuspeek", "看我", "偷看", "focus看我"}:
        return "peek"
    return None


def transcribe(pcm):
    from websockets.sync.client import connect

    if not 0 < len(pcm) <= 16000 * 2 * 4:
        raise ValueError("Expected up to four seconds of 16 kHz mono s16le")
    headers = {"Authorization": "Bearer " + os.environ["SONIOX_API_KEY"]}
    with connect("wss://stt-rt.soniox.com/transcribe-websocket", additional_headers=headers,
                 open_timeout=6, close_timeout=1) as socket:
        socket.send(json.dumps(dict(model="stt-rt-v6", audio_format="pcm_s16le", sample_rate=16000,
                                    num_channels=1, language_hints=["zh", "en"])))
        for offset in range(0, len(pcm), 8192):
            socket.send(pcm[offset:offset+8192])
        socket.send("")
        text = []
        until = time.monotonic() + 8
        while time.monotonic() < until:
            data = json.loads(socket.recv(timeout=max(.01, until-time.monotonic())))
            if data.get("error_code"):
                raise RuntimeError(f"Soniox error {data['error_code']}")
            text.extend(t["text"] for t in data.get("tokens", []) if t["is_final"] and not t["text"].startswith("<"))
            if data.get("finished"):
                return intent("".join(text))
        raise TimeoutError("No final command")


def listen(guard):
    import sounddevice as sd

    if not os.getenv("SONIOX_API_KEY"):
        raise RuntimeError("Export SONIOX_API_KEY in your shell")
    guard()
    print("Listening for three seconds · say ‘look at me’ or ‘开会’", flush=True)
    audio = sd.rec(48000, samplerate=16000, channels=1, dtype="int16", blocking=True)
    guard()
    return transcribe(audio.tobytes())


def excuse():
    # Fixed prompt, unrelated to captured audio, names or imagery.
    body = dict(model="gpt-4.1-mini", store=False, max_output_tokens=32,
                input="You are a cheeky webcam caught looking at a friend. Make one innocent English excuse in 3 to 7 words. Plain dialogue only.")
    request = urllib.request.Request("https://api.openai.com/v1/responses", json.dumps(body).encode(),
        headers={"Content-Type":"application/json","Authorization":"Bearer " + os.environ["OPENAI_API_KEY_9061"]})
    with urllib.request.urlopen(request,timeout=8) as response:
        data = json.load(response)
    return next(c["text"] for item in data["output"] for c in item.get("content", [])
                if c["type"] == "output_text").strip()[:90]


def speak(guard):
    guard()
    line = excuse()
    guard()
    print("Synthetic voice ·", line)
    speech = subprocess.Popen(["/usr/bin/say"], stdin=subprocess.PIPE)
    try:
        speech.stdin.write(line.encode())
        speech.stdin.close()
        while speech.poll() is None:
            guard()
            time.sleep(.1)
    finally:
        if speech.poll() is None:
            speech.terminate()
        speech.wait()


@contextmanager
def spoken_cue(guard):
    """Play a fixed local cue while the face detector is already ready."""
    guard()
    line = "Look at your screen. Now turn your head and look straight into the webcam lens. Hold still."
    with subprocess.Popen(["/usr/bin/say", "-v", "Samantha", line]) as prompt:
        try:
            yield
        finally:
            if prompt.poll() is None:
                prompt.terminate()
