"""Always-on conversation through Gemini Live. One model hears, looks, moves and talks."""
import base64
import json
import threading
import time
from urllib.parse import quote

from . import config
from .duplex import Line, one_mind, tools

LIVE = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key="
VOICE = "Zephyr"


def declared(gestures):
    """Our tools in Google's words."""
    found = []
    for t in tools(gestures):
        if t["type"] == "function":
            d = dict(name=t["name"], description=t["description"], behavior="BLOCKING")     # it must see before it answers
            if t["parameters"]["properties"]:
                d["parameters"] = t["parameters"]
            found.append(d)
    return [dict(functionDeclarations=found), dict(googleSearch={})]


class Gemini(Line):
    def open(self, facts, history, notes):
        from websockets.sync.client import connect
        service = config.service("gemini")
        self.dropped = set()            # calls it took back
        talk = "\n".join(f"{'They' if role == 'user' else 'You'}: {text}" for role, text in history)
        self.ws = connect(LIVE + quote(service["key"], safe=""), open_timeout=6, close_timeout=1, max_size=None)
        try:
            self.put(setup=dict(
                model="models/" + service["model"],
                generationConfig=dict(responseModalities=["AUDIO"],
                                      speechConfig=dict(voiceConfig=dict(prebuiltVoiceConfig=dict(voiceName=VOICE)))),
                systemInstruction=dict(parts=[dict(text=one_mind(notes or facts) + (f"\n\nThe talk so far:\n{talk}" if talk else ""))]),
                tools=declared(self.gestures), inputAudioTranscription={}, outputAudioTranscription={},
                contextWindowCompression=dict(slidingWindow={}),
                realtimeInputConfig=dict(turnCoverage="TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO")))
            while "setupComplete" not in json.loads(self.ws.recv(timeout=8)):
                pass
        except BaseException:
            self.ws.close()
            raise

    def put(self, **event):
        with self.lock:
            self.ws.send(json.dumps(event))

    def pump(self):
        while not self.notes.empty():
            self.put(**self.notes.get_nowait())

    def send(self, block, muted=False):
        self.alive_check()
        self.pump()
        time.sleep(max(0, self.next_send - time.monotonic()))
        self.next_send = time.monotonic() + len(block)/2/16000/1.25
        self.put(realtimeInput=dict(audio=dict(data=base64.b64encode(bytes(len(block)) if muted else block).decode(), mimeType="audio/pcm;rate=16000")))

    # Text sent in the middle of a talk cuts its answer off, so news about the room rides on the tool results instead.

    def tell(self, facts):
        self.told = facts

    def brief(self, notes):
        self.briefed = notes

    def remark(self, note):
        if self.failed:
            raise ConnectionError(self.failed)
        self.active = self.asked = time.monotonic()
        self.notes.put(dict(clientContent=dict(turns=[dict(role="user", parts=[dict(text=f"[{note[:600]}]")])], turnComplete=True)))

    def run(self, call):
        text, small = self.look_up(call["name"], call.get("args") or {})
        try:
            if call["id"] not in self.dropped:
                if small:
                    self.put(realtimeInput=dict(video=dict(data=base64.b64encode(small).decode(), mimeType="image/jpeg")))
                    text += " The picture is the newest frame of your video."
                self.put(toolResponse=dict(functionResponses=[dict(id=call["id"], name=call["name"], response=dict(result=f"{text}\n{self.told}"))]))
        except Exception as error:
            self.failed = self.failed or type(error).__name__
        finally:
            with self.lock:
                self.waiting -= 1
                self.asked = time.monotonic()

    def read(self):
        try:
            for message in self.ws:
                self.take(json.loads(message))
                if self.failed:
                    break
        except Exception as error:
            self.failed = self.failed or str(error)[:80] or type(error).__name__
        self.failed = self.failed or "closed"
        self.sound.put(None)

    def take(self, e):
        now, content = time.monotonic(), e.get("serverContent") or {}
        if words := (content.get("inputTranscription") or {}).get("text"):
            self.heard += words
            self.unheard, self.deaf_since = 0, now
            self.heard_at = self.active = self.asked = now
            self.partial(self.heard)
        if content.get("interrupted"):
            while not self.sound.empty():
                self.sound.get_nowait()
        if self.owed(now):
            for part in (content.get("modelTurn") or {}).get("parts", []):
                if data := (part.get("inlineData") or {}).get("data"):
                    self.sound.put(base64.b64decode(data))
                    self.said_at = now
            if words := (content.get("outputTranscription") or {}).get("text"):
                self.said += words
                self.said_at = self.active = now
        for call in (e.get("toolCall") or {}).get("functionCalls", []):
            with self.lock:
                self.waiting += 1
            threading.Thread(target=self.run, args=(call,), daemon=True).start()
        self.dropped |= set((e.get("toolCallCancellation") or {}).get("ids", []))
        if "goAway" in e:
            self.failed = "time for a fresh line"

    def close(self):
        self.failed = self.failed or "closed"
        self.ws.close()
        self.sound.put(None)
