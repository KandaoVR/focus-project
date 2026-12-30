"""Ears and mouth. Only the local process holds credentials.

Ears: a local voice gate, then speech to text (listener). Silence is never uploaded.
Mouth: one OpenAI Realtime session that picks a gesture first and then says one line. Other providers use their own line.
Transcripts reach the provider only when addressed to Focus, with a list of object labels
such as "lamp (left)" so replies can be true. Frames and people's names never do.
"""
import base64
import io
import json
import queue
import re
import threading
import time
import urllib.request
import uuid
import wave
from collections import deque

import numpy as np

from . import config
from .sounds import refresh_audio, speaker

RATE = 16000
BLOCK = 1600  # 100 ms
SONIOX = "wss://stt-rt.soniox.com/transcribe-websocket"
REALTIME = "wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1"

NAME = re.compile(r"\b(hey |ok |hi )?(project )?(focus|focuss|fokus)\b|福克斯|佛克斯|小福|焦点", re.I)
COMMANDS = [  # first match wins, so the ones that calm things down come first
    ("stop", r"\b(stop(?! (staring|looking|watching))|freeze|don'?t move|hold still)\b|停|别动|不要动"),
    ("resume", r"\b(meeting (is )?(over|done|finished)|call (is )?(over|done)|resume|wake up)\b|会开完|开完会|散会|醒醒|继续"),
    ("meeting", r"\b(meeting( mode)?|(on|in|have) a call|behave|be (normal|good))\b|开会|会议|正经|老实"),
    ("sleep", r"\b(go to sleep|sleep|good ?night)\b|睡觉|晚安"),
    ("look_away", r"\b(stop staring|look away|don'?t look|stop looking)\b|别看|不要看"),
    ("remember", r"\b(?:remember this(?: place| spot)? as|this is (?=the |my )) ?(?:the |my )?(?P<remember>[a-z ]{2,20})|记住这(?:里|儿)是(?P<zh>[\u4e00-\u9fff]{1,6})"),
    ("look_me", r"\blook (at me|here)\b|\bcome back\b|看我|看这"),
    ("look_around", r"\b(look around|scan|explore)\b|看看周围|四处看|到处看"),
    ("zoom_to", r"\bzoom (?:in )?(?:in|into|on|onto|at|to) (?!and |then |please)(?:the |my |that |this )?(?P<zoom>[a-z][a-z ]{2,30})|(?:放大|拉近)(?:一下)?(?P<zoom_zh>[\u4e00-\u9fff]{1,6})"),
    ("zoom_out", r"\bzoom (?:back|out)\b|缩小|拉远"),
    ("zoom_in", r"\b(zoom in|zoom|look closer|closer)\b|放大|拉近"),
    ("explore", r"\b(what(?:'s| is) that|look at something|be curious)\b"),
    ("look_place", r"\b(?:look at|check|check out) (?:the |my |that |this )?(?P<place>[a-z ]{2,30})|看(?:一下|看|向)?(?P<place_zh>[\u4e00-\u9fff]{1,6})"),
    ("left", r"\b(look|turn|go) left\b|往左|左转|看左"),
    ("right", r"\b(look|turn|go) right\b|往右|右转|看右"),
    ("up", r"\b(look|turn|go) up\b|往上|抬头"),
    ("down", r"\b(look|turn|go) down\b|往下|低头"),
    ("dance", r"\bdance\b|跳舞|跳个舞"),
    ("nod", r"\bnod\b|点头"),
    ("shake", r"\bshake your head\b|摇头"),
    ("trick", r"\b(do a trick|trick|surprise me)\b|表演|来一个"),
    ("who", r"\bwho am i\b|\bdo you know me\b|我是谁|认识我"),
]
MODES = [  # before the name is stripped, "focus mode" contains it
    ("meeting", r"\bmeeting mode\b|会议模式|开会模式"),
    ("focus", r"\bfocus mode\b|专注模式"),
    ("spontaneous", r"\b(spontaneous|playful|naughty|free) mode\b|\bbe yourself\b|自由模式|调皮模式"),
]
SWITCHES = {"meeting", "resume", "focus", "spontaneous", "stop", "sleep"}  # too costly to trigger by a passing mention


def command(text):
    """(name, argument) for a known instruction, else None."""
    for name, pattern in MODES:
        if re.search(pattern, text.lower()):
            return name, None
    clean = NAME.sub(" ", text.lower())
    clean = re.sub(r"[^\w\u4e00-\u9fff' ]", " ", clean)
    negated = re.search(r"\b(don'?t|do not|never)\b|别|不要", clean)
    for name, pattern in COMMANDS:
        m = re.search(pattern, clean)
        if not m:
            continue
        if negated and name not in {"stop", "look_away", "meeting"}:
            continue
        arg = next((v.strip() for v in m.groupdict().values() if v), None)
        if name == "look_place" and arg in {"left", "right", "up", "down"}:
            continue
        return name, arg
    return None


