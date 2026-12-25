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

from .calls import Calls
from .duplex import Duplex
from .eyes import HOLDING, Eyes, Shake
from .feedback import LIMIT, Recorder
from .panorama import Panorama
from .people import People
from .slam import Map, bearing
from .studio import MEETING, Studio, check
from .talk import SWITCHES, Ears, Mouth, addressed, command
from .things import Things

LATENCY = .33  # command to visible motion, measured. Holds are what a viewer sees.

ZOOM = .0093    # magnification per zoom level, measured. Level 100 is 1.93x.
CHAT = 20.      # seconds of silence before a conversation counts as over
CLOSE = 70      # a close-up that keeps some room around the thing
LENS = .4       # seconds until a zoom command is certainly on screen, measured .2

def travel_time(degrees):
    """Seconds of visible motion after the latency, fitted to 10, 24 and 42 degree moves."""
    return .68 + .0135 * abs(degrees)


# Poses relative to where the gesture began: pan, tilt, hold after arrival.
# The motor eases in and ignores its speed setting, so only a big swing looks fast.
MOVES = {
    "nod": ((0, 9, 0), (0, -3, 0), (0, 7, 0), (0, 0, 0)),
    "shake": ((-14, 0, 0), (14, 0, 0), (-10, 0, 0), (0, 0, 0)),
    "dance": ((-18, -4, 0), (18, -4, 0), (-18, 5, 0), (18, 5, 0), (0, -9, .2), (0, 0, 0)),
    "sulk": ((-34, 10, 2.2), (-20, 7, .5), (-34, 10, 1.1), (0, 0, 0)),
    "startle": ((0, -12, .15), (-20, -6, .4), (0, 0, 0)),
    "curious": ((8, -4, .5), (-6, 4, .5), (0, 0, 0)),
    "sigh": ((0, -4, .3), (0, 9, 1.2), (0, 0, 0)),
    "double-take": ((-34, 0, .5), (6, 0, .7), (0, 0, 0)),
    "who-me": ((-30, -3, .45), (26, -3, .45), (0, 0, 0)),
    "busy": ((-26, 9, .5), (-36, 9, .4), (-26, -8, .8), (0, 0, 0)),
    "dare": ((0, -12, .5), (0, 9, .8), (0, 0, 0)),
}
LOOKING = ("curious", "dare", "who-me", "nod", "inspect", "inspect")
UNSEEN = ("curious", "busy", "wander", "double-take", "inspect", "inspect", "inspect")


@dataclass
class Step:
    target: object  # pose, or a function returning one when the step begins
    hold: float = 0.
    name: str = ""
    zoom: int = 0                  # lens level while holding


