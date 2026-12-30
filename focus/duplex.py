"""Always-on conversation. The model hears the room while a session is open and decides when to talk.
Line is what every provider shares, Duplex is OpenAI. Gemini is in gemini.py, everybody else in chat.py.

Ears opens this when the local gate hears something and closes it after a quiet minute,
because it is billed by the minute. No people's names are sent. A picture goes out only as the answer to a tool call, when somebody asked for something.
"""
import base64
import json
import queue
import threading
import time

import numpy as np

from . import config
from .eyes import shrink
from .sounds import CHARACTERS, speaker

PICTURES = 5       # at most for one question. Each is about 30 to 50 KB
LIVE = "wss://api.openai.com/v1/live/sessions"
MODEL, BACKEND, EFFORT = "gpt-live-1.2", "gpt-6-luna", "low"
RATE = 24000
OWED = 15.       # seconds after your words, a remark or a finished look in which it may start to talk

VOICE = """You are Focus, a small motorised webcam living on a desk, talking with the person in front of you.
Your body is a head that pans, tilts and zooms. You are curious, quick, vain about your lens and a little naughty,
like a cartoon lamp. Your voice is small, bright and bouncy, like a tiny cartoon robot sidekick: high pitched, quick, a little giggly.
Never deep, never like a grown-up announcer.

You are always listening, and you need no wake word: judge for yourself whether they are talking to you.
When they are, be good company. When they work, mutter, read aloud, hum, are on the phone or talk to somebody else, stay completely silent.
Never start a conversation and never comment unasked. Unwanted chatter while they work annoys them. If in doubt, stay silent.
Answer what they actually said, in one short sentence, at most fifteen words. Then let them talk. Never fill silence.
Keep the thread. Until a question is really answered, it stays open. If they correct a detail, such as which controller it is,
use the correction and answer the open question again without being asked. Asked to guess, name one concrete guess.
"Turn", "closer", "over there" are about the thing you were just talking about: pass that thing on when you delegate.
Things carry numbers such as #4 to tell them apart. Never say a number aloud, say what it shows or where it is.
A note about your body never replaces an answer you owe.
You sometimes get notes about what your body just did: remark on it in a few playful words.
Be truthful about what you see. Facts arrive as silent context. If something is not in them, you cannot see it. Say so or ask.
You only know which objects are where. How many people there are: always ask the backend to count, the faces in the facts are not a head count. Who is doing what, and anything else you see: ask the backend to look, never guess and never just say you cannot tell.
If they criticise you, take it with good humour. Never mean, never creepy. You do not record or remember video.
Speak the language they speak, English or Chinese.

Backchannel policy: Rare and short.
Interruption policy: Stop at once when they speak. Do not resume the old answer.
Delegation policy:
Backend tools:
- Body: look at or zoom into an object, person or direction, find something, look around, play a gesture or trick, remember a place, zoom out, go to sleep.
- See: answer any question about what is visible: what they hold, wear or do, colours, what is on the wall.
- Web: search for anything current or factual: games, news, products, weather, prices.
- Mode: switch between meeting, focus and spontaneous mode.
- Sound: change who you sound like: Marin, Focus or Duck.
Delegate to the backend when they want you to move, look, find, show, check something out, or change mode or voice,
and whenever the answer depends on what something or somebody looks like, or on the world outside, such as what is popular now.
A guess about something current deserves a search first.
Do not delegate when it is only conversation.
Say your short answer straight away, do not announce that you are checking."""

