"""What Focus wants: mood, manners, gestures and curiosity. Decisions only, no devices."""
from collections import deque
from dataclasses import dataclass
import random

import numpy as np

from .neck import LATENCY
from .talk import SWITCHES, addressed, command

NAP = 300.      # seconds without a word to it before it falls asleep
CHAT = 20.      # seconds of silence before a conversation counts as over
CLOSE = 70      # a close-up that keeps some room around the thing

# Poses relative to where the gesture began: pan, tilt, hold after arrival, and SLOW to sneak there.
# Tuned in front of a mirror. One axis per beat, the motors take turns anyway. Sideways is quick,
# up and down gathers speed first, so surprise goes sideways and feelings go up and down.
SLOW = True
MOVES = {
    "nod": ((0, 10, 0), (0, -2, 0), (0, 0, 0)),
    "shake": ((-11, 0, 0), (11, 0, 0), (-11, 0, 0), (9, 0, 0), (0, 0, 0)),
    "dance": ((-20, 0, 0), (28, 0, 0), (-28, 0, 0), (20, 0, 0),
              (0, 0, 0), (0, -16, 0), (0, 10, 0), (0, 0, 0)),
    "sulk": ((-34, 0, 0), (-34, 12, 1.8), (-22, 12, .5, SLOW), (-34, 12, .9), (0, 0, 0)),
    "startle": ((-15, 0, 0), (-15, -10, .6), (0, 0, 0)),
    "curious": ((9, 0, .5, SLOW), (9, -6, .5), (-6, 0, .4), (0, 0, 0)),
    "sigh": ((0, -5, .2), (0, 20, 1.3, SLOW), (0, 0, 0)),
    "double-take": ((-30, 0, .55), (-36, 0, .3, SLOW), (3, 0, .9), (0, 0, 0)),
    "who-me": ((-30, 0, .4), (28, 0, .4), (0, 0, .4), (0, -8, .7), (0, 0, 0)),
    "busy": ((-28, 0, 0), (-28, -11, .4), (-14, -11, .5, SLOW), (0, 0, 0)),                    # whistling, nothing to see here
    "coast-clear": ((34, 0, .5), (-34, 0, .6), (0, 0, .4)),                                  # has everybody left?
    "eye-roll": ((0, -18, .5), (12, -18, .2, SLOW), (12, 6, .4), (0, 0, 0)),
    "peek": ((-34, 0, 1.), (-14, 0, .7, SLOW), (0, 0, .5)),
    "yawn": ((0, -12, 1.1), (0, 10, .6, SLOW), (0, 2, .3), (0, 16, 1.2, SLOW), (0, 34, 0)),    # nods off, jerks up, gives in
    "wakes": ((0, -3, .7), (-22, -3, .7), (18, -3, .7), (0, 0, 0)),     # lifts its head, looks around, no fuss
    "hm": ((0, -6, .7), (0, 0, .9)),                          # you looked at it: yes? what is it?
    "dare": ((0, -14, .5), (0, 8, 1., SLOW), (0, 0, 0)),
}
IDLE = ("curious", "wander", "wander", "inspect", "inspect")   # by itself it only looks around, quietly


