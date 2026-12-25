"""Focus, awake. One loop: see, place it in the room, decide, move.

Only this loop talks to Studio. Ears and mouth are threads that post events. Every move
is a relative command that ends by itself, so a crash cannot leave the head turning.
"""
from collections import deque
from dataclasses import dataclass
import base64
import os
import queue
import random
import signal
import threading
import time

import cv2
import numpy as np

from .actions import ACTIONS
from .calls import Calls
from .feedback import LIMIT, Recorder
from .panorama import Panorama
from .people import People
from .slam import Map
from .studio import MEETING, Studio
from .talk import Ears, Mouth, addressed, command

LATENCY = .33  # command to visible motion, measured. Holds are what a viewer sees.

# Poses relative to where the gesture began: pan, tilt, hold after arrival.
MOVES = {
    "nod": ((0, 6, 0), (0, -2, 0), (0, 4, 0), (0, 0, 0)),
    "shake": ((-6, 0, 0), (7, 0, 0), (-5, 0, 0), (0, 0, 0)),
    "dance": ((-9, -3, 0), (9, -3, 0), (-9, 4, 0), (9, 4, 0), (0, -5, .2), (0, 0, 0)),
    "sulk": ((-24, 9, 2.4), (-12, 6, .6), (-24, 9, 1.2), (0, 0, 0)),
    "startle": ((0, -7, .25), (0, 0, 0)),
    "curious": ((5, -3, .5), (-4, 3, .5), (0, 0, 0)),
    "sigh": ((0, -4, .3), (0, 9, 1.2), (0, 0, 0)),
}


def absolute(action):
    """The rehearsed relative actions, as poses relative to the start."""
    at, out = [0, 0], []
    for beat in ACTIONS[action]:
        at[int(beat.tilt)] += beat.degrees
        out.append((*at, beat.hold))
    return tuple(out)


MOVES |= {name: absolute(name) for name in ACTIONS}


@dataclass
class Step:
    target: object  # pose, or a function returning one when the step begins
    hold: float = 0.
    name: str = ""


class Neck:
    """Closed-loop pointing. The map says where we are, the motor only takes orders."""

    def __init__(self, studio, room, reach=(60, 22)):
        self.studio, self.room, self.reach = studio, room, np.array(reach, float)
        self.busy_until = self.began = 0.
        self.start = self.end = np.zeros(2)
        self.confirmed = 0
        self.goal = None

    def moving(self, now):
        return now < self.busy_until

    def arrived(self, now):
        """End the wait early once the room confirms the pose twice."""
        close = (self.room.tracked and now - self.began > .5
                 and np.linalg.norm(self.room.pose - self.end) < 1.5)
        self.confirmed = self.confirmed + 1 if close else 0
        if self.confirmed >= 2:
            self.busy_until = min(self.busy_until, now)

    def reads_as(self, target, now):
        """The main move toward this target is over, only a trim is left."""
        return bool(self.goal is not None and not self.moving(now) and np.array_equal(self.goal, target)
                    and np.linalg.norm(np.clip(target, -self.reach, self.reach) - self.room.pose) < 7)

    def expected(self, now):
        """Dead reckoning for frames where the room is unrecognisable."""
        if now >= self.busy_until:
            return self.end.copy()
        run = max(self.busy_until - self.began - .5, .05)
        return self.start + (self.end - self.start) * np.clip((now - self.began - .4) / run, 0, 1)

    def aim(self, target, now, dead=2., speed=60):
        """One axis per command, larger error first. True once on target."""
        if self.moving(now):
            return False
        goal, target = target, np.clip(target, -self.reach, self.reach)
        error = target - self.room.pose
        axis = int(abs(error[1]) > abs(error[0]))
        if abs(error[axis]) <= dead:
            return True
        # ponytail: cap one step at 45 degrees so vision checks long trips on the way
        degrees = float(np.clip(error[axis], -45, 45))
        way = (("left", "right"), ("up", "down"))[axis][degrees > 0]
        self.studio.call("move_gimbal", direction=way, angle=round(abs(degrees), 1),
                         type="relative", speed=speed, timeout=4000)
        self.start = self.room.pose.copy()
        self.end = self.start.copy()
        self.end[axis] += degrees
        self.goal = np.array(goal, float)
        self.began, self.busy_until = now, now + .55 + abs(degrees) / 38
        return False