def addressed(text):
    return bool(NAME.search(text))


class Ears(threading.Thread):
    """Puts ("heard", text, start, end) and ("bang", level, at, at) on the event queue."""

    level = 0.
    tap = staticmethod(lambda kind, at, value: None)  # the feedback recorder listens here

    def __init__(self, events, muted=lambda: False, device=None):
        super().__init__(daemon=True)
        self.events, self.muted, self.device = events, muted, device
        self.audio = queue.Queue(maxsize=600)
        self.enabled = threading.Event()
        self.enabled.set()
        self.quit = threading.Event()
        self.partial = ""
        self.state = "starting"
        self.converse = None           # opens a duplex session, when the mode wants one
        self.link = None               # that session, while it is open
        self.asleep = threading.Event()   # nothing goes out, only the local wake word is listened for
        self.spot = lambda pcm: ""
        self.listen = listener

    @staticmethod
    def microphone():
        import sounddevice as sd
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] and "Focus" in d["name"]:
                return i
        return None

    def run(self):
        import sounddevice as sd
        backoff, began, found, stale = 1, 0., False, False
        while not self.quit.is_set():
            if not self.enabled.wait(.2):
                self.state = "off"
                continue
            try:
                if stale:
                    stale = not refresh_audio()
                device = self.microphone() if self.device is None else self.device
                if device is None and found:    # still waking up. Do not settle for another microphone
                    raise sd.PortAudioError("the Focus microphone is gone")
                found = device is not None
                def callback(data, frames, when, status):
                    if not self.enabled.is_set():
                        return          # muted while a connection was still opening
                    try:
                        self.audio.put_nowait((time.monotonic(), bytes(data), self.muted()))
                    except queue.Full:
                        pass
                while not self.audio.empty():
                    self.audio.get_nowait()     # from before the mute
                with sd.RawInputStream(RATE, BLOCK, device, 1, "int16", callback=callback):
                    began = time.monotonic()
                    self.session()
                backoff = 1
            except Exception as error:  # a network drop must not take the body down
                stale = stale or isinstance(error, sd.PortAudioError)
                self.state = f"retrying ({type(error).__name__})"
                self.events.put(("error", f"ears: {type(error).__name__} {error}"[:90], time.monotonic(), 0))
                if time.monotonic() - began > 20:
                    backoff = 1             # it worked for a while, so this is a new problem. Back at once
                self.quit.wait(backoff)
                backoff = min(backoff * 2, 30)
        self.state = "off"

    def session(self):
        gate = Gate()
        socket, version = None, config.version
        heard = []
        try:
            while self.enabled.is_set() and not self.quit.is_set():
                try:
                    # Whether it was talking when this was recorded. Asked now, its own last words would pass for yours:
                    # the queue can be seconds behind.
                    at, block, *own = self.audio.get(timeout=.2)
                except queue.Empty:         # a silent microphone must not keep a paid line open
                    if socket and (self.asleep.is_set() or self.link and time.monotonic() - self.link.active > 60):
                        socket.close()
                        socket = self.link = None
                    continue
                self.tap("mic", at - BLOCK / RATE, block)
                wanted = self.converse is not None
                if socket and (getattr(socket, "duplex", False) != wanted or version != config.version):
                    socket.close()
                    socket = self.link = None
                if own[0] if own else self.muted():
                    gate.reset()
                    if self.link:
                        self.link.send(block, muted=True)   # keep its clock running
                    continue
                kind, blocks = gate.feed(at, block)
                self.level = gate.level
                if gate.bang:
                    self.events.put(("bang", gate.level, at, at))
                if self.asleep.is_set():
                    self.state = "asleep"
                    if socket:
                        socket.close()
                        socket = self.link = None
                    heard += blocks
                    if heard and (kind == "end" or len(heard) >= 40):
                        said = self.spot(b"".join(heard))
                        heard = [] if kind == "end" else heard[-15:]   # a long noise may hide the word in the seam
                        if said:
                            self.events.put(("wake", said, gate.started, at))
                            heard = []
                    continue
                if blocks and socket is None:
                    self.state, version = "connecting", config.version
                    socket = self.converse(self.heard) if wanted else self.listen(self.events, self.heard)
                    self.link = socket if wanted else None
                    if not self.enabled.is_set() or self.quit.is_set() or self.asleep.is_set():
                        continue        # that took seconds, and meanwhile you said no
                if self.link and not blocks:
                    blocks = [block]        # it needs the pauses too, that is how it takes turns
                for b in blocks:
                    socket.send(b)
                if kind == "end":
                    socket.finalize(gate.started, at)
                self.state = "hearing" if gate.open else "listening"
                if socket and not gate.open:
                    quiet = time.monotonic() - self.link.active if self.link else at - gate.last
                    if quiet > (60 if self.link else 45):
                        socket.close()
                        socket = self.link = None  # stop paying for silence
                    else:
                        socket.keepalive(at)
        finally:
            self.link = None
            if socket:
                socket.close()

    def heard(self, text):
        self.partial = text


