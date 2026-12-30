"""Conversation in turns, for every service with an OpenAI-compatible chat: MiniMax, Kimi, a local model.

Listen (talk.listener), think (their chat with our tools and pictures), speak (MiniMax, or this computer's own voice).
"""
import base64
import io
import json
import queue
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from . import config
from .duplex import RATE, Line, one_mind, tools

STEPS = 8           # tool rounds for one question
SILENT = "SILENT"
TURNS = f"""

You read what the microphone picked up, one utterance at a time, with mistakes. If it was not meant for you, reply with the single word {SILENT}.
Text in [brackets] is a cue about yourself: react to it in one short sentence, aloud.
You cannot search the web. If something needs it, say so. Reply with plain spoken words only, no markdown, no emoji."""


def functions(gestures):
    return [dict(type="function", function=dict(name=t["name"], description=t["description"], parameters=t["parameters"]))
            for t in tools(gestures) if t["type"] == "function"]


def picture(small):
    return dict(type="image_url", image_url=dict(url="data:image/jpeg;base64," + base64.b64encode(small).decode()))


def complete(service, messages, **more):
    return config.post(service["base"] + "/chat/completions",
                       dict(model=service["model"], messages=messages, max_completion_tokens=4000, **service["extra"], **more),
                       service["key"], 40)["choices"][0]["message"]


def spoken(text):
    """Only what should be said aloud. Some models leave their thoughts in the answer."""
    text = re.sub(r"<think>.*?(</think>|\Z)", "", text or "", flags=re.S)
    text = re.sub(r"[*_#`]+", "", text).strip()
    return "" if text.upper().strip(" .!\"'[]") == SILENT else text


def from_minimax(service, text):
    data = config.post(service["base"] + "/t2a_v2", dict(
        model="speech-2.8-turbo", text=text, stream=False, language_boost="auto",
        voice_setting=dict(voice_id="English_PlayfulGirl", speed=1.1, vol=1, pitch=2),
        audio_setting=dict(sample_rate=RATE, format="pcm", channel=1)), service["key"])
    if not (data.get("data") or {}).get("audio"):
        raise RuntimeError(str((data.get("base_resp") or {}).get("status_msg"))[:80])
    return bytes.fromhex(data["data"]["audio"])


WINDOWS = """Add-Type -AssemblyName System.Speech
[Console]::InputEncoding = [Text.Encoding]::UTF8
$text = [Console]::In.ReadToEnd()
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($text -match '[\\u4e00-\\u9fff]') { $v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'zh*' } | Select-Object -First 1; if ($v) { $s.SelectVoice($v.VoiceInfo.Name) } }
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo 24000, 'Sixteen', 'Mono'
$s.SetOutputToWaveFile($args[0], $f); $s.Speak($text); $s.Dispose()"""


def from_computer(text):
    """The voice that comes with the system. Free, and nothing leaves."""
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "line.wav"
        if sys.platform == "win32":
            script = Path(folder) / "say.ps1"
            script.write_text(WINDOWS, encoding="utf-8-sig")
            command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(out)]
        else:
            command = ["say", "-f", "-", "-o", str(out), "--file-format=WAVE", f"--data-format=LEI16@{RATE}"]
            if re.search(r"[\u4e00-\u9fff]", text):
                command[1:1] = ["-v", "Tingting"]       # the English ones skip Chinese
        subprocess.run(command, input=text.encode(), check=True, timeout=20, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        with wave.open(io.BytesIO(out.read_bytes())) as sound:
            return sound.readframes(sound.getnframes())


class Chat(Line):
    def open(self, facts, history, notes):
        self.service = config.current()
        self.jobs = queue.Queue()       # ("heard", text, start, end) or ("cue", note, at, at)
        self.ear = None                 # opened by the first sound. A remark needs none
        self.talk = [dict(role=role, content=text) for role, text in history]

    def send(self, block, muted=False):
        if self.failed or self.ear and self.ear.failed:
            raise ConnectionError(self.failed or self.ear.failed)
        if muted:
            return
        self.ear = self.ear or self.listen(self.jobs, self.partial)
        self.ear.send(block)

    def finalize(self, start, end):
        super().finalize(start, end)
        if self.ear:
            self.ear.finalize(start, end)

    def keepalive(self, now):
        if self.ear:
            self.ear.keepalive(now)

    def tell(self, facts):
        self.told = facts

    def brief(self, notes):
        self.briefed = notes

    def remark(self, note):
        if self.failed:
            raise ConnectionError(self.failed)
        now = self.active = time.monotonic()
        self.jobs.put(("cue", note[:600], now, now))

    def read(self):
        """The thinking, one question after the other."""
        while (job := self.jobs.get()) is not None:
            kind, text, start, end = job
            self.active = time.monotonic()
            if kind == "heard":
                self.partial("")
                self.events.put(("chat", text, start, end))
            self.talk = [*self.talk, dict(role="user", content=text if kind == "heard" else f"[{text}]")][-24:]
            if not self.jobs.empty():
                continue                # they went on talking, so answer all of it at once
            self.waiting = 1
            try:
                self.answer()
            except Exception as error:
                self.events.put(("error", f"{self.service['label']}: {error or type(error).__name__}"[:120], time.monotonic(), 0))
            self.waiting = 0

    def answer(self):
        generation = self.mouth.generation
        messages = [dict(role="system", content=one_mind(self.briefed or self.told) + TURNS), *self.talk]
        for step in range(STEPS):
            # The last round has no tools, so it ends in words.
            reply = complete(self.service, messages, **(dict(tools=functions(self.gestures)) if step < STEPS - 1 else {}))
            calls = reply.get("tool_calls")
            if self.failed or generation != self.mouth.generation:
                return                  # hushed or hung up meanwhile
            if not calls:
                break
            messages.append(reply)      # whole, some want their own thoughts back
            seen = []
            for call in calls:
                try:
                    arguments = json.loads(call["function"].get("arguments") or "{}")
                    text, small = self.look_up(call["function"]["name"], arguments)
                except ValueError:
                    text, small = "The arguments were not valid JSON.", None
                messages.append(dict(role="tool", tool_call_id=call["id"], content=text))
                seen += [picture(small)] if small else []
            if seen:                    # a tool result can only hold text
                messages.append(dict(role="user", content=[dict(type="text", text="[The picture from your camera after that move]"), *seen]))
        text = spoken(reply.get("content"))
        if not text or not self.jobs.empty():
            return
        self.talk.append(dict(role="assistant", content=text))
        sound = b""
        if not self.mouth.silent:
            try:
                sound = from_minimax(self.service, text) if self.service["name"] == "minimax" else from_computer(text)
            except Exception as error:
                self.events.put(("error", f"voice: {error or type(error).__name__}"[:90], time.monotonic(), 0))
        if self.failed or generation != self.mouth.generation:
            return
        self.said, self.said_at = text, time.monotonic()
        self.active = self.said_at + len(sound)/2/RATE
        for i in range(0, len(sound), RATE // 5):       # 100 ms slices stay interruptible
            self.sound.put(sound[i:i + RATE // 5])

    def close(self):
        self.failed = self.failed or "closed"
        if self.ear:
            self.ear.close()
        self.jobs.put(None)
        self.sound.put(None)


def look(service, frame, question):
    """One question about one picture."""
    from .eyes import EYES, shrink
    return spoken(complete(service, [dict(role="system", content=EYES), dict(role="user", content=[dict(type="text", text=question), picture(shrink(frame))])]).get("content"))