class Mood:
    def __init__(self, now, mischief=.6):
        self.mischief, self.energy, self.updated = mischief, .7, now

    def tick(self, now, company):
        dt, self.updated = now - self.updated, now
        goal = .75 if company else .1
        self.energy += (goal - self.energy) * min(dt / (30 if company else 60), 1)

    def bump(self, amount):
        self.energy = min(1, self.energy + amount)

    @property
    def word(self):
        return ("asleep" if self.energy < .2 else "drowsy" if self.energy < .4
                else "curious" if self.energy < .7 else "playful" if self.mischief < .8 else "naughty")


class Brain:
    """Decisions only. No devices, so tests can drive it with a fake clock."""

    def __init__(self, room, people, now, *, rng=None, mischief=.6, say=None, reel=False, side=-1):
        self.room, self.people = room, people
        self.rng = rng or random.Random()
        self.mood = Mood(now, mischief)
        self.say = say or (lambda note, act=False: False)
        self.steps, self.current, self.arrived = deque(), None, None
        self.playing = None
        self.focus = None              # id of the person we care about
        self.reel, self.side = reel, side
        self.stage = "innocent"        # reel only
        self.stage_at = now
        self.frozen = self.asleep = False
        self.next_whim = now + 12
        self.next_catch = now + 3
        self.next_startle = now
        self.glance = None
        self.glance_until = 0.
        self.last_company = now
        self.listening_until = 0.
        self.log = deque(maxlen=40)
        self.watcher = lambda kind, now, text: None
        self.note(now, "awake")

    def note(self, now, text):
        self.log.append((now, text))
        self.watcher("log", now, text)
        print(f"  {text}", flush=True)

    # Performing

    def play(self, name, now, anchor=None):
        base = np.array(self.room.pose if anchor is None else anchor, float)
        side = self.rng.choice((-1, 1)) if name not in ("nod", "startle", "sigh") else 1
        self.steps = deque(Step(base + [side*pan, tilt], hold, name) for pan, tilt, hold in MOVES[name])
        self.current, self.playing = None, name
        self.note(now, f"plays {name}")

    def caught(self, person, now):
        """They looked. Pretend nothing happened, wait a second, look again."""
        home = np.array(self.room.places["home"], float)
        if not self.reel and np.linalg.norm(home - person.at) < 12:
            home = person.at + [self.side * 16, 5]
            self.side = -self.side
        back = lambda: person.at
        self.steps = deque([Step(home, 1.0, "innocent"),
                            Step(lambda: home + .45 * (person.at - home), .25, "peek"),
                            Step(back, .8, "look again")])
        self.current, self.playing = None, "caught"
        self.note(now, "caught staring, hides")
        if not self.reel and self.rng.random() < .6:
            self.say("[they just caught you staring at them. you snapped away and act innocent]")

    def cancel(self):
        self.steps.clear()
        self.current = self.playing = None

    def perform(self, now, on_target):
        """Advance the running gesture. Returns the pose to hold, or None when idle."""
        if self.current is None:
            if not self.steps:
                self.playing = None
                return None
            self.current, self.arrived = self.steps.popleft(), None
            self.goal = np.array(self.current.target() if callable(self.current.target)
                                 else self.current.target, float)
            return self.goal
        if self.arrived is None and on_target:
            self.arrived = now
        if self.arrived is not None and now - self.arrived >= self.current.hold - LATENCY:
            self.current = None
            return self.perform(now, False)
        return self.goal

    # Attention

    def person(self, now, within=6.):
        """Stay with whoever has our attention, else a talker, a looker, or the nearest."""
        near = [p for p in self.people.tracks if now - p.seen < within]
        kept = next((p for p in near if p.id == self.focus), None)
        if kept and now - kept.seen < 2:
            return kept
        best = max(near, key=lambda p: (now - p.seen < .7, p.looking, p.box[2]), default=None)
        self.focus = best.id if best else None
        return best

    def lead(self, person, now):
        """Aim where they will be when the head gets there."""
        ahead = .5 + abs(person.at[0] - self.room.pose[0]) / 40
        drift = person.velocity if abs(person.velocity) > 5 else 0
        # Once lost, trust the last direction for a moment only.
        return person.at + [np.clip(drift * (ahead + min(now - person.seen, .8)), -30, 30), 0]

    def follow(self, person, now):
        target = self.lead(person, now)
        error = np.abs(target - self.room.pose)
        return target if error[0] > 7 or error[1] > 6 else None

    # Events

    def hear(self, text, start, end, now, talk=False):
        """Pair the voice with a face, then act on it. Returns a mode change or None."""
        speaker = self.people.speaker(start, end, now)
        to_me = addressed(text) or now < self.listening_until or bool(speaker and speaker.looking)
        found = command(text)
        words = len(text.split()) + sum("\u4e00" <= c <= "\u9fff" for c in text) // 2
        urgent = found and found[0] in {"stop", "meeting"} and words <= 4
        if not (to_me or urgent):
            self.note(now, "overhears something not meant for it")
            return None
        self.mood.bump(.15)
        self.last_company = now
        self.listening_until = now + 8
        if speaker:
            self.focus = speaker.id
        who = speaker.name if speaker else None
        self.note(now, f"hears {who or 'someone'}: {text}")
        if self.people.known and who == "stranger" and not urgent:
            self.play("shake", now)
            self.say("[a stranger gives you an order. politely refuse, you only obey your friend]")
            return None
        if found:
            return self.obey(*found, now, speaker)
        if self.asleep or self.frozen:
            return None
        if talk and self.say(text, act=True):
            return None
        self.play("curious", now)

    def obey(self, name, arg, now, speaker=None):
        if name in {"meeting", "resume"}:
            self.cancel()
            self.frozen = self.asleep = False
            return name
        if name == "stop":
            self.cancel()
            self.frozen = True
            self.note(now, "freezes until told otherwise")
            return "stop"
        self.frozen = self.asleep = False
        pose = self.room.pose.copy()
        turn = dict(left=(-25, 0), right=(25, 0), up=(0, -10), down=(0, 10)).get(name)
        if turn:
            self.look(pose + turn, now, 4)
        elif name == "look_me":
            self.glance = None
            seen = speaker or self.person(now, 20)
            self.look(seen.at if seen else self.room.places["home"], now, 3)
        elif name == "look_around":
            self.wander(now)
        elif name == "look_away":
            self.play("sulk", now)
            self.next_catch = now + 20
            self.say("[you were told to stop staring. sulk]")
        elif name == "remember":
            self.room.places[arg] = pose
            self.note(now, f"remembers {arg} at {pose.round()}")
            self.play("nod", now)
        elif name == "look_place":
            place = next((v for k, v in self.room.places.items() if arg and (k in arg or arg in k)), None)
            if place is None:
                self.play("shake", now)
                self.say("[you were asked to look at something you have never been shown]")
            else:
                self.look(place, now, 4)
        elif name == "sleep":
            self.sleep(now)
        elif name == "who":
            known = speaker and speaker.name not in {None, "stranger"}
            self.play("nod" if known else "curious", now)
            self.say("[your best friend asks whether you know them. you do]" if known
                     else "[someone you have not been introduced to asks who they are]")
        elif name == "trick":
            self.play(self.rng.choice(("double-take", "busy", "who-me", "dare", "dance")), now)
        else:
            self.play(name, now)
        return None

    def look(self, target, now, seconds):
        self.cancel()
        self.glance, self.glance_until = np.array(target, float), now + seconds

    def bang(self, now):
        if now < self.next_startle or self.frozen or self.reel:
            return
        self.next_startle = now + 15
        self.asleep = False
        self.mood.bump(.3)
        self.play("startle", now)

    def wander(self, now):
        """Look somewhere we have already mapped, away from here."""
        spots = [k.pose for k in self.room.frames
                 if np.linalg.norm(k.pose - self.room.pose) > 10] or [self.room.places["home"]]
        self.look(self.rng.choice(spots), now, self.rng.uniform(1.2, 3))

    def sleep(self, now):
        self.cancel()
        self.asleep, self.mood.energy = True, .1
        self.note(now, "dozes off")
        self.look(np.array(self.room.places["home"]) + [0, 14], now, 2)

    def whim(self, person, now):
        """Something nobody asked for."""
        pace = .5 + self.mood.mischief * self.mood.energy
        self.next_whim = now + self.rng.uniform(9, 24) / pace
        if person is None:
            if now - self.last_company > 90:
                return self.sleep(now)
            if self.rng.random() < .25:
                return self.play("sigh", now)
            return self.wander(now)
        if person.looking:
            choice = self.rng.choice(("dare", "who-me", "curious", "nod"))
        else:
            choice = self.rng.choice(("curious", "busy", "wander", "double-take"))
        return self.wander(now) if choice == "wander" else self.play(choice, now, person.at)

    # The decision, once per frame

    def tick(self, now, on_target, arrivals=()):
        visible = [p for p in self.people.tracks if now - p.seen < .7]
        self.mood.tick(now, bool(visible))
        if visible:
            self.last_company = now
        if self.frozen:
            return None
        if self.reel:
            return self.direct(now, on_target)
        if self.asleep:
            if not visible:
                return self.glance if now < self.glance_until else None
            self.asleep = False
            self.mood.bump(.4)
            self.note(now, "wakes up, someone is here")
            self.play("double-take", now, visible[0].at)
        person = self.person(now)
        for p in arrivals:
            if self.playing is None and now - p.born < .5 and not self.glance_active(now):
                self.note(now, f"notices person {p.id}")
                self.next_whim = max(self.next_whim, now + 6)
        if self.playing:
            goal = self.perform(now, on_target)
            if goal is not None:
                return goal
            self.next_whim = max(self.next_whim, now + 5)
        if self.glance_active(now):
            return self.glance
        self.glance = None
        if person:
            if (person.looking and person.turned_away and now >= self.next_catch
                    and now - person.seen < .4 and np.linalg.norm(person.at - self.room.pose) < 16):
                person.turned_away = False
                self.next_catch = now + self.rng.uniform(14, 40) / (.4 + self.mood.mischief)
                self.caught(person, now)
                return self.perform(now, False)
            if now >= self.next_whim and now - person.seen < 1 and abs(person.velocity) < 8:
                self.whim(person, now)
                return None
            return self.follow(person, now)
        if now >= self.next_whim:
            self.whim(None, now)
        elif now - self.last_company > 8 and np.linalg.norm(self.room.pose - self.room.places["home"]) > 5:
            return self.room.places["home"]
        return None

    def glance_active(self, now):
        return self.glance is not None and now < self.glance_until

    def direct(self, now, on_target):
        """The filmed gag. Still, follow, caught, one second, look again. Then re-arm."""
        person = self.person(now)
        home = np.array(self.room.places["home"], float)
        since = now - self.stage_at

        def go(stage):
            self.stage, self.stage_at = stage, now
            self.note(now, f"reel: {stage}")
        if self.stage == "innocent":
            # Hold perfectly still until they are clearly walking past.
            if person and now - person.seen < .4 and now - person.born > .3 and since > 1.5 and (
                    abs(person.at[0] - home[0]) > 14 or abs(person.velocity) > 9 and abs(person.at[0] - home[0]) > 5):
                go("follow")
            return home if not on_target else None
        if self.stage == "follow":
            if person and person.looking and since > 1 and now - person.looking_since > .1 \
                    and np.linalg.norm(person.at - home) > 10:
                go("caught")
                self.caught(person, now)
                return self.perform(now, False)
            if person is None:
                go("innocent")
                return home
            return self.follow(person, now)
        if self.stage == "caught":
            goal = self.perform(now, on_target)
            if goal is None:
                go("cut")
            return goal
        if since > 6:  # hold the last look for the punch-in, then reset for another take
            go("innocent")
            return home
        return self.follow(person, now) if person else None