class Neck:
    """Closed-loop pointing. The map says where we are, the motor only takes orders."""

    def __init__(self, studio, room, reach=(60, 22)):
        self.studio, self.room, self.reach = studio, room, np.array(reach, float)
        self.busy_until = self.began = 0.
        self.start = self.end = np.zeros(2)
        self.confirmed = 0
        self.goal = None
        self.quick = False             # beats overlap instead of settling
        self.early = False             # handed over while still coasting to self.end

    def moving(self, now):
        return now < self.busy_until

    def arrived(self, now):
        """End the wait early once the room confirms the pose twice."""
        # A quick beat hands over early. The next command needs .33 s to bite anyway.
        close = (self.room.tracked and now - self.began > .4
                 and np.linalg.norm(self.room.pose - self.end) < (3 if self.quick else 1.5))
        self.confirmed = self.confirmed + 1 if close else 0
        if self.confirmed >= (1 if self.quick else 2):
            self.busy_until = min(self.busy_until, now)
            self.early = self.quick

    def reads_as(self, target, now):
        """The main move toward this target is over, only a trim is left."""
        return bool(self.goal is not None and not self.moving(now) and np.array_equal(self.goal, target)
                    and np.linalg.norm(np.clip(target, -self.reach, self.reach) - self.room.pose) < 7)

    def expected(self, now):
        """Dead reckoning for frames where the room is unrecognisable."""
        if now >= self.busy_until:
            return self.end.copy()
        way = self.end - self.start
        done = np.clip((now - self.began - LATENCY - .08) / travel_time(np.abs(way).max()), 0, 1)
        return self.start + way * done ** 1.6   # it eases in and stops hard

    def aim(self, target, now, dead=2., speed=60):
        """One axis per command, larger error first. True once on target."""
        if self.moving(now):
            return False
        goal, target = target, np.clip(target, -self.reach, self.reach)
        # By the time the next command bites, a coasting head has reached its end.
        here = self.end if self.early else self.room.pose
        error = target - here
        axis = int(abs(error[1]) > abs(error[0]))
        if abs(error[axis]) <= dead:
            return True
        # ponytail: cap one step at 45 degrees so vision checks long trips on the way
        degrees = float(np.clip(error[axis], -45, 45))
        way = (("left", "right"), ("up", "down"))[axis][degrees > 0]
        self.studio.call("move_gimbal", direction=way, angle=round(abs(degrees), 1),
                         type="relative", speed=speed, timeout=4000)
        self.start, self.early = here.copy(), False
        self.end = self.start.copy()
        self.end[axis] += degrees
        self.goal = np.array(goal, float)
        self.began, self.busy_until = now, now + LATENCY + travel_time(degrees) + .1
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
        self.chat_at = -99.              # last time anybody said something
        self.avoid = deque(maxlen=6)     # where we got lost
        self.next_startle = now
        self.glance = None
        self.glance_until = 0.
        self.things = None             # what the room contains, if a detector is running
        self.subject = None            # the thing being inspected
        self.style = "spontaneous"     # or "focus": follows and obeys, starts nothing by itself
        self.talking = False           # somebody is speaking right now
        self.recent = deque(maxlen=2)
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
        widest = max((pan for pan, _, _ in MOVES[name]), key=abs)
        if abs(widest) > 20:
            side = self.safe(base, side * widest) * (1 if widest > 0 else -1)
        self.steps = deque(Step(base + [side*pan, tilt], hold, name) for pan, tilt, hold in MOVES[name])
        self.current, self.playing = None, name
        self.note(now, f"plays {name}")

    def safe(self, base, pan):
        """The way to swing, 1 or -1: as asked, unless we got lost over there and not on the other side."""
        lost = lambda p: any(abs(base[0] + p - a) < 14 for a in self.avoid)
        return int(np.sign(-pan if lost(pan) and not lost(-pan) else pan))

    def caught(self, person, now):
        """They looked. Pretend nothing happened, wait a second, look again."""
        home = np.array(self.room.places["home"], float)
        if not self.reel and np.linalg.norm(home - person.at) < 12:
            self.side = self.safe(person.at, self.side * 34)
            home = person.at + [self.side * 34, 5]   # a full-speed swing, well clear of them
            self.side = -self.side
        back = lambda: person.at
        self.steps = deque([Step(home, 1.0, "innocent"),
                            Step(lambda: home + .45 * (person.at - home), .25, "peek"),
                            Step(back, .8, "look again")])
        self.current, self.playing = None, "caught"
        self.note(now, "caught staring, hides")
        if not self.reel and self.rng.random() < .6:
            self.say("[they just caught you staring at them. you snapped away. deny it]")

    def inspect(self, things, now, back=None, hold=1.5):
        """Ooh, what is that? Swing over, zoom in, zoom back, return."""
        things = things if isinstance(things, list) else [things]
        self.glance = None
        back = np.array(self.room.pose if back is None else back, float)
        self.steps = deque(Step(t.at.copy(), hold, t.name, CLOSE) for t in things)
        self.steps.append(Step(back, .2))
        self.current, self.playing = None, "inspect"
        for t in things:
            t.visited = now
        self.note(now, "zooms in on the " + " and the ".join(t.name for t in things))

    @property
    def zoom_next(self):
        return bool(self.playing and self.current and self.current.zoom)

    @property
    def zoom(self):
        """Lens level wanted now. Only while holding still on something."""
        return self.current.zoom if self.playing and self.current and self.arrived is not None else 0

    def cancel(self):
        self.steps.clear()
        self.current = self.playing = self.subject = None

    def perform(self, now, on_target):
        """Advance the running gesture. Returns the pose to hold, or None when idle."""
        if self.current is None:
            if not self.steps:
                self.playing = self.subject = None
                return None
            self.current, self.arrived = self.steps.popleft(), None
            self.subject = self.current.name if self.current.zoom else None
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
        if found and found[0] in SWITCHES and len(text) > 45:
            found = None                # "we have a meeting later" is not an order
        # Alone with one person, "zoom into the mouse" can only be meant for us.
        alone = len([p for p in self.people.tracks if now - p.seen < 5]) == 1
        to_me = to_me or bool(alone and found and found[0] in {"look_me", "zoom_in", "zoom_out", "zoom_to"}
                              or alone and found and found[0] == "look_place" and self.spot(found[1]) is not None)
        words = len(text.split()) + sum("\u4e00" <= c <= "\u9fff" for c in text) // 2
        urgent = found and found[0] in {"stop", "meeting"} and words <= 4
        if not (to_me or urgent):
            self.note(now, "listens, but that was not meant for it")
            if self.playing is None and not self.frozen and not self.asleep and self.people.visible(now) and self.rng.random() < .3:
                self.play("nod", now)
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
            return self.obey(*found, now, speaker, text)
        if self.asleep or self.frozen:
            return None
        if talk and self.say(f'They said: "{text}"', act=True):
            return None
        self.play("curious", now)

    def spot(self, text):
        """A taught place or a known thing matching these words."""
        text = text or ""
        place = next((v for k, v in self.room.places.items() if text and (k in text or text in k)), None)
        return place if place is not None else self.things.find(text, self.room.pose) if self.things else None

    def obey(self, name, arg, now, speaker=None, text=None):
        if name in {"meeting", "resume", "focus", "spontaneous"}:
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
        elif name in {"look_place", "zoom_to"}:
            self.show(arg, now, text)
        elif name == "zoom_in":
            self.steps = deque([Step(pose, 4, "", 100)])
            self.current, self.playing = None, "zoom"
        elif name == "closer":          # what they are holding up, just under the face
            person = self.person(now)
            self.closer(person.at + [0, 7] if person else pose, now, person.at if person else pose)
        elif name == "zoom_out":
            self.cancel()               # the lens follows
        elif name == "explore":
            self.explore(now, self.person(now))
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

    def show(self, arg, now, text=None):
        """Asked about something: go and look if we know where it is."""
        spot = self.spot(arg)
        if spot is None:
            if text and self.say(f'They said: "{text}"', act=True):
                return                  # the words may still make sense to the mouth
            self.play("shake", now)
        elif isinstance(spot, np.ndarray):
            self.look(spot, now, 4)
        else:
            person = self.person(now)
            self.inspect(spot, now, person.at if person else None, 2.5)
            if text:
                self.say(f'They said: "{text}" [you found it and are zooming in on it right now]')

    def explore(self, now, person):
        """One or two things we have not looked at lately. False if there is nothing."""
        fresh = [t for t in (self.things.known if self.things else []) if now - t.visited > 60
                 and np.linalg.norm(t.at - self.room.pose) > 4]
        if not fresh:
            return False
        self.rng.shuffle(fresh)
        self.inspect(sorted(fresh, key=lambda t: t.visited)[:self.rng.choice((1, 1, 2))], now, person.at if person else None)
        if self.rng.random() < .85:
            self.remark(self.steps[0].name)
        return True

    def remark(self, name):
        self.say(f"[you got curious by yourself and are zooming in on the {name}. a playful remark about it]")

    def closer(self, at, now, back, name=""):
        self.glance = None
        self.steps = deque([Step(np.array(at, float), 3, name, CLOSE), Step(np.array(back, float), .2)])
        self.current, self.playing = None, "inspect"

    def look(self, target, now, seconds):
        self.cancel()
        self.glance, self.glance_until = np.array(target, float), now + seconds

    def overhear(self, text, now):
        """Said while the live conversation is on. The model answers, the body just perks up."""
        self.note(now, f"you: {text}")
        self.mood.bump(.15)
        self.last_company = now
        self.asleep = False

    def bang(self, now):
        if self.style == "focus" or now < self.next_startle or self.frozen or self.reel:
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
        choice = self.rng.choice([c for c in (LOOKING if person.looking else UNSEEN) if c not in self.recent])
        self.recent.append(choice)       # the same trick twice in a row is a machine
        if choice == "inspect":
            if self.explore(now, person):
                return
            choice = "curious"
        return self.wander(now) if choice == "wander" else self.play(choice, now, person.at)

    # The decision, once per frame

    def tick(self, now, on_target, arrivals=()):
        visible = [p for p in self.people.tracks if now - p.seen < .7]
        self.mood.tick(now, bool(visible))
        if visible:
            self.last_company = now
        if self.style == "focus":
            self.next_whim = self.next_catch = now + 4
        if self.talking:                 # listening beats clowning
            self.next_whim = max(self.next_whim, now + 4)
            self.next_catch = max(self.next_catch, now + 4)
            self.chat_at = now
        if now - self.chat_at < CHAT:    # in a conversation, small moves only and no jokes about staring
            self.next_catch = max(self.next_catch, now + 4)
            self.next_whim = max(self.next_whim, self.chat_at + CHAT)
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
                 reach=60, watch_calls=True, things=False):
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
        self.things = Things() if things else None
        self.eyes = Eyes() if things and speak else None
        self.sharp = None              # the frame before it was made small
        self.shake, self.next_shake = Shake(), 0.
        if self.mouth:
            self.mouth.reach_for = self.reach_for
        self.duplex = bool(ears and speak and not reel)
        self.history = deque(maxlen=24)
        if self.duplex:
            self.ears.converse = self.converse
        self.lens = 0                  # zoom level last sent
        self.lens_at = -9.
        self.lens_sure = True          # the camera confirmed it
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
        self.sharp = frame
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
        self.set_lens(0, now)
        self.brain.note(now, f"{gate}{f' ({self.call})' if gate == 'meeting' and self.call else ''}: behaving")
        self.frame = self.live = None
        if gate == "meeting":
            self.s.command("stop_move_gimbal")
            self.s.command("set_ai_tracking", enabled=True, framing="head", speed="slow")

    def leave(self, now):
        self.s.command("set_control_mode", mode="manual")
        self.gate = None
        self.room.tracked = False       # Studio moved the head, so find ourselves again
        if self.ears and not self.mic_off:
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
        if not self.lens_sure:
            return [], []               # this frame may be from either side of a zoom
        faces = self.people.detect(self.frame)
        focal = self.room.focal * (1 + ZOOM * self.lens)
        if self.lens:
            self.room.matched = np.empty((0, 2))   # the head holds still while zoomed, so the pose stands
        else:
            self.room.update(self.frame, [f[:4] for f in faces], guess, still)
            if self.things and still and self.room.tracked:
                self.things.offer(self.frame, self.room.pose, focal, now, [f[:4] for f in faces])
        self.live = self.frame, self.room.pose.copy(), self.room.matched[:120], focal
        arrived = self.people.update(self.frame, faces, self.room.pose, focal, now)
        return faces, arrived

    def set_lens(self, level, now):
        if level != self.lens:
            self.s.call("set_zoom", level=level)
            self.lens, self.lens_at, self.lens_sure = level, now, False

    def check_lens(self, now):
        """Studio sometimes drops a zoom command. Believe the camera, not the order."""
        if self.lens_sure or now - self.lens_at < LENS:
            return
        self.lens_sure = abs(self.s.call("get_camera_settings")["zoom_level"] - self.lens) < 2
        if not self.lens_sure:
            self.s.call("set_zoom", level=self.lens)
            self.lens_at = now

    def zoomed(self, now):
        """Anything but certainly wide. The head and the map wait for this."""
        return self.lens > 0 or not self.lens_sure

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
        self.brain.things = self.things
        self.brain.remark = self.remark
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
        r = self.room
        print(f"  skipped view {target}: {'at' if r.tracked else 'lost near'} {r.pose.round(1)}, "
              f"{r.points} details, {r.inliers} matched, {len(r.frames)} views", flush=True)

    def say(self, note, act=False):
        """Unprompted lines. Never over somebody else."""
        if self.brain.talking or self.mouth and self.mouth.silent:
            return False                # muted, it also keeps its remarks to itself
        link = self.ears.link if self.ears else None
        if link and not self.mouth.busy:
            try:
                link.remark(note.strip("[]"))
                return True
            except Exception:
                return False            # it is closing. The next remark will do
        return bool(self.mouth and self.mouth.speak and self.mouth.say(self.scene() + note, act=act))

    def think(self, text, act=False):
        return bool(self.mouth and self.mouth.say(self.scene() + text, act=act))

    def scene(self):
        """Plain facts for the mouth, so it has something true to say. Labels only, no names, no pictures."""
        def side(at):
            pan, tilt = at - self.room.pose
            return " and ".join(w for w in ("left" if pan < -8 else "right" if pan > 8 else "",
                                            "up" if tilt < -8 else "down" if tilt > 8 else "") if w) or "ahead"
        seen = ", ".join(f"{t.name} ({side(t.at)})" for t in (self.things.known if self.things else [])[:14])
        person = next(iter(self.people.visible(time.monotonic())), None)
        return (f"[Facts. Things you can see in the room: {seen or 'nothing you can name yet'}. "
                f"In front of you: {'nobody' if person is None else 'a person looking at you' if person.looking else 'a person busy with their screen'}.] ")

    def converse(self, partial):
        # A session closes after a quiet minute. What was said lives on here, in memory only.
        recent = [(role, text) for at, role, text in self.history if time.monotonic() - at < 1800]
        return Duplex(self.events, partial, self.mouth, self.act, self.scene(), MOVES, recent)

    def act(self, name, args):
        """A tool call from the live conversation, on its thread. Queue the move, return the truth."""
        value = str(next(iter(args.values()), ""))[:40].lower()
        def do(*order):
            self.events.put(("panel", order, time.monotonic(), 0))
        if name == "look":
            word = value.strip()
            if word in {"left", "right", "up", "down"}:
                do(word, None)
                return f"Turning {word}."
            if word in {"around", "room"}:
                do("look_around", None)
                return "Looking around."
            if word in {"me", "person", "user", "you"}:
                do("look_me", None)
                return "Looking at them."
            if word in {"this", "that", "it"}:
                do("closer", None)
                saw = self.close_up(HOLDING)
                return f"Zoomed in. They are holding or showing you: {saw}" if saw else "Zoomed in, but you cannot tell what it is. Ask them."
            if any(k in word or word in k for k in self.room.places):
                do("look_place", word)
                return f"Looking at {word}."
            return self.reach_for(word)
        if name == "see":
            question = str(args.get("question", ""))[:200]
            saw = self.eyes.ask(self.sharp, question + " Answer in one short sentence.") if self.eyes else ""
            return f"You see: {saw}" if saw else "You could not make it out. Say so."
        if name == "gesture" and value in MOVES:
            do(value, None)
            return f"Doing {value}."
        if name == "remember" and value:
            do("remember", value[:20])
            return f"Remembered this spot as {value[:20]}."
        if name == "zoom_out":
            do(name, None)
            end = time.monotonic() + 3
            time.sleep(.3)
            while self.zoomed(time.monotonic()) and time.monotonic() < end:
                time.sleep(.05)
            return "The camera did not zoom out yet. Say so." if self.zoomed(time.monotonic()) else "Zoomed out, confirmed by the camera."
        if name == "sleep":
            do(name, None)
            return "Done."
        if name == "mode" and value in {"meeting", "focus", "spontaneous"}:
            do(value, None)
            return f"Switching to {value} mode."
        return "You cannot do that."

    def close_up(self, question, timeout=5):
        """Wait until the zoom has landed, then look properly. Runs on a side thread."""
        asked = time.monotonic()
        while time.monotonic() - asked < timeout:
            if self.lens > 0 and self.lens_sure and self.lens_at > asked and time.monotonic() - self.lens_at > LENS + .25:
                return self.eyes.ask(self.sharp, question) if self.eyes else ""
            time.sleep(.05)
        return ""

    def remark(self, name, note="you got curious by yourself and zoomed in on the {name}", question=None):
        """Look first, then talk about what is really there."""
        def work():
            saw = self.close_up(question or f"What is in the middle of this picture? It may be a {name}. Say kind and colour in a few words.")
            self.say(f"[{note.format(name=name)}.{f' Up close you see: {saw}' if saw else ''} One playful remark about it]")
        threading.Thread(target=work, daemon=True).start()

    def notice(self, now, faces, still):
        """Somebody waves something at us."""
        b = self.brain
        still = still and self.room.tracked and not self.zoomed(now) and not b.playing
        where = self.shake.feed(self.frame, [f[:4] for f in faces], still) if b.style != "focus" and not b.reel else None
        if where is None or b.talking or b.frozen or b.asleep or now < self.next_shake:
            return
        self.next_shake = now + 20
        b.note(now, "something is waving, has a look")
        person = b.person(now)
        b.closer(bearing(where, self.room.pose, self.room.focal), now, person.at if person else self.room.pose)
        self.remark("", "they are waving something at you and you zoomed in on it", HOLDING)

    def reach_for(self, target):
        """Called from the mouth's thread. Queues the look, returns what is true."""
        thing = self.things.find(target, self.room.pose) if self.things else None
        if thing is None:
            return f"You cannot find a {target} in the room. Say so honestly."
        self.events.put(("inspect", thing, time.monotonic(), 0))
        saw = self.close_up(f"Describe the {target} in the middle of this picture in a few words: kind and colour.")
        return f"You found the {thing.name} and zoomed in on it." + (f" Up close: {saw}" if saw else "")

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
            if kind == "inspect":
                if not self.gate and not self.brain.frozen:
                    person = self.brain.person(now)
                    self.brain.inspect(value, now, person.at if person else None, 2.5)
                continue
            if kind in {"heard", "said", "bang", "gesture", "panel"}:
                # Filed when spoken, not when the transcript arrived.
                self.recorder.add({"heard": "you", "said": "focus"}.get(kind, kind), start,
                                  f"{value!r}, transcribed {now - end:.1f} s after you finished" if kind == "heard" else repr(value))
            if kind == "error":
                self.brain.note(now, value)
            elif kind == "searching":
                self.brain.note(now, "looks it up on the web")
            elif kind == "said":
                self.brain.note(now, f"says: {value}")
                self.brain.chat_at = now
                self.history.append((now, "assistant", value))
            elif kind == "panel" and value[0] in {"voice", "mic"}:
                self.toggle(*value, now)
            elif kind == "panel":
                if value[0] == "zoom_out" and self.lens_sure:   # asked by hand: never assume it is wide already
                    self.lens, self.lens_sure, self.lens_at = 0, False, now - LENS
                self.change(value[0] if value[0] in {"meeting", "resume", "focus", "spontaneous"} else
                            None if self.gate else self.brain.obey(*value, now), now)
            elif self.gate:
                continue
            elif kind == "chat":
                self.recorder.add("you", start, repr(value))
                self.brain.overhear(value, now)
                self.brain.chat_at = now
                self.history.append((now, "user", value))
                found = command(value)
                if found and found[0] == "stop" and len(value) < 25:   # too urgent for a round trip
                    self.change(self.brain.obey("stop", None, now), now)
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

    def toggle(self, what, setting, now):
        """The two mute buttons."""
        off = setting == "off"
        if what == "voice" and self.mouth:
            self.mouth.silent = off
            if off:
                self.mouth.hush()
        elif what == "mic" and self.ears:
            self.mic_off = off
            if off:
                self.ears.enabled.clear()
            elif not self.gate:
                self.ears.enabled.set()
        self.brain.note(now, f"{'voice' if what == 'voice' else 'microphone'} {'muted' if off else 'on'}")

    def change(self, mode, now):
        if mode == "stop":
            if self.mouth:
                self.mouth.hush()
            if not self.gate:
                self.s.call("stop_move_gimbal")
                self.neck.end = self.room.pose.copy()
        elif mode == "meeting":
            self.held = True
        elif mode in {"resume", "focus", "spontaneous"}:
            self.held = False
            if mode != "resume":
                self.brain.style = mode
                self.brain.cancel()
                self.brain.note(now, f"{mode} mode")
                if self.duplex:
                    self.ears.converse = self.converse if mode == "spontaneous" else None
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
        self.brain.talking = bool(self.ears and self.ears.state == "hearing")
        if self.ears and self.ears.link and now - self.told_at > 3:
            self.told_at = now
            try:
                self.ears.link.tell(self.scene())
            except Exception:
                pass                    # it is closing
        moving = self.neck.moving(now)
        faces, arrived = self.see(now, self.neck.expected(now), not moving)
        now = time.monotonic()
        self.notice(now, faces, not moving)
        self.neck.arrived(now)
        self.recorder.add("frame", now, self.frame)
        self.moved_base(now, moving)
        target = self.steady(now, moving, self.brain.tick(now, self.on_target, arrived))
        self.on_target = False
        if self.lens_sure:
            self.set_lens(self.brain.zoom, now)
        self.check_lens(now)
        if target is not None and not self.zoomed(now):
            # Beats without a hold run into each other instead of settling.
            self.neck.quick = bool(self.brain.playing and self.brain.current and self.brain.current.hold == 0)
            # A hold starts once the pose reads. The small second-axis trim overlaps it.
            # A close-up has to be centred first, the head cannot trim while zoomed.
            near = self.neck.reads_as(target, now) and not self.brain.zoom_next
            self.on_target = self.neck.aim(target, now, dead=4 if self.brain.zoom_next else 2) or near
        if self.recorder.on:
            b = self.brain
            self.recorder.add("state", now, dict(
                pose=self.room.pose.round(1).tolist(), tracked=self.room.tracked, moving=self.neck.moving(now),
                target=None if target is None else np.round(target, 1).tolist(), playing=b.playing, frozen=b.frozen,
                lens=self.lens, things=[t.name for t in self.things.known] if self.things else [],
                people=[dict(id=p.id, name=p.name, at=p.at.round(1).tolist(), looking=p.looking)
                        for p in self.people.visible(now)], fps=round(self.fps, 1),
                mic=round(self.ears.level) if self.ears else None))

    on_target = False
    mic_off = False
    history = ()
    sure_at, retreated = 0., False
    told_at = 0.

    def steady(self, now, moving, target):
        """Lost means no acting. Go home once, the best known view, then hold still."""
        if self.room.tracked:
            self.sure_at, self.retreated = now, False
            return target
        if self.lens > 0:                      # a close-up is not being lost
            self.sure_at = now
            return target
        if now - self.sure_at < 1.5:
            return target
        if self.brain.playing or self.brain.glance is not None:
            self.brain.cancel()
            self.brain.glance = None
        if moving or self.retreated:
            return None
        self.retreated = True
        self.lens_sure, self.lens_at = False, now - LENS   # maybe the zoom is not what we think
        self.brain.avoid.append(float(self.room.pose[0]))
        self.brain.note(now, "lost its bearings, going home")
        return np.array(self.room.places["home"], float)

    def moved_base(self, now, moving):
        """Plenty of texture, nothing familiar: somebody moved us. Learn the new view."""
        if self.zoomed(now):
            return
        if self.room.tracked or moving or self.room.points < 80:
            self.lost_since = None if self.room.tracked else self.lost_since
            return
        self.lost_since = self.lost_since or now
        if now - self.lost_since > 6:
            self.lost_since = None
            self.brain.note(now, "nothing looks familiar, starting a new map")
            self.room.reset()
            self.panorama.__init__()
            self.brain.avoid.clear()
            self.people.tracks.clear()
            if self.things:
                self.things.all = []
            self.neck.end = np.zeros(2)
            self.brain.play("curious", now)
            self.say("[somebody just picked you up and put you somewhere else]")

    def run(self, seconds=None):
        end = time.monotonic() + seconds if seconds else None
        if self.things:
            print("Loading the eye for things", flush=True)
            self.things.prepare()
        if self.eyes:
            self.eyes.prepare()
        zoom = self.s.call("get_camera_settings")["zoom_level"]
        self.lens = -1                 # unknown, so ask for wide and wait until it is
        self.set_lens(0, time.monotonic())
        for _ in range(12):
            time.sleep(LENS + .05)
            self.check_lens(time.monotonic())
            if self.lens_sure:
                break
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
            if self.gate != "disconnected":
                self.set_lens(zoom, time.monotonic())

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
        frame, pose, matched, focal = live
        return self.panorama.render(self.bounds(), frame, pose, focal, matched)

    def snapshot_state(self):
        """Plain data for the panel."""
        now, b = time.monotonic(), self.brain
        if b is None:
            return dict(mode="waking up", boot=self.boot)
        return dict(
            boot=self.boot, style={None: b.style, "meeting": "meeting"}.get(self.gate, ""), bounds=self.bounds().tolist(),
            mode=self.gate or ("learning the room" if not self.ready else "frozen" if b.frozen else "asleep" if b.asleep else
                               f"reel: {b.stage}" if b.reel else b.playing or "watching"),
            mood=b.mood.word, energy=round(b.mood.energy, 2), fps=round(self.fps, 1),
            aim=self.neck.end.round(1).tolist() if self.neck.moving(now) else None,
            pose=self.room.pose.round(1).tolist(), tracked=self.room.tracked, inliers=self.room.inliers,
            views=len(self.room.frames),
            places={k: np.round(v, 1).tolist() for k, v in list(self.room.places.items())},
            things=[dict(name=t.name, at=t.at.round(1).tolist(), size=t.size.round(1).tolist(), now=t.name == b.subject)
                    for t in (self.things.known if self.things else [])],
            naming=self.things.state if self.things else "off", zoom=round(1 + ZOOM * self.lens, 1),
            people=[dict(id=p.id, name=p.name, at=p.at.round(1).tolist(), looking=p.looking,
                         age=round(now - p.seen, 1), box=[int(v) for v in p.box])
                    for p in list(self.people.tracks)],
            hearing=self.ears.partial if self.ears else None, ears=self.ears.state if self.ears else "off",
            mic=round(self.ears.level) if self.ears else 0,
            recording=dict(on=self.recorder.on, seconds=min(round(self.recorder.elapsed(now)), LIMIT),
                           limit=LIMIT, saving=self.recorder.saving, last=self.recorder.last),
            muted=bool(self.mouth and self.mouth.silent), mic_off=self.mic_off,
            speaking=bool(self.mouth and self.mouth.busy),
            log=[(round(t - now, 1), text) for t, text in list(b.log)[-12:]])


def main(args):
    needed = [k for k, on in (("SONIOX_API_KEY", args.voice), ("OPENAI_API_KEY_9061", args.speak))
              if on and not os.getenv(k)]
    if needed:
        raise SystemExit(f"Set {' and '.join(needed)} first, for example by running in an interactive zsh.")
    with Studio() as studio:
        for left in range(20, -1, -1):          # Studio's status flickers after a reconnect
            try:
                check(studio.call("get_device_status"))
                break
            except RuntimeError as error:
                if not left:
                    raise
                print(f"Waiting · {error}", flush=True)
                time.sleep(1)
        perform(args, studio)


def perform(args, studio):
    with studio.take():
        app = Alive(studio, ears=args.voice, speak=args.speak, mischief=args.mischief, reel=args.reel,
                    reach=args.reach, things=not args.reel, brain=bool(os.getenv("OPENAI_API_KEY_9061")))
        signal.signal(signal.SIGTERM, lambda *_: app.stopping.set())
        signal.signal(signal.SIGINT, lambda *_: app.stopping.set())
        if not args.no_panel:
            from .panel import serve
            print("Panel ·", serve(app, args.port), flush=True)
        app.run(args.seconds)