@dataclass
class Step:
    target: object  # pose, or a function returning one when the step begins
    hold: float = 0.
    name: str = ""
    zoom: int = 0                  # lens level while holding
    slow: bool = False             # sneaks there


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
        self.idle = False              # what it does now was its own idea
        self.focus = None              # id of the person we care about
        self.reel, self.side = reel, side
        self.stage = "innocent"        # reel only
        self.stage_at = now
        self.frozen = self.asleep = False
        self.next_whim = now + 12
        self.next_catch = now + 3
        self.busy_at, self.asleep_at, self.woke_at = now, 0., -99.
        self.chat_at = -99.              # last time anybody said something
        self.avoid = deque(maxlen=6)     # where we got lost
        self.next_startle = now
        self.glance = None
        self.glance_until = 0.
        self.things = None             # what the room contains, if a detector is running
        self.subject = None            # the thing being inspected
        self.grow = False              # the room was not scanned, so it learns it by looking around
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
        side = self.rng.choice((-1, 1)) if name not in ("nod", "sigh") else 1
        widest = max((beat[0] for beat in MOVES[name]), key=abs)
        if abs(widest) > 20:
            side = self.safe(base, side * widest) * (1 if widest > 0 else -1)
        self.steps = deque(Step(base + [side*pan, tilt], hold, name, slow=bool(slow)) for pan, tilt, hold, *slow in MOVES[name])
        self.current, self.playing, self.idle = None, name, False
        self.note(now, f"plays {name}")

    def safe(self, base, pan):
        """The way to swing, 1 or -1: as asked, unless we got lost over there and not on the other side."""
        lost = lambda p: any(abs(base[0] + p - a) < 14 for a in self.avoid)
        return int(np.sign(-pan if lost(pan) and not lost(-pan) else pan))

    def caught(self, person, now):
        """Only for filming. They looked: pretend nothing happened, wait a second, look again."""
        home = np.array(self.room.places["home"], float)
        back = lambda: person.at
        self.steps = deque([Step(home, 1.0, "innocent"),
                            Step(lambda: home + .45 * (person.at - home), .25, "peek"),
                            Step(back, .8, "look again")])
        self.current, self.playing = None, "caught"
        self.note(now, "caught staring, hides")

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
        target = self.lead(person, now) if self.room.tracked else person.at     # no guessing on top of a guess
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
                self.idle = True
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
        self.busy_at = now
        if name in {"meeting", "resume", "focus", "spontaneous"}:
            self.cancel()
            self.frozen = False
            self.wake_up(now)
            return name
        if name == "stop":
            self.cancel()
            self.frozen = True
            self.note(now, "freezes until told otherwise")
            return "stop"
        if name == "sleep":
            return self.sleep(now)
        if name == "wake":
            return self.wake_up(now)
        self.frozen = self.asleep = False
        pose = self.room.pose.copy()
        turn = dict(left=(-25, 0), right=(25, 0), up=(0, -30), down=(0, 15)).get(name)
        if turn:
            self.look(pose + turn, now, 5)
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
        elif name == "who":
            known = speaker and speaker.name not in {None, "stranger"}
            self.play("nod" if known else "curious", now)
            self.say("[your best friend asks whether you know them. you do]" if known
                     else "[someone you have not been introduced to asks who they are]")
        elif name == "trick":
            self.play(self.rng.choice(("double-take", "busy", "who-me", "dare", "dance", "peek", "eye-roll", "coast-clear")), now)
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
        if now - self.busy_at < 1:       # asked to be curious. By itself it looks and keeps quiet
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
        self.idle = False
        self.glance, self.glance_until = np.array(target, float), now + seconds

    def overhear(self, text, now):
        """Said while the live conversation is on. The model answers, the body just perks up."""
        self.note(now, f"you: {text}")
        self.mood.bump(.15)
        self.last_company = now

    def bang(self, now):
        if self.style == "focus" or now < self.next_startle or self.frozen or self.reel or self.asleep:
            return
        self.next_startle = now + 15
        self.mood.bump(.3)
        self.play("startle", now)

    def wander(self, now):
        """Look somewhere we have already mapped, away from here. Or a little past the edge, while the map is young."""
        if self.grow:
            pans = [k.pose[0] for k in self.room.frames]
            edges = [pan for pan in (min(pans, default=0) - 30, max(pans, default=0) + 30)
                     if abs(pan) <= 75 and not any(abs(pan - a) < 25 for a in self.avoid)]
            if edges:
                return self.look(np.array([min(edges, key=abs), 0.]), now, 2)
        spots = [k.pose for k in self.room.frames
                 if np.linalg.norm(k.pose - self.room.pose) > 10] or [self.room.places["home"]]
        self.look(self.rng.choice(spots), now, self.rng.uniform(1.2, 3))

    def sleep(self, now):
        """Only words or a button end this. Seeing somebody does not."""
        if self.asleep:
            return
        self.cancel()
        self.glance = None
        if now - self.busy_at < 1:       # sent to bed. Dozing off by itself is silent
            self.say("[you are falling asleep. mumble a tiny sleepy good night, nothing else]")
        self.asleep, self.asleep_at, self.mood.energy = True, now, .1
        if not self.frozen:
            self.play("yawn", now, self.room.places["home"])
            self.idle = now - self.busy_at >= 1
        self.note(now, "falls asleep")

    def wake_up(self, now):
        self.busy_at = self.last_company = now
        self.frozen = False
        if not self.asleep:
            return
        self.asleep, self.mood.energy, self.woke_at = False, .8, now
        self.next_whim = self.next_catch = now + 12
        self.note(now, "wakes up")
        person = self.person(now)
        self.play("wakes", now, person.at if person else self.room.places["home"])

    def whim(self, person, now):
        """Something nobody asked for."""
        pace = .5 + self.mood.mischief * self.mood.energy
        self.next_whim = now + self.rng.uniform(18, 50) / pace
        if person is None:
            self.play("sigh", now) if self.rng.random() < .25 else self.wander(now)
            self.idle = True
            return
        choice = self.rng.choice([c for c in IDLE if c not in self.recent])
        self.recent.append(choice)       # the same trick twice in a row is a machine
        if choice == "inspect":
            if self.explore(now, person):
                self.idle = True
                return
            choice = "curious"
        self.wander(now) if choice == "wander" else self.play(choice, now, person.at)
        self.idle = True

    def attend(self, now):
        """You matter more than whatever it was idly looking at."""
        acting = self.playing or self.glance_active(now)
        if acting and not self.idle:
            return                       # something you asked for
        if self.talking:
            if acting:                   # turn back to whoever was here
                last = max(self.people.tracks, key=lambda p: p.seen, default=None)
                self.look(last.at if last else self.room.places["home"], now, 3)
            return
        p = next((p for p in self.people.tracks if p.looking and p.turned_away and now - p.seen < .4), None)
        if p and now >= self.next_catch:
            p.turned_away = False
            self.next_catch = now + 6
            self.next_whim = max(self.next_whim, now + 12)
            self.cancel()
            self.glance = None
            self.focus = p.id
            self.play("hm", now, p.at)

    # The decision, once per frame

    def tick(self, now, on_target, arrivals=()):
        visible = [p for p in self.people.tracks if now - p.seen < .7]
        self.mood.tick(now, bool(visible))
        if visible:
            self.last_company = now
        if self.style == "focus":
            self.next_whim = self.next_catch = now + 4
        if self.style == "focus" and visible:
            self.busy_at = now           # on duty, following somebody
        if now - self.busy_at > NAP and not self.reel:
            self.sleep(now)
        if self.talking:                 # listening beats clowning
            self.next_whim = max(self.next_whim, now + 4)
            self.chat_at = now
        if now - self.chat_at < CHAT:    # in a conversation it stays with you
            self.next_whim = max(self.next_whim, self.chat_at + CHAT / 2)   # but a pause is enough to look around
        if self.frozen:
            return None
        if self.reel:
            return self.direct(now, on_target)
        if self.asleep:
            return self.perform(now, on_target) if self.playing else None
        person = self.person(now)
        for p in arrivals:
            if self.playing is None and now - p.born < .5 and not self.glance_active(now):
                self.note(now, "notices somebody")
                self.next_whim = max(self.next_whim, now + 6)
        self.attend(now)
        if self.playing:
            goal = self.perform(now, on_target)
            if goal is not None:
                return goal
            self.next_whim = max(self.next_whim, now + 5)
        if self.glance_active(now):
            return self.glance
        self.glance = None
        if person:
            if now >= self.next_whim and not person.looking and now - person.seen < 1 and abs(person.velocity) < 8:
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