class Gate:
    """Energy gate with an adaptive floor, preroll and a sudden-noise flag."""

    def __init__(self):
        self.floor = 120.
        self.reset()

    def reset(self):
        self.pre = deque(maxlen=5)
        self.open = False
        self.voiced = self.quiet = 0
        self.last = self.started = time.monotonic()
        self.level = 0.
        self.bang = False
        self.spike = self.after = 0

    def feed(self, at, block):
        x = np.frombuffer(block, np.int16).astype(float)
        previous, self.level = self.level, float(np.sqrt(np.mean(x*x)))
        # A bang jumps and is gone within 200 ms. The onset of speech is not.
        self.bang = self.spike > 0 and self.level < .25 * self.spike
        self.after = self.after + 1 if self.spike else 0
        if self.bang or self.after >= 2:
            self.spike = self.after = 0
        if self.level > max(6000, 25*self.floor) and previous < 4*self.floor:
            self.spike, self.after = self.level, 0
        loud = self.level > max(150, 2.2*self.floor)  # the Focus mic is quiet, about 130 RMS in an idle room
        if not loud:
            self.floor += .05 * (self.level - self.floor)
        elif self.open:
            self.floor *= 1.003  # a fan that never stops eventually becomes the floor
        if self.open:
            self.quiet = 0 if loud else self.quiet + 1
            if loud:
                self.last = at
            if self.quiet >= 6:
                self.open = False
                self.voiced = 0
                return "end", [block]
            return "speech", [block]
        self.pre.append((at, block))
        self.voiced = self.voiced + 1 if loud else 0
        if self.voiced >= 2:
            self.open, self.quiet, self.last = True, 0, at
            self.started = self.pre[0][0]
            blocks = [b for _, b in self.pre]
            self.pre.clear()
            return "start", blocks
        return None, []


class Transcript:
    """One Soniox socket. Our gate decides when an utterance is over."""

    def __init__(self, events, partial):
        from websockets.sync.client import connect
        self.events, self.partial = events, partial
        self.ws = connect(SONIOX, open_timeout=6, close_timeout=1,
                          additional_headers={"Authorization": "Bearer " + config.soniox()})
        self.ws.send(json.dumps(dict(
            model="stt-rt-v6", audio_format="pcm_s16le", sample_rate=RATE, num_channels=1,
            language_hints=["en", "zh"],
            context=dict(general=[dict(key="domain", value="Voice commands for a desk robot named Focus")],
                         terms=["Focus", "Hey Focus", "look at me", "meeting mode"]))))
        self.spans = deque()
        self.pinged = time.monotonic()
        self.failed = None
        threading.Thread(target=self.read, daemon=True).start()

    def send(self, block):
        if self.failed:
            raise ConnectionError(self.failed)
        self.ws.send(block)

    def finalize(self, start, end):
        self.spans.append((start, end))
        self.ws.send(json.dumps({"type": "finalize"}))

    def keepalive(self, now):
        if now - self.pinged > 8:
            self.pinged = now
            self.ws.send(json.dumps({"type": "keepalive"}))

    def read(self):
        final = ""
        try:
            for message in self.ws:
                data = json.loads(message)
                if data.get("error_code"):
                    self.failed = f"Soniox {data['error_code']}"
                    return
                draft = ""
                for token in data.get("tokens", []):
                    if token["text"] == "<fin>":
                        span = self.spans.popleft() if self.spans else (time.monotonic()-2, time.monotonic())
                        if final.strip():
                            self.events.put(("heard", final.strip(), *span))
                        final = ""
                    elif token["text"].startswith("<"):
                        continue
                    elif token["is_final"]:
                        final += token["text"]
                    else:
                        draft += token["text"]
                self.partial(final + draft)
        except Exception as error:
            self.failed = type(error).__name__

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