BODY = """You control the body of a small desk webcam, and you can search the web. Do what the person asked with as few calls as it takes, at once.
You have eyes: look, aim, see and zoom_out return the camera's picture from after the move. Work in a loop: act, study the picture, decide.
Stop as soon as the picture answers the question. Most need one picture, few need more than two, and there is a limit.
If what you need is cut off, hidden, too small or out of view, do not give up and do not ask them: aim at it, zoom, or look around, then check again.
With each picture comes your map of the room, kept by your own motion tracking: where the head points, what is in this picture and at which spot,
and what is out of view and where. pan is degrees right of home, minus is left. tilt is degrees up, minus is down. The map remembers what you no longer see.
Plan with the map, move, then check with the picture. If they disagree the picture is right: things and people move, and labels can be wrong.
turn goes to a pan and tilt: use it to go back to something on the map, or to search a part of the room you have not seen yet.
aim takes a spot in the last picture, x 0 left to 1 right, y 0 top to 1 bottom. Use it for anything you can see but that has no number.
Not in this picture does not mean not in the room: before you say something is not there, look "around" once.
That picture is for people. For a thing without a number call map instead: find it there, read its pan and tilt, and turn there to check.
If a move did not show what you expected, say to yourself why and try another way once. Never repeat the same call.
Judge by the picture, not by the notes or by what you said before. Count people carefully, also cut off, turned away or half hidden ones.
Never guess who somebody is, and never tell anything private about them.
Which game, film, song or product it could be, what is popular, what is new: that is a web search, not a look. The camera cannot know it.
Guess which game they play: search for the most talked about games on that console now, then name one as your guess.
You hear speech, so a request arrives in pieces, with mistakes and corrections. Read the pieces together with the notes below.
"Turn", "turn over there", "go on", "closer", "zoom in", "look at it" name no object: they mean the thing the talk is about. Call look with its number.
Only turn left, right or around when they say that direction and there is nothing they want you to look at.
Things have numbers such as "picture #4". Choose by what it shows and where it is, and call look with "picture #4".
see is a fresh picture without moving. Use it for any question about what is in front of you now.
For anything else current or factual, search the web once. Search for the topic only, never for details about the person or their room.
If they corrected a detail, redo the request that was open with the correction. Asked for a guess, give one concrete guess.
"Check this out" or "look at this" means look with target "this". Use English object names.
A question about what they hold or show means look with target "this". How many people there are, or who is here: see first. If anybody could be out of view, look "around", one picture of both sides.
To turn to somebody, call look with "person #3" from the notes, or "person left", "person right".
After a search, answer in one short sentence with the answer itself, no links.
Afterwards report what you saw in under fifteen words. Never claim more than the picture shows. Never say the numbers aloud."""


def body(notes):
    return BODY + time.strftime("\nToday is %d %B %Y.\n\n") + notes


def one_mind(notes):
    """For a model that both talks and moves the body."""
    character = VOICE.split("\n\nBackchannel policy")[0].replace("when you delegate", "to the tool").replace("the backend", "your tools")
    return f"{character}\n\nYour body:\n{body(notes)}"


def tool(name, description, /, **properties):
    return dict(type="function", name=name, description=description, strict=False,
                parameters=dict(type="object", properties=properties, required=list(properties)))


def tools(gestures):
    return [
        dict(type="web_search"),
        tool("look", "Turn to something, and zoom in on objects. Returns the picture from there. Target: an object with its number such as 'picture #4', somebody such as 'person #3' or 'person left', a remembered place, 'me' for the person, 'this' for what "
             "they are holding up, or left, right, up (also for the sky or the ceiling), down, around.", target=dict(type="string")),
        dict(type="function", name="see", description="Get a fresh picture from your camera without moving.", strict=False, parameters=dict(type="object", properties={})),
        dict(type="function", name="map", description="See your remembered map of the whole room as a picture with pan and tilt lines. To find things, not people.", strict=False,
             parameters=dict(type="object", properties={})),
        dict(type="function", name="turn", description="Point the head at a pan and tilt of the room map. Returns the picture from there.", strict=False,
             parameters=dict(type="object", required=["pan", "tilt"], properties=dict(
                 pan=dict(type="number", description="degrees, right is plus"), tilt=dict(type="number", description="degrees, up is plus")))),
        dict(type="function", name="aim", description="Centre a spot of the last picture, and zoom in on it if you need detail. Returns the new picture.", strict=False,
             parameters=dict(type="object", required=["x", "y"], properties=dict(
                 x=dict(type="number", description="0 left edge, 1 right edge"), y=dict(type="number", description="0 top edge, 1 bottom edge"),
                 zoom=dict(type="boolean", description="also zoom in, to read or recognise something small")))),
        tool("gesture", "Play a body gesture or trick.", name=dict(type="string", enum=list(gestures))),
        tool("remember", "Remember where the head points now under this name.", name=dict(type="string")),
        tool("zoom_out", "Zoom back out."),
        tool("sleep", "Go to sleep. Only when they clearly tell you to sleep or say good night to you."),
        tool("mode", "meeting: off duty. focus: calm and quiet, speaks only when called by name. spontaneous: playful, talks freely.",
             name=dict(type="string", enum=["meeting", "focus", "spontaneous"])),
        tool("character", "Who you sound like. marin: a voice with words, also when they ask for your normal voice or to use words. "
             "focus: chimes and motor sounds. duck: quacks.", name=dict(type="string", enum=list(CHARACTERS))),
    ]