class Alive:
    def __init__(self, studio, *, ears=False, speak=False, brain=True, mischief=.6, reel=False,
                 reach=60, watch_calls=True):
        self.s = studio
        self.room = Map()
        self.panorama = Panorama()
        self.room.on_keyframe = lambda frame, pose, boxes: self.panorama.add(frame, pose, self.room.focal, boxes)
        self.live = None               # one consistent (frame, pose, matches) for the panel
        self.ready = False
        self.boot = f"{time.time():.0f}"
        self.people = People()
        self.neck = Neck(studio, self.room, (reach, 22))
        self.events = queue.Queue()
        self.mouth = Mouth(self.events, [g for g in MOVES if g != "classic"], speak) if speak or (ears and brain) else None
        self.ears = Ears(self.events, muted=lambda: bool(self.mouth and self.mouth.busy)) if ears else None
        self.recorder = Recorder()
        for part in (self.ears, self.mouth):
            if part:
                part.tap = self.recorder.add
        self.calls = Calls() if watch_calls else None
        self.options = dict(mischief=mischief, reel=reel)
        self.brain = None
        self.gate, self.gate_at, self.clear_since = None, 0., None
        self.call = None
        self.held = False              # meeting asked for by voice or panel
        self.lost_since = None
        self.frame = None
        self.fps = 0.
        self.stopping = threading.Event()

    # Sensing

    def snapshot(self):
        data = self.s.raw("capture_snapshot", return_image=True, save_to_disk=False)
        image = next(i["data"] for i in data["content"] if i["type"] == "image")
        frame = cv2.imdecode(np.frombuffer(base64.b64decode(image), np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise RuntimeError("Empty camera frame")
        return cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)

    def status(self):
        """Why we should not be performing right now, or None."""
        now = time.monotonic()
        s = self.s.call("get_device_status")
        if not s["device_connected"] or s["is_upgrading"]:
            return "disconnected"
        if s["privacy_mode_active"] is not False:
            return "private"
        if now - self.gate_at > .5:
            self.gate_at = now
            self.call = self.calls.active() if self.calls else None
        if MEETING.exists() or self.held or self.call or s["virtual_camera_enabled"]:
            return "meeting"
        if not s["preview_enabled"]:
            return "preview off"
        # We always leave the camera in manual. Anything else is a hand on the controls.
        if self.gate is None and s["current_mode"] != "manual":
            return "taken over"
        return None

    def enter(self, gate, now):
        """Go normal. Quiet first, then hand the camera to Studio's own tracking."""
        self.gate, self.clear_since = gate, None
        if self.ears:
            self.ears.enabled.clear()   # call audio never leaves this Mac through us
        if self.mouth:
            self.mouth.hush()
        self.brain.cancel()
        self.brain.note(now, f"{gate}{f' ({self.call})' if gate == 'meeting' and self.call else ''}: behaving")
        self.frame = self.live = None
        if gate == "meeting":
            self.s.command("stop_move_gimbal")
            self.s.command("set_ai_tracking", enabled=True, framing="head", speed="slow")

    def leave(self, now):
        self.s.command("set_control_mode", mode="manual")
        self.gate = None
        self.room.tracked = False       # Studio moved the head, so find ourselves again
        if self.ears:
            self.ears.enabled.set()
        self.brain.next_whim = now + 6
        self.brain.note(now, "off duty, back to mischief")
        self.brain.play("sigh", now)

    def waiting(self, gate, now):
        """While gated. Leave only after four clear seconds, so call apps can reconnect."""
        if gate == self.gate:
            self.clear_since = None
        elif gate == "meeting" or gate is not None:
            self.enter(gate, now)
        elif self.gate != "taken over":
            self.clear_since = self.clear_since or now
            if now - self.clear_since > 4:
                self.leave(now)

    def see(self, now, guess=None, still=True):
        self.frame = self.snapshot()
        faces = self.people.detect(self.frame)
        self.room.update(self.frame, [f[:4] for f in faces], guess, still)
        self.live = self.frame, self.room.pose.copy(), self.room.matched[:120]
        arrived = self.people.update(self.frame, faces, self.room.pose, self.room.focal, now)
        return faces, arrived

    # Waking up

    def wake(self, span=30):
        """Move around, learn the room, come home, nod."""
        print("Waking up · clear the space around the head", flush=True)
        end = time.monotonic() + .6
        while time.monotonic() < end:
            first = self.snapshot()
        gray = cv2.cvtColor(first, cv2.COLOR_BGR2GRAY)
        boxes = [f[:4] for f in self.people.detect(first)]
        before = self.room.extract(gray, boxes)
        self.brain = Brain(self.room, self.people, time.monotonic(), say=self.say, **self.options)
        # One known pan sets the scale, then the map starts from scratch.
        self.move(10, 0)
        second = self.snapshot()
        after = self.room.extract(cv2.cvtColor(second, cv2.COLOR_BGR2GRAY),
                                  [f[:4] for f in self.people.detect(second)])
        good = before[1] is not None and after[1] is not None and self.room.calibrate(before, after, 10)
        print(f"Scale · {'measured' if good else 'default'}, {np.tan(np.radians(1))*self.room.focal:.1f} px per degree")
        self.room.reset()
        self.panorama.__init__()
        self.neck.end = np.array([10., 0.])
        self.room.pose = self.neck.end.copy()
        self.see(time.monotonic(), self.neck.end)
        # Small steps outward so that every view overlaps the last one.
        for pan, tilt in [(0, 0), *[(a, 0) for a in range(-12, -span-1, -12)], (-14, -9), (14, -9),
                          *[(a, 0) for a in range(12, span+1, 12)], (0, 9), (0, 0)]:
            self.travel((pan, tilt))
        error = float(np.linalg.norm(self.room.pose))
        if len(self.room.frames) < 3 or not self.room.tracked:
            raise RuntimeError("Could not learn the room. Add light or texture in view and retry.")
        print(f"Ready · {len(self.room.frames)} views mapped, back home within {error:.1f}°", flush=True)
        self.brain.next_whim = time.monotonic() + 10
        self.ready = True

    def move(self, degrees, axis):
        self.s.call("move_gimbal", direction=(("left", "right"), ("up", "down"))[axis][degrees > 0],
                    angle=abs(degrees), type="relative", speed=60, timeout=4000)
        end = time.monotonic() + .55 + abs(degrees) / 38 + .15
        while time.monotonic() < end:
            time.sleep(.05)
            if self.stopping.is_set():
                raise KeyboardInterrupt

    def travel(self, target, timeout=6):
        """Blocking move used only for the scan. Still checks for calls and hands."""
        end = time.monotonic() + timeout
        last = None
        while time.monotonic() < end:
            if self.stopping.is_set():
                raise KeyboardInterrupt
            if reason := self.status():
                raise RuntimeError(f"Scan ended: {reason}")
            now = time.monotonic()
            moving = self.neck.moving(now)
            self.see(now, self.neck.expected(now), False)
            if moving or not self.room.tracked:
                last = None
                continue
            # Two still frames must agree. One may have been in flight from before the move.
            settled = last is not None and np.linalg.norm(self.room.pose - last) < 1
            last = self.room.pose.copy()
            if settled:
                self.see(now, last, True)
                if self.neck.aim(target, now, dead=2.5):
                    return
                last = None
        print(f"  skipped view {target}", flush=True)

    def say(self, note, act=False):
        return bool(self.mouth and self.mouth.speak and self.mouth.say(note, act=act))

    def think(self, text, act=True):
        return bool(self.mouth and self.mouth.say(text, act=act))

    # Events from ears, mouth and the panel

    def handle(self, now):
        while True:
            try:
                kind, value, start, end = self.events.get_nowait()
            except queue.Empty:
                return
            if kind == "feedback":
                self.feedback(*value, now)
                continue
            if kind in {"heard", "said", "bang", "gesture", "panel"}:
                # Filed when spoken, not when the transcript arrived.
                self.recorder.add({"heard": "you", "said": "focus"}.get(kind, kind), start,
                                  f"{value!r}, transcribed {now - end:.1f} s after you finished" if kind == "heard" else repr(value))
            if kind == "error":
                self.brain.note(now, value)
            elif kind == "said":
                self.brain.note(now, f"says: {value}")
            elif kind == "panel":
                self.change(value[0] if value[0] in {"meeting", "resume"} else
                            None if self.gate else self.brain.obey(*value, now), now)
            elif self.gate:
                continue
            elif kind == "bang":
                self.brain.bang(now)
            elif kind == "gesture" and not self.brain.frozen:
                self.brain.play(value, now)
            elif kind == "heard":
                think = self.brain.say
                self.brain.say = self.think if self.mouth else think
                try:
                    mode = self.brain.hear(value, start, end, now, talk=bool(self.mouth))
                finally:
                    self.brain.say = think
                self.change(mode, now)

    def feedback(self, action, note, now):
        if action == "start" and not self.gate:   # never during a call
            self.recorder.start(now)
            self.brain.watcher = self.recorder.add
        elif action == "send":
            self.recorder.send(now, note)
        elif action == "cancel":
            self.recorder.cancel()

    def change(self, mode, now):
        if mode == "stop":
            if self.mouth:
                self.mouth.hush()
            if not self.gate:
                self.s.call("stop_move_gimbal")
                self.neck.end = self.room.pose.copy()
        elif mode == "meeting":
            self.held = True
        elif mode == "resume":
            self.held = False
            MEETING.unlink(missing_ok=True)
            if self.gate == "taken over":
                self.leave(now)

    # The loop

    def tick(self):
        now = time.monotonic()
        gate = self.status()
        self.handle(now)
        if self.gate:
            self.waiting(gate, now)
            time.sleep(.2)
            return
        if gate or self.held:
            self.enter(gate or "meeting", now)
            return
        moving = self.neck.moving(now)
        _, arrived = self.see(now, self.neck.expected(now), not moving)
        now = time.monotonic()
        self.neck.arrived(now)
        self.recorder.add("frame", now, self.frame)
        self.moved_base(now, moving)
        target = self.brain.tick(now, self.on_target, arrived)
        self.on_target = False
        if target is not None:
            # A hold starts once the pose reads. The small second-axis trim overlaps it.
            near = self.neck.reads_as(target, now)
            self.on_target = self.neck.aim(target, now) or near
        if self.recorder.on:
            b = self.brain
            self.recorder.add("state", now, dict(
                pose=self.room.pose.round(1).tolist(), tracked=self.room.tracked, moving=self.neck.moving(now),
                target=None if target is None else np.round(target, 1).tolist(), playing=b.playing, frozen=b.frozen,
                people=[dict(id=p.id, name=p.name, at=p.at.round(1).tolist(), looking=p.looking)
                        for p in self.people.visible(now)], fps=round(self.fps, 1),
                mic=round(self.ears.level) if self.ears else None))

    on_target = False

    def moved_base(self, now, moving):
        """Plenty of texture, nothing familiar: somebody moved us. Learn the new view."""
        if self.room.tracked or moving or self.room.points < 80:
            self.lost_since = None if self.room.tracked else self.lost_since
            return
        self.lost_since = self.lost_since or now
        if now - self.lost_since > 6:
            self.lost_since = None
            self.brain.note(now, "nothing looks familiar, starting a new map")
            self.room.reset()
            self.panorama.__init__()
            self.people.tracks.clear()
            self.neck.end = np.zeros(2)
            self.brain.play("curious", now)
            self.say("[somebody just picked you up and put you somewhere else]")

    def run(self, seconds=None):
        end = time.monotonic() + seconds if seconds else None
        self.wake()
        for thread in (self.ears, self.mouth):
            if thread:
                thread.start()
        if not self.options["reel"]:
            self.brain.play("nod", time.monotonic())
        last = time.monotonic()
        try:
            while not self.stopping.is_set() and (end is None or time.monotonic() < end):
                self.tick()
                now = time.monotonic()
                self.fps += .1 * (1 / max(now - last, .001) - self.fps)
                last = now
        finally:
            for thread in (self.ears, self.mouth):
                if thread:
                    thread.quit.set()
            if self.mouth:
                self.mouth.hush()
            self.recorder.cancel()  # unsent means unwanted

    def bounds(self):
        """The mapped part of the room, at least 100 by 40 degrees so the picture stays calm."""
        box = np.array([-50, -20, 50, 20.])
        seen = self.panorama.box
        if seen is not None:
            box = np.r_[np.minimum(box[:2], seen[:2]), np.maximum(box[2:], seen[2:])]
        return np.round(box, 1)

    def map_picture(self):
        live = self.live
        if live is None:
            return self.panorama.render(self.bounds())
        frame, pose, matched = live
        return self.panorama.render(self.bounds(), frame, pose, self.room.focal, matched)

    def snapshot_state(self):
        """Plain data for the panel."""
        now, b = time.monotonic(), self.brain
        if b is None:
            return dict(mode="waking up", boot=self.boot)
        return dict(
            boot=self.boot, bounds=self.bounds().tolist(),
            mode=self.gate or ("learning the room" if not self.ready else "frozen" if b.frozen else "asleep" if b.asleep else
                               f"reel: {b.stage}" if b.reel else b.playing or "watching"),
            mood=b.mood.word, energy=round(b.mood.energy, 2), fps=round(self.fps, 1),
            pose=self.room.pose.round(1).tolist(), tracked=self.room.tracked, inliers=self.room.inliers,
            views=len(self.room.frames),
            places={k: np.round(v, 1).tolist() for k, v in list(self.room.places.items())},
            people=[dict(id=p.id, name=p.name, at=p.at.round(1).tolist(), looking=p.looking,
                         age=round(now - p.seen, 1), box=[int(v) for v in p.box])
                    for p in list(self.people.tracks)],
            hearing=self.ears.partial if self.ears else None, ears=self.ears.state if self.ears else "off",
            mic=round(self.ears.level) if self.ears else 0,
            recording=dict(on=self.recorder.on, seconds=min(round(self.recorder.elapsed(now)), LIMIT),
                           limit=LIMIT, saving=self.recorder.saving, last=self.recorder.last),
            speaking=bool(self.mouth and self.mouth.busy),
            log=[(round(t - now, 1), text) for t, text in list(b.log)[-12:]])


def main(args):
    needed = [k for k, on in (("SONIOX_API_KEY", args.voice), ("OPENAI_API_KEY_9061", args.speak))
              if on and not os.getenv(k)]
    if needed:
        raise SystemExit(f"Set {' and '.join(needed)} first, for example by running in an interactive zsh.")
    with Studio() as studio, studio.take():
        app = Alive(studio, ears=args.voice, speak=args.speak, mischief=args.mischief, reel=args.reel,
                    reach=args.reach, brain=bool(os.getenv("OPENAI_API_KEY_9061")))
        signal.signal(signal.SIGTERM, lambda *_: app.stopping.set())
        signal.signal(signal.SIGINT, lambda *_: app.stopping.set())
        if not args.no_panel:
            from .panel import serve
            print("Panel ·", serve(app, args.port), flush=True)
        app.run(args.seconds)