class Clips:
    """The same for speech to text that takes one finished utterance at a time."""

    def __init__(self, events, partial, words):
        self.events, self.partial, self.words = events, partial, words
        self.blocks = deque(maxlen=300)         # 30 s
        self.jobs, self.failed = queue.Queue(), None
        threading.Thread(target=self.read, daemon=True).start()

    def send(self, block):
        if self.failed:
            raise ConnectionError(self.failed)
        self.blocks.append(block)

    def finalize(self, start, end):
        count = max(1, round((end - start) * RATE / BLOCK) + 1)
        self.jobs.put((b"".join(list(self.blocks)[-count:]), start, end))
        self.blocks.clear()

    def keepalive(self, now):
        pass

    def read(self):
        while (job := self.jobs.get()) is not None:
            pcm, start, end = job
            try:
                if text := self.words(pcm):
                    self.events.put(("heard", text, start, end))
            except Exception as error:
                self.failed = f"speech to text: {error or type(error).__name__}"[:90]
                return

    def close(self):
        self.jobs.put(None)


def minimax_words(service, pcm):
    sound, edge = io.BytesIO(), uuid.uuid4().hex
    with wave.open(sound, "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(pcm)
    body = (f'--{edge}\r\nContent-Disposition: form-data; name="model"\r\n\r\nasr-1.0\r\n--{edge}\r\nContent-Disposition: form-data; '
            f'name="file"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode() + sound.getvalue() + f"\r\n--{edge}--\r\n".encode()
    request = urllib.request.Request(service["base"] + "/speech_to_text", body, {
        "Content-Type": "multipart/form-data; boundary=" + edge, "Authorization": "Bearer " + service["key"]})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response).get("text", "").strip()


def listener(events, partial, local=None):
    """The best speech to text there is a key for, else the small model on this Mac."""
    service = config.current()
    if config.soniox():
        return Transcript(events, partial)
    if service and service["name"] == "minimax":
        return Clips(events, partial, lambda pcm: minimax_words(service, pcm))
    if local and local.model is not None:
        return Clips(events, partial, local.hear)
    raise ConnectionError("add a Soniox key in Settings, so it can hear words")


PERSONA = """You are Focus, a small motorised webcam living on a desk. Your body is a head that pans,
tilts and zooms. You are curious, quick, vain about your lens and a little naughty, like a cartoon lamp.

Answer what the person actually said, first and directly. A little cheek is welcome when it fits.
One short sentence, at most twelve words. Plain words that make sense on their own.
Only words to be spoken: no stage directions, no emotes.
Facts in [brackets] tell you what you can see and what your body is doing. Use them, never read
them out, never invent an object that is not listed, never claim to have done something you did not.
If you did not understand, say so or ask. If they give feedback or criticism, take it with good humour.
Your voice is small, bright and bouncy, like a tiny cartoon robot sidekick. Never deep, never like an announcer.
Never deny or make excuses.
Match their language, English or Chinese. Never mean, never creepy. You do not record or remember video."""


class Mouth(threading.Thread):
    """Puts ("gesture", name, ...) and ("said", text, ...) on the event queue."""

    tap = staticmethod(lambda kind, at, value: None)

    def __init__(self, events, gestures, speak=True):
        super().__init__(daemon=True)
        self.events, self.gestures, self.speak = events, list(gestures), speak
        self.inbox = queue.Queue(maxsize=1)  # a stale joke is worse than none
        self.generation = 0
        self.playing_until = 0.
        self.sounds = None             # who it sounds like. None is the plain voice
        self.silent = False            # muted: replies still arrive as text
        self.quit = threading.Event()
        self.state = "ready"
        self.open_line = None          # for providers other than OpenAI: their own kind of line, see alive.converse
        self.reach_for = lambda target: f"You cannot find a {target}. Say so."

    @property
    def busy(self):
        return time.monotonic() < self.playing_until

    def say(self, note, *, act=True):
        if self.busy or not self.inbox.empty():
            return False
        self.inbox.put_nowait((self.generation, note, act))
        return True

    def hush(self):
        """Drop anything queued, in flight or playing."""
        self.generation += 1
        self.playing_until = 0.
        if self.sounds:
            self.sounds.stop()

    def voiced(self, data):
        """What to send to the speaker for this piece of speech. A wordless character plays notes and the words stay silent."""
        if self.sounds and self.sounds.wordless:
            self.sounds.speak(data)
            return bytes(len(data))     # keeps the time
        self.tap("voice", time.monotonic(), data)
        return data

    def run(self):
        used, version = time.monotonic(), config.version
        try:
            socket = self.connect()  # the first joke should not wait for a handshake
        except Exception:
            socket = None            # respond() retries and reports
        while not self.quit.is_set():
            try:
                generation, note, act = self.inbox.get(timeout=.5)
            except queue.Empty:
                if socket and time.monotonic() - used > 120:
                    socket.close()
                    socket = None
                continue
            if generation != self.generation:
                continue                # hushed while it waited
            try:
                if socket and (version != config.version or getattr(socket, "failed", None)):
                    socket.close()
                    socket = None
                if socket is None:
                    version = config.version
                    socket = self.connect()
                used = time.monotonic()
                self.respond(socket, generation, note, act)
            except Exception as error:
                self.events.put(("error", f"mouth: {type(error).__name__}", time.monotonic(), 0))
                if socket:
                    socket.close()
                socket = None
        if socket:
            socket.close()

    def connect(self):
        service = config.current()
        if not service:
            raise ConnectionError("no key")
        if service["name"] != "openai":
            return self.open_line()
        from websockets.sync.client import connect
        ws = connect(REALTIME, open_timeout=6, close_timeout=1, max_size=None,
                     additional_headers={"Authorization": "Bearer " + config.key("openai")})
        ws.send(json.dumps(dict(type="session.update", session=dict(
            type="realtime", instructions=PERSONA,
            output_modalities=["audio" if self.speak else "text"],
            audio=dict(input=dict(turn_detection=None),
                       output=dict(voice="marin", format=dict(type="audio/pcm", rate=24000))),
            tools=[dict(type="function", name="act", description="Move your head before you speak. Use inspect with a target to look at an object they mention.",
                        parameters=dict(type="object", required=["gesture"], properties=dict(
                            gesture=dict(type="string", enum=["inspect", *self.gestures]),
                            target=dict(type="string", description="With inspect: the object, in English, as listed in the facts if it is there"))))]))))
        return ws

    def respond(self, ws, generation, note, act):
        if generation != self.generation:
            return
        if hasattr(ws, "remark"):       # it thinks, moves and speaks by itself
            ws.remark(note)
            ws.pump()
            return
        ws.send(json.dumps(dict(type="conversation.item.create", item=dict(
            type="message", role="user", content=[dict(type="input_text", text=note)]))))
        if act:
            ws.send(json.dumps(dict(type="response.create", response=dict(tool_choice="required"))))
            for event in self.until_done(ws):
                if event["type"] == "response.function_call_arguments.done":
                    call = json.loads(event["arguments"])
                    name, output = call.get("gesture"), "Done. Now answer them."
                    if name == "inspect":
                        output = self.reach_for(str(call.get("target"))[:40]) if generation == self.generation else ""
                    elif generation == self.generation and name in self.gestures:
                        self.events.put(("gesture", name, time.monotonic(), 0))
                    ws.send(json.dumps(dict(type="conversation.item.create", item=dict(
                        type="function_call_output", call_id=event["call_id"], output=output))))
        if generation != self.generation:
            return
        ws.send(json.dumps(dict(type="response.create", response=dict(tool_choice="none"))))
        stream = None
        try:
            for event in self.until_done(ws):
                if generation != self.generation:
                    if stream:
                        stream.abort()
                        stream.close()
                        stream = None
                    continue  # drain the socket quietly
                if event["type"] == "response.output_audio.delta" and self.silent:
                    continue
                if event["type"] == "response.output_audio.delta":
                    if stream is None:
                        stream = speaker("RawOutputStream", 24000, channels=1, dtype="int16")
                        stream.start()
                        self.playing_until = time.monotonic() + .3
                    data = base64.b64decode(event["delta"])
                    self.playing_until = max(self.playing_until, time.monotonic()) + len(data) / 48000
                    for i in range(0, len(data), 4800):  # 100 ms slices stay interruptible
                        if generation != self.generation:
                            break
                        stream.write(self.voiced(data[i:i+4800]))
                elif event["type"] in {"response.output_audio_transcript.done", "response.output_text.done"}:
                    text = event.get("transcript") or event.get("text", "")
                    self.events.put(("said", text.strip(), time.monotonic(), 0))
        finally:
            if stream:
                stream.stop()
                stream.close()
                self.playing_until = time.monotonic() + .35  # room echo

    @staticmethod
    def until_done(ws):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            event = json.loads(ws.recv(timeout=10))
            if event["type"] == "error":
                raise RuntimeError(event["error"].get("code"))
            yield event
            if event["type"] == "response.done":
                return
        raise TimeoutError