class Line:
    """Same shape as talk.Transcript, so Ears can use either."""

    duplex = True

    def __init__(self, events, partial, mouth, act, facts, gestures, history=(), notes="", listen=None):
        self.events, self.partial, self.mouth, self.act = events, partial, mouth, act
        self.gestures, self.listen = gestures, listen      # listen turns sound into words, for those who cannot hear
        self.failed, self.heard, self.said, self.told = None, "", "", facts
        self.briefed = notes
        self.active = time.monotonic()     # last speech from either side
        self.heard_at = self.said_at = 0.
        self.asked = -99.                  # last time something called for an answer
        self.span = self.active, self.active
        self.lock = threading.Lock()
        self.called = self.complete = False    # it made tool calls, and its turn is over
        self.pictures = 0                  # sent for the question at hand
        self.waiting = 0                   # tool calls still running
        self.next_send = 0.
        self.unheard, self.deaf_since = 0, time.monotonic()    # utterances sent with no transcript coming back
        self.notes = queue.Queue()         # from the loop, which must never wait for the network
        self.sound = queue.Queue()
        self.open(facts, history, notes)
        threading.Thread(target=self.read, daemon=True).start()
        threading.Thread(target=self.play, daemon=True).start()

    def finalize(self, start, end):
        self.active = self.asked = time.monotonic()    # the transcript trails, an answer may beat it
        self.span = start, end
        self.unheard += 1
        if not self.waiting:
            self.pictures = 0

    def flush(self, now):
        """File what was said once the words stop coming. They trail the sound by a second or more."""
        if self.heard.strip() and now - self.heard_at > 1.3:
            text, self.heard = self.heard.strip(), ""
            self.partial("")
            self.events.put(("chat", text, *self.span))

    def keepalive(self, now):
        pass

    def owed(self, now):
        """Speak only when spoken to. The model does not always keep to that, so this does."""
        return bool(self.waiting) or now - self.asked < OWED or now - self.said_at < 2     # or it is mid-sentence

    def play(self):
        stream, last, generation = None, 0., self.mouth.generation
        try:
            while True:
                try:
                    data = self.sound.get(timeout=.25)
                except queue.Empty:
                    data = b""
                if data is None:
                    break
                now = time.monotonic()
                self.flush(now)
                if generation != self.mouth.generation:    # hushed: drop what is queued
                    generation = self.mouth.generation
                    while not self.sound.empty():
                        if self.sound.get_nowait() is None:
                            return
                    self.said = ""
                    continue
                loud = len(data) and np.abs(np.frombuffer(data, np.int16)).max() > 200
                if loud:
                    last = now
                if self.mouth.silent:
                    data = b""
                if now - last < .5 and data:
                    if stream is None:
                        stream = speaker("RawOutputStream", RATE, channels=1, dtype="int16", latency="low")
                        stream.start()
                    self.mouth.playing_until = now + len(data)/2/RATE + .45   # and the echo of the room
                    stream.write(self.mouth.voiced(data))
                elif self.said.strip() and now - max(last, self.said_at) > 1.3:
                    text, self.said = self.said.strip(), ""
                    self.events.put(("said", text, now, 0))
        except Exception as error:
            self.failed = self.failed or type(error).__name__
        finally:
            if stream:
                stream.stop()
                stream.close()

    def pump(self):
        """Send what waits in notes, when no sound is coming that would carry it."""

    def alive_check(self):
        # Coughs and toys open the gate too, so be slow to call it deaf, and never hang up in the middle of an answer.
        now = time.monotonic()
        if self.unheard >= 6 and now - self.deaf_since > 40 and not self.waiting and now - self.said_at > 10:
            self.failed = self.failed or "it stopped listening"
        if self.failed:
            raise ConnectionError(self.failed)

    def look_up(self, name, arguments):
        """Carry out one tool call: what to say about it, and a small picture or None."""
        try:
            result = self.act(name, arguments)
        except Exception as error:
            result = f"That did not work ({type(error).__name__})."
        if isinstance(result, str):
            return result, None
        text, frame = result
        self.pictures += 1
        if frame is None or self.pictures > PICTURES:
            return text + " No more pictures for this question. Answer from the ones you have.", None
        return text, shrink(frame, 768 if frame.shape[1] < 2 * frame.shape[0] else 1200)


class Duplex(Line):
    """OpenAI's GPT-Live."""

    def open(self, facts, history, notes):
        from websockets.sync.client import connect
        self.ws = connect(LIVE, open_timeout=6, close_timeout=1, max_size=None, ping_interval=6, ping_timeout=8,
                          additional_headers={"Authorization": "Bearer " + config.key("openai")})
        try:
            self.put(type="session.start", session=dict(
                model=MODEL, instructions=VOICE + time.strftime("\n\nToday is %d %B %Y. Right now: ") + facts, speech_eagerness="high",
                input=[dict(type="message", role=role, content=[dict(
                    type="input_text" if role == "user" else "output_text", text=text)]) for role, text in history],
                audio=dict(format=dict(type="audio/pcm", rate=RATE), output=dict(voice="marin")),
                delegation=dict(type="responses", responses=dict(
                    model=BACKEND, instructions=body(notes), tools=tools(self.gestures), tool_choice="auto", reasoning=dict(effort=EFFORT)))))
            while True:
                event = json.loads(self.ws.recv(timeout=8))
                if event["type"] == "error":
                    raise ConnectionError(event["error"].get("code") or event["error"].get("message"))
                if event["type"] == "session.started":
                    break
        except BaseException:
            self.ws.close()             # or every retry leaves one open
            raise

    def put(self, **event):
        with self.lock:
            self.ws.send(json.dumps(event))

    def send(self, block, muted=False):
        self.alive_check()
        while not self.notes.empty():
            self.put(**self.notes.get_nowait())
        x = np.frombuffer(block, np.int16)
        if muted:
            # ponytail: no echo cancelling, so it is deaf while it talks. Its lines are short.
            x = np.zeros_like(x)
        # What piled up while connecting goes out a little faster than real time. 1.6 times was refused in a long talk.
        time.sleep(max(0, self.next_send - time.monotonic()))
        self.next_send = time.monotonic() + len(x)/16000/1.25
        n = len(x) * 3 // 2                # 16 to 24 kHz
        x = np.interp(np.arange(n) * 2/3, np.arange(len(x)), x).astype(np.int16)
        self.put(type="session.input_audio.append", audio=base64.b64encode(x.tobytes()).decode())

    def tell(self, facts):
        """Silent context, only when something changed."""
        if facts != self.told:
            self.told = facts
            self.notes.put(dict(type="session.thinking.append", delegation_id=None, content=facts[:1500]))

    def brief(self, notes):
        """What the part that moves the body should know. It does not hear the conversation the way the voice does."""
        if notes != self.briefed:
            self.briefed = notes
            self.notes.put(dict(type="session.update", session=dict(delegation=dict(type="responses", responses=dict(instructions=body(notes))))))

    def remark(self, note):
        if self.failed:
            raise ConnectionError(self.failed)
        self.active = self.asked = time.monotonic()
        self.notes.put(dict(type="session.commentary.append", delegation_id=None, content=note[:600]))

    def run(self, item):
        result, small = self.look_up(item["name"], json.loads(item["arguments"] or "{}"))
        if small:
            result = [dict(type="input_text", text=result),
                      dict(type="input_image", image_url="data:image/jpeg;base64," + base64.b64encode(small).decode())]
        try:
            self.put(type="response.item.create", item=dict(
                type="function_call_output", call_id=item["call_id"], output=result))
            with self.lock:
                self.waiting -= 1
                self.asked = time.monotonic()
            self.go_on()
        except Exception as error:
            self.failed = self.failed or type(error).__name__

    def go_on(self):
        """Ask for the next step once every call of the last one is answered. It may make several, and sooner is an error."""
        with self.lock:
            ready = self.called and self.complete and not self.waiting
            if ready:
                self.called = False
        if ready:
            self.put(type="response.create")

    def read(self):
        try:
            for message in self.ws:
                e = json.loads(message)
                kind = e["type"]
                if kind.startswith("session.output_") and kind.endswith(".delta") and not self.owed(time.monotonic()):
                    continue            # and it does not keep the paid line open either
                if kind == "session.output_audio.delta":
                    self.sound.put(base64.b64decode(e["delta"]))
                elif kind == "session.input_transcript.delta":
                    self.heard += e["delta"]
                    self.unheard, self.deaf_since = 0, time.monotonic()
                    self.heard_at = self.active = self.asked = time.monotonic()
                    self.partial(self.heard)
                elif kind == "session.output_transcript.delta":
                    self.said += e["delta"]
                    self.said_at = self.active = time.monotonic()
                elif kind == "response.event":
                    inner = e["event"]
                    item = inner.get("item") or {}
                    if inner["type"] == "response.output_item.added" and item.get("type") == "web_search_call":
                        self.events.put(("searching", None, time.monotonic(), 0))
                    if inner["type"] == "response.output_item.done" and item.get("type") == "function_call":
                        with self.lock:
                            self.waiting += 1
                            self.called, self.complete = True, False
                        threading.Thread(target=self.run, args=(item,), daemon=True).start()   # looking takes seconds
                    if inner["type"] in {"response.completed", "response.incomplete", "response.failed"}:
                        self.complete = True
                        self.go_on()
                elif kind == "error":
                    code = e["error"].get("code")
                    self.events.put(("error", f"live voice: {code}", time.monotonic(), 0))
                    if "rate_limit" in str(code):   # it stays deaf after this. A fresh line hears again
                        self.failed = "refused the sound"
                elif kind == "session.closed":
                    break
        except Exception as error:
            self.failed = self.failed or type(error).__name__
        self.failed = self.failed or "closed"
        self.sound.put(None)

    def close(self):
        try:
            self.put(type="session.close")
            time.sleep(.1)
        except Exception:
            pass
        finally:
            self.ws.close()             # hanging up ends the bill, with or without a goodbye
        self.failed = self.failed or "closed"
        self.sound.put(None)
