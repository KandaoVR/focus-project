"""Focus, awake. One loop: see, place it in the room, decide, move.

Only this loop talks to Studio. Ears and mouth are threads that post events. Every move
is a relative command that ends by itself, so a crash cannot leave the head turning.
"""
from collections import deque
from contextlib import nullcontext
import base64
import os
import queue
import re
import signal
import sys
import threading
import time
import traceback
import webbrowser

import cv2
import numpy as np

from . import config
from .brain import CHAT, MOVES, Brain
from .basic_gestures import PANEL_ACTIONS, commands as gesture_commands
from .calls import Calls
from .chat import Chat
from .duplex import Duplex
from .eyes import HOLDING, Eyes, Shake
from .faces import LOCAL
from .feedback import LIMIT, Recorder
from .gemini import Gemini
from .home import Homing
from .neck import DANCE_INTERVAL_SCALE, GAIN, LATENCY, SCAN_DOWN, TOP, Neck, travel_time
from .panorama import Panorama
from .people import People
from .slam import Map, bearing, project
from .sounds import CHARACTERS, GESTURES, Sounds
from .studio import MEETING, Studio, check
from .talk import Ears, Mouth, command, listener
from .things import Things
from .wake import WAKE, Wake

MODES = {"meeting", "resume", "focus", "spontaneous"}
ZOOM = .0093    # magnification per zoom level, measured. Level 100 is 1.93x.
LOST = "Could not see anything. Is the head stuck or facing the desk? Replug it, or add light, and retry."
BEDTIME = re.compile(r"\b(sleep|good ?night|nap|bed)\b|睡|晚安|休息")
DOWN = 34.      # chin on its chest
LENS = .4       # seconds until a zoom command is certainly on screen, measured .2


class ScanCancelled(RuntimeError):
    """A panel command ended the startup scan."""


class Alive:
    def __init__(self, studio, *, ears=False, speak=False, brain=True, mischief=.6, reel=False,
                 reach=75, watch_calls=True, things=False):
        self.s = studio
        self.direct_capture = getattr(studio, "direct_capture", False)
        self.room = Map()
        self.panorama = Panorama()
        self.room.on_keyframe = lambda frame, pose, boxes: self.panorama.add(frame, pose, self.room.focal, boxes)
        self.live = None               # one consistent (frame, pose, matches) for the panel
        self.ready = False
        self.boot = f"{time.time():.0f}"
        self.people = People()
        self.neck = Neck(studio, self.room, (reach, 22))
        self.neck.on_stuck = lambda axis: print(
            f"  the {('sideways', 'up and down')[axis]} motor does not answer, going on without it. Replug Focus to get it back", flush=True)
        self.events = queue.Queue()
        self.mouth = Mouth(self.events, [g for g in MOVES if g != "classic"], speak) if speak or (ears and brain) else None
        self.sounds = Sounds() if speak and not reel else None
        if self.mouth:
            self.mouth.sounds = self.sounds
        if self.sounds:
            self.neck.on_move = self.hum
        self.ears = Ears(self.events, muted=lambda: bool(self.mouth and self.mouth.busy or self.sounds and self.sounds.busy)) if ears else None
        self.recorder = Recorder()
        self.things = Things() if things else None
        self.eyes = Eyes() if things and speak else None
        self.wake_word = Wake() if ears else None
        if ears:
            self.ears.spot = self.wake_word
            self.ears.listen = self.listen
        self.leaving = False           # switched off on the panel, tucks itself in first
        self.user_at = -99.
        self.sharp = None              # the frame before it was made small
        self.shake, self.next_shake = Shake(), 0.
        if self.mouth:
            self.mouth.reach_for = self.reach_for
            self.mouth.open_line = lambda: self.converse(lambda text: None)
        self.duplex = bool(ears and speak and not reel)
        self.history = deque(maxlen=24)
        self.did = deque(maxlen=5)     # tool calls and what came of them
        if self.duplex:
            self.ears.converse = self.converse
        self.lens = 0                  # zoom level last sent
        self.lens_at = -9.
        self.lens_sure = True          # the camera confirmed it
        for part in (self.ears, self.mouth, self.sounds):
            if part:
                part.tap = self.recorder.add
        self.calls = Calls() if watch_calls and sys.platform == "darwin" else None
        self.options = dict(mischief=mischief, reel=reel)
        self.brain = None
        self.panel_dance_steps = None
        self.panel_gesture_moves = None
        self.panel_gesture_index = 0
        self.panel_gesture_start = 0.
        self.gate, self.gate_at, self.clear_since = None, 0., None
        self.call = None
        self.held = False              # meeting asked for by voice or panel
        self.lost_since = None
        self.frame = None
        self.fps = 0.
        self.stopping = threading.Event()
        self.settings = {}             # what the buttons were set to, kept by Stage while we are off

    # Sensing

    def snapshot(self):
        if hasattr(self.s, "frame"):
            frame = self.s.frame()
        else:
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
        if not s["preview_enabled"] and not self.direct_capture:
            return "preview off"
        # We always leave the camera in manual. Anything else is a hand on the controls.
        if self.gate is None and s["current_mode"] != "manual":
            return "taken over"
        return None

    def enter(self, gate, now):
        """Go normal. Quiet first, then hand the camera to Studio's own tracking."""
        self.stop_panel_dance()
        if self.homing_at is not None:
            self.s.call("stop_move_gimbal")
            self.homing_at = None
        if self.direct_capture:
            self.s.pause_capture()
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
            for _ in range(8):          # a dropped zoom command would crop you for the whole call
                if self.lens_sure:
                    break
                time.sleep(LENS + .05)
                self.check_lens(time.monotonic())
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
        elif gate is not None:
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
                self.things.offer(self.frame, self.room.pose, focal, now, [f[:4] for f in faces], self.sharp)
        self.live = self.frame, self.room.pose.copy(), self.room.matched[:120], focal
        if not still and not self.room.tracked:
            return faces, []            # turning, and no idea how far: a bearing now would send it chasing ghosts
        arrived = self.people.update(self.frame, faces, self.room.pose, focal, now)
        return faces, arrived

    def set_lens(self, level, now):
        if not self.direct_capture and level != self.lens:
            self.s.call("set_zoom", level=level)
            self.lens, self.lens_at, self.lens_sure = level, now, False

    def check_lens(self, now):
        """Studio sometimes drops a zoom command. Believe the camera, not the order."""
        if self.direct_capture or self.lens_sure or now - self.lens_at < LENS:
            return
        self.lens_sure = abs(self.s.call("get_camera_settings")["zoom_level"] - self.lens) < 2
        if not self.lens_sure:
            self.s.call("set_zoom", level=self.lens)
            self.lens_at = now

    def zoomed(self, now):
        """Anything but certainly wide. The head and the map wait for this."""
        return self.lens > 0 or not self.lens_sure

    def prepare_map_view(self):
        # Direct capture can inherit a hardware crop even when our local lens is zero.
        if self.s.call("get_camera_settings").get("zoom_level") != 0:
            with self.s.preview_for_zoom() if self.direct_capture else nullcontext():
                for _ in range(3):
                    self.s.call("set_zoom", level=0)
                    time.sleep(LENS + .05)
                    if self.s.call("get_camera_settings").get("zoom_level") == 0:
                        break
                else:
                    raise RuntimeError("Cannot start mapping: Studio did not confirm maximum field of view")
        self.lens, self.lens_sure = 0, True
        self.frame = self.snapshot()  # confirm wide video is available before moving the head

    # Waking up

    def wake(self, span=120):
        """Move around, learn the room, come home, nod."""
        last = False
        while True:
            self.sit_out()
            try:
                if self.recall():
                    return
                return self.learn(span)
            except RuntimeError as error:
                if str(error) == "Scan ended: meeting":
                    self.room.reset()
                    continue
                if str(error) == "Scan ended: taken over":
                    raise RuntimeError("Studio left manual mode during the scan. Switch Studio to Manual, then press Turn on to retry.") from error
                if str(error) != LOST:
                    raise
                if self.room.points >= 25 or self.people.visible(time.monotonic()):
                    return self.begin_small()
                if last:
                    raise
                last = True
                print("  once more", flush=True)
                self.room.reset()

    def think_up(self):
        self.brain = Brain(self.room, self.people, time.monotonic(), say=self.say, **self.options)
        self.brain.things = self.things
        self.brain.remark = self.remark
        self.brain.grow = self.quick

    def recall(self):
        """Switched off and on again: lift the head and look. If the room is the one we know, that is all."""
        past = self.known               # kept until it is settled, so Turn off halfway forgets nothing
        if past is None:
            return False
        started = time.monotonic()
        self.prepare_map_view()
        self.heed()
        past.room.on_keyframe = self.room.on_keyframe
        self.room = self.neck.room = past.room
        self.panorama = past.panorama
        pan, down = past.neck.end
        self.neck.end = np.array([pan, 0.])
        self.move(-float(down), 1)
        self.settle(3)
        for _ in range(8):
            self.heed()
            self.see(time.monotonic(), self.neck.end, still=False)
            if self.room.tracked:
                break
        else:
            self.known = None
            print("  somebody moved it, starting over", flush=True)
            return False
        self.known = None
        self.neck.end = self.room.pose.copy()
        if self.things and past.things:
            self.things.all = past.things.all
        self.think_up()
        print(f"Ready · knows this room, {time.monotonic() - started:.1f}s", flush=True)
        self.brain.next_whim = time.monotonic() + 10
        self.ready = True
        return True

    def begin_small(self):
        """People fill the view. They are the point, so start with them and learn the room when it shows."""
        for axis in (1, 0):
            if abs(self.neck.end[axis]) > 2:
                self.move(-float(self.neck.end[axis]), axis)
        self.settle(3)
        self.room.reset()
        self.panorama.__init__()
        self.people.tracks.clear()
        self.neck.end = np.zeros(2)
        print("Ready · too busy here to map the room, learning it on the way", flush=True)
        self.brain.next_whim = time.monotonic() + 10
        self.ready = True

    def sit_out(self):
        """No first look around in the middle of a call."""
        clear = 0
        while True:
            self.heed()
            now = time.monotonic()
            if self.status() == "meeting":
                if self.direct_capture:
                    self.s.pause_capture()
                clear = now + 4
            elif now >= clear:
                return
            time.sleep(.2)

    def heed(self):
        """The loop is not running yet, so the buttons are read here. Stop and Off mean now."""
        if self.stopping.is_set():
            raise KeyboardInterrupt
        while True:
            try:
                kind, value, *_ = self.events.get_nowait()
            except queue.Empty:
                return
            if kind != "panel":
                continue
            name, arg = value
            if name == "stop" or (name, arg) == ("power", "off"):
                self.s.call("stop_move_gimbal")
                if name == "power":
                    self.leaving = True
                    self.tuck_in()
                button = "Turn off" if name == "power" else "Stop moving"
                raise ScanCancelled(f"Stopped during room scan: {button}")
            if name in {"mic", "voice", "character"}:
                self.settings[name] = arg
            elif name in MODES:
                self.held = name == "meeting"
                self.settings["mode"] = name

    def home(self, now):
        self.home_sequence = Homing(self.s, speed=int(os.getenv("FOCUS_HOME_SPEED", "90")))
        self.homing_at = now
        self.home_sequence.advance(now)
        self.neck.early, self.neck.order = False, None
        self.neck.busy_until = now

    def advance_home(self, now):
        try:
            complete = self.home_sequence.advance(now)
        except Exception:
            self.s.call("stop_move_gimbal")
            self.homing_at = None
            raise
        if complete:
            self.homing_at = None
            self.neck.end, self.neck.misses = np.zeros(2), [0, 0]
        return complete

    def homing(self, now):
        if self.brain.frozen or self.leaving:
            self.s.call("stop_move_gimbal")
            self.homing_at = None
            return False
        if not self.advance_home(now):
            return True
        if self.brain.playing == "wakes":       # now the look around
            person = self.brain.person(now)
            self.brain.play("wakes", now, person.at if person else self.room.places["home"])
        return False

    def tuck_in(self):
        """Off is head down, whatever it was doing."""
        # Halfway through homing nobody knows how high the head is. Down to the stop is always down.
        left = 90. if self.homing_at else float(DOWN - self.neck.end[1])
        self.homing_at = None
        if left > 5:
            self.s.call("move_gimbal", direction="down", angle=round(left * GAIN, 1), type="relative", speed=90, timeout=4000)
            time.sleep(LATENCY + travel_time(left, 1) + .2)
            self.neck.end = np.array([self.neck.end[0], DOWN])

    def settle(self, timeout=5, needed=5):
        """The frame once the head is really still. A blurred first view matches nothing later."""
        before, calm, end = None, 0, time.monotonic() + timeout
        while calm < needed and time.monotonic() < end:
            self.heed()
            frame = self.frame = self.snapshot()
            small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90), interpolation=cv2.INTER_AREA).astype(np.int16)
            calm = calm + 1 if before is not None and np.abs(small - before).mean() < 3 else 0
            before = small
        return frame

    def learn(self, span):
        started = time.monotonic()
        print("Waking up · clear the space around the head", flush=True)
        self.prepare_map_view()
        self.heed()
        self.home(time.monotonic())
        while not self.advance_home(time.monotonic()):
            self.heed()
            if reason := self.status():
                self.s.call("stop_move_gimbal")
                self.homing_at = None
                raise RuntimeError(f"Scan ended: {reason}")
            self.frame = self.snapshot()
        self.settle(12, 5 if self.quick else 40)
        # The lens may have been focused on the desk. It needs 4 to 6 s, some of them spent above.
        end = time.monotonic() + 3
        while time.monotonic() < end:
            self.heed()
            self.frame = self.snapshot()
        self.settle()
        self.think_up()
        self.room.reset()
        self.panorama.__init__()
        self.neck.end = np.zeros(2)
        self.see(time.monotonic(), self.neck.end)
        # Small steps outward so that every view overlaps the last one.
        self.travel((0, 0))
        blank = False                   # a plain wall or a dark corner on one side ends that side, not the scan
        for axis, sign, extent in () if self.quick else ((0, -1, span), (0, 1, span), (1, -1, 60), (1, 1, SCAN_DOWN)):
            distances = [*range(12, extent, 12), extent]
            # On the mapped return path, localize between longer moves instead
            # of stopping at every outbound keyframe again.
            for index, distance in enumerate(distances + list(range(extent - 36, 0, -36)) + [0]):
                angle = sign * distance
                # Use the horizontal return stops for a second, raised strip.
                raised = axis == 0 and index >= len(distances) and distance > 0
                target = (angle, -18 if raised else 0) if axis == 0 else (0, angle)
                try:
                    self.travel(target)
                except RuntimeError as error:
                    if str(error) != LOST:
                        raise
                    if axis == 0 and not raised:
                        self.back_from_blank(sign)
                        self.travel((0, 0))
                        blank = True
                    else:
                        self.level_after_pitch_loss()
                    break
            else:
                continue
            if blank:
                blank = False
                continue
            break  # finish this scan with the views already collected
        error = float(np.linalg.norm(self.room.pose))
        if len(self.room.frames) < (1 if self.quick else 3) or not self.room.tracked:
            raise RuntimeError(LOST)
        elapsed = time.monotonic() - started
        print(f"Ready · {len(self.room.frames)} views mapped in {elapsed:.1f}s, {error:.1f}° from home", flush=True)
        self.brain.next_whim = time.monotonic() + 10
        self.ready = True

    def back_from_blank(self, sign):
        """Nothing to recognise on this side. Back to a view well inside what it knows, or give up if there is none."""
        pose = self.room.pose.copy()
        known = [k.pose[0] for k in self.room.frames if sign * (pose[0] - k.pose[0]) >= 20 and sign * k.pose[0] > -5]
        if len(self.room.frames) < 3 or not known:
            raise RuntimeError(LOST)
        goal = max(known, key=lambda pan: sign * pan)
        print(f"  nothing to recognise at {pose[0]:.0f} degrees, that side ends here", flush=True)
        self.find_again(pose, float(goal - pose[0]), 0)

    def level_after_pitch_loss(self):
        print("  pitch scan lost tracking, returning pitch to level", flush=True)
        pose = self.room.pose.copy()
        self.find_again(pose, -float(pose[1]), 1)

    def find_again(self, pose, degrees, axis):
        """Move back by what the motor knows, then wait until the map agrees."""
        self.heed()
        if reason := self.status():
            raise RuntimeError(f"Scan ended: {reason}")
        if abs(degrees) > 1:
            self.move(degrees, axis=axis)
        pose[axis] += degrees
        self.neck.end = pose.copy()
        self.neck.order = None
        self.neck.early = False
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            self.heed()
            if reason := self.status():
                raise RuntimeError(f"Scan ended: {reason}")
            self.see(time.monotonic(), pose, still=False)
            if self.room.tracked and len(self.room.frames) >= 3:
                self.neck.end = self.room.pose.copy()
                return
        raise RuntimeError(LOST)

    def move(self, degrees, axis):
        self.s.call("move_gimbal", direction=(("left", "right"), ("up", "down"))[axis][degrees > 0],
                    angle=round(abs(degrees) * GAIN, 1), type="relative", speed=90, timeout=4000)
        end = time.monotonic() + .55 + abs(degrees) / 38 + .15
        while time.monotonic() < end:
            time.sleep(.05)
            self.heed()

    def travel(self, target, timeout=6):
        """Blocking move used only for the scan. Still checks for calls and hands."""
        end = time.monotonic() + timeout
        last = unknown = None
        while time.monotonic() < end:
            self.heed()
            if reason := self.status():
                raise RuntimeError(f"Scan ended: {reason}")
            now = time.monotonic()
            moving = self.neck.moving(now)
            faces, _ = self.see(now, self.neck.expected(now), False)
            if moving:
                last, unknown = None, None
                continue
            if not self.room.tracked:
                last, unknown = None, unknown or now
                # Clear picture, nothing familiar: people cover what the last view showed. The motor knows how far it went.
                if now - unknown > 1.5 and self.room.points >= 80 and self.room.frames:
                    self.room.adopt(self.frame)
                continue
            # Two still frames must agree. One may have been in flight from before the move.
            settled = last is not None and np.linalg.norm(self.room.pose - last) < 1
            last = self.room.pose.copy()
            if settled:
                # The second stable frame already has a pose and extracted features.
                boxes = [face[:4] for face in faces]
                if min(np.linalg.norm(k.pose - last) for k in self.room.frames) > 8:
                    self.room.adopt(self.frame, boxes)
                if self.things and self.room.tracked:
                    self.things.offer(self.frame, last, self.room.focal, now, boxes, self.sharp)
                if self.neck.aim(target, time.monotonic(), dead=2.5, scanning=True):
                    return
                last = None
        r = self.room
        print(f"  skipped view {target}: {'at' if r.tracked else 'lost near'} {r.pose.round(1)}, "
              f"{r.points} details, {r.inliers} matched, {len(r.frames)} views", flush=True)
        if not r.tracked:               # standing still, it will not find itself again
            raise RuntimeError(LOST)

    def say(self, note, act=False):
        """Unprompted lines. Never over somebody else."""
        if self.gate or self.held or self.brain.asleep or self.brain.talking or self.mouth and self.mouth.silent:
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
        return bool(self.mouth and not self.gate and not self.held and self.mouth.say(self.scene() + text, act=act))

    def scene(self):
        """Plain facts for the mouth, so it has something true to say. Labels only, no names, no pictures."""
        def side(at):
            pan, tilt = at - self.room.pose
            return " and ".join(w for w in ("left" if pan < -8 else "right" if pan > 8 else "",
                                            "up" if tilt < -8 else "down" if tilt > 8 else "") if w) or "ahead"
        seen = ", ".join(f"{t.name} #{t.id} ({side(t.at)}{': ' + t.about if t.about else ''})" for t in (self.things.known if self.things else [])[:14])
        now = time.monotonic()
        # Everybody from the last 20 s, not only who is in view this instant. Somebody turning round has not left.
        people = [f"a person #{p.id} ({side(p.at)}, {'looking at you' if p.looking else 'busy with something else'}"
                  f"{'' if now - p.seen < 2 else f', last seen {now - p.seen:.0f} s ago'})" for p in list(self.people.tracks)]
        return (f"[Facts. Things you can see in the room: {seen or 'nothing you can name yet'}. "
                f"Faces you noticed lately: {'; '.join(people) or 'none'}. Faces turned away are missing here, so this is never a head count.] ")

    def context(self):
        """For the part that decides what the body does: the room, the talk so far, and what it just did."""
        talk = "\n".join(f"{'They' if role == 'user' else 'You'}: {text}" for at, role, text in list(self.history)[-8:] if time.monotonic() - at < 300)
        chart = self.chart(np.round(self.room.pose / 5) * 5, self.room.focal * (1 + ZOOM * max(self.lens, 0)))
        return (f"Notes. {self.scene()}\n{chart}\nThe conversation so far:\n{talk or '(just started)'}\n"
                f"What you did last:\n{chr(10).join(self.did) or '(nothing yet)'}")

    def missing(self, target):
        known = ", ".join(f"{t.name} #{t.id}{': ' + t.about if t.about else ''}" for t in (self.things.known if self.things else []))
        return f"Failed: nothing called {target}. You know: {known or 'nothing yet'}. Look at one of these by number if it is what they mean, else say you cannot find it."

    def converse(self, partial):
        # A session closes after a quiet minute. What was said lives on here, in memory only.
        recent = [(role, text) for at, role, text in self.history if time.monotonic() - at < 1800]
        service = config.current()
        if not service:
            raise ConnectionError("no key, open Settings")
        line = dict(openai=Duplex, gemini=Gemini).get(service["name"], Chat)
        return line(self.events, partial, self.mouth, self.act, self.scene(), MOVES, recent, self.context(), self.listen)

    def listen(self, events, partial):
        return listener(events, partial, self.wake_word)

    def act(self, name, args):
        """One tool call, remembered."""
        result = self.carry_out(name, args)
        what = " ".join([name, *map(str, args.values())])[:80]
        print(f"  does: {what}", flush=True)
        self.did.append(f"{what} -> {result if isinstance(result, str) else result[0]}"[:300])
        self.events.put(("tool", self.did[-1], time.monotonic(), 0))
        return result

    # What the reasoning model can do. Whatever moves the head returns the picture it sees there, so it never moves blind.

    def picture(self, text):
        """The answer to a tool call with a fresh picture, and what it needs to steer by it."""
        self.shot = self.room.pose.copy(), self.room.focal * (1 + ZOOM * max(self.lens, 0))
        return f"{text} {self.chart(*self.shot)}", self.sharp

    def chart(self, pose, focal):
        """The map in words: where the head points, what is in the picture and where, what is out of view and where."""
        inside, outside, now = [], [], time.monotonic()
        everything = [(f"{t.name} #{t.id}", t.at, "") for t in (self.things.known if self.things else [])[:14]]
        everything += [(f"person #{p.id}", p.at, "" if now - p.seen < 2 else f", {now - p.seen:.0f} s ago") for p in list(self.people.tracks)]
        for name, at, note in everything:
            yaw, pitch = np.radians(at)
            ray = np.array([[np.sin(yaw) * np.cos(pitch), np.sin(pitch), np.cos(yaw) * np.cos(pitch)]])
            x, y = project(ray, pose, focal)[0] / (640, 360)
            if abs(at[0] - pose[0]) < 60 and 0 <= x <= 1 and 0 <= y <= 1:
                inside.append(f"{name} at x {x:.2f} y {y:.2f}{note}")
            else:
                outside.append(f"{name} at pan {at[0]:+.0f} tilt {-at[1]:+.0f}{note}")
        reach, down = self.neck.reach
        box = self.panorama.box
        return (f"[Map. Head at pan {pose[0]:+.0f} tilt {-pose[1]:+.0f}, {'zoomed in' if self.lens > 0 else 'wide'}"
                f"{'' if self.room.tracked else ', estimated, this view is not on the map'}. "
                f"Reach: pan {-reach:.0f} to {reach:.0f}, tilt {-down:.0f} to {TOP:.0f}. "
                f"{'' if box is None else f'Seen so far: pan {box[0]:.0f} to {box[2]:.0f}, tilt {-box[3]:.0f} to {-box[1]:.0f}. '}"
                f"In this picture: {'; '.join(inside) or 'nothing on the map'}. Out of view: {'; '.join(outside) or 'nothing known'}.]")

    def gaze(self, at, seconds=9, timeout=3.5):
        """Point the head from a side thread and wait until it is there."""
        at = self.neck.within(at)
        self.events.put(("gaze", (at, seconds), time.monotonic(), 0))
        self.arrive(at, timeout)

    def arrive(self, at=None, timeout=3.5):
        began = time.monotonic()
        calm = 0
        while time.monotonic() - began < timeout and calm < 3:
            time.sleep(.1)
            now = time.monotonic()
            there = at is None or np.linalg.norm(self.room.pose - at) < 5
            calm = calm + 1 if now - began > .5 and there and not self.neck.moving(now) and not self.zoomed(now) else 0
        time.sleep(.15)                 # the picture trails the head

    def zoom_lands(self, timeout=5):
        if self.direct_capture:
            return False
        began = time.monotonic()
        while time.monotonic() - began < timeout:
            if self.lens > 0 and self.lens_sure and self.lens_at > began and time.monotonic() - self.lens_at > LENS + .25:
                return True
            time.sleep(.05)
        return False

    def look_around(self):
        """Left and right in one picture, about 120 degrees for the price of one."""
        faces = [p.at[1] for p in list(self.people.tracks)]
        tilt, views = float(np.median(faces)) if faces else float(self.room.pose[1]), []
        for pan in (-25, 25):
            self.gaze((pan, tilt))
            views.append(self.sharp)
        text, _ = self.picture("Two views side by side: turned 25 degrees left, then 25 right. They overlap, so somebody can be in both. Do not aim by this picture.")
        self.shot = None
        return text, np.hstack(views)

    def map_view(self):
        """The whole remembered room as one picture with degree lines, to find things that have no label."""
        box = self.bounds()
        view = self.panorama.render(box)
        wide = 1200
        view = cv2.resize(view, (wide, round(wide * view.shape[0] / view.shape[1])), interpolation=cv2.INTER_AREA)
        view = cv2.convertScaleAbs(view, alpha=2.2)     # the panel shows memory dimmed
        h, ink = view.shape[0], (90, 255, 190)
        for pan in range(int(np.ceil(box[0] / 20)) * 20, int(box[2]) + 1, 20):
            x = int((pan - box[0]) / (box[2] - box[0]) * wide)
            cv2.line(view, (x, 0), (x, h), ink, 1)
            cv2.putText(view, f"pan {pan:+d}", (x + 3, 14), cv2.FONT_HERSHEY_SIMPLEX, .45, ink, 1, cv2.LINE_AA)
        for pitch in range(int(np.ceil(box[1] / 20)) * 20, int(box[3]) + 1, 20):
            y = int((pitch - box[1]) / (box[3] - box[1]) * h)
            cv2.line(view, (0, y), (wide, y), ink, 1)
            cv2.putText(view, f"tilt {-pitch:+d}", (3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, .45, ink, 1, cv2.LINE_AA)
        self.shot = None
        return ("Your memory of the room, pieced together from earlier views, black where you never looked. Read pan and tilt off the lines and turn there, aim does not work on it. "
                "It is old: people in it may have moved or be in it twice, so never count or describe people from it. " + self.chart(self.room.pose, self.room.focal)), view

    def turn_to(self, word):
        """'person #3', 'the person on the left', 'left and down', 'him'. None when it is about something else."""
        tokens = re.findall(r"[a-z]+|\d+", word)
        someone = {"person", "people", "somebody", "someone", "him", "her", "them", "man", "woman", "boy", "girl", "kid", "child"} & set(tokens)
        steps = [dict(left=(-1, 0), right=(1, 0), up=(0, -1), down=(0, 1)).get({"lower": "down", "bottom": "down", "upper": "up", "top": "up"}.get(t, t))
                 for t in tokens]
        way = np.sum([s for s in steps if s] or [(0, 0)], axis=0)
        if not someone and (not way.any() or set(tokens) - {"left", "right", "up", "down", "lower", "bottom", "upper", "top", "and", "to", "the", "side", "corner"}):
            return None
        pose, tracks = self.room.pose.copy(), list(self.people.tracks)
        number = next((int(t) for t in tokens if t.isdigit()), None)
        if way[0]:
            tracks = [p for p in tracks if (p.at[0] - pose[0]) * way[0] > 3]
        elif number is None:            # "him" is not the one it is looking at already
            tracks = [p for p in tracks if abs(p.at[0] - pose[0]) > 10] or tracks
        found = next((p for p in tracks if p.id == number), None) or max(tracks, key=lambda p: p.seen, default=None) if someone else None
        if found is None and not way.any():
            return self.picture("Nobody was noticed there. Look around to find them.")
        self.gaze(found.at if found else pose + way * (30, 30 if way[1] < 0 else 15))
        return self.picture(f"Turned to person #{found.id}." if found else "Turned.")

    def aim_at(self, args):
        """A spot in the last picture, 0 to 1 from its top left corner."""
        if self.shot is None:
            return self.picture("There was no single picture to aim by. Here is one.")
        x, y = (float(np.clip(float(args.get(k, .5)), 0, 1)) for k in ("x", "y"))
        at = self.neck.within(bearing((x * 640, y * 360), *self.shot))
        if args.get("zoom") is True and not self.direct_capture:
            self.events.put(("closer", at, time.monotonic(), 0))
            return self.picture("Centred it and zoomed in." if self.zoom_lands() else "The zoom did not land.")
        self.gaze(at)
        if args.get("zoom") is True:
            return self.picture("Centred it. Zoom is unavailable in direct capture mode.")
        return self.picture("Centred it.")

    def carry_out(self, name, args):
        """A tool call from the live conversation, on its thread. Queue the move, wait for it, return the truth and mostly a picture."""
        value = str(next(iter(args.values()), ""))[:40].lower()
        def do(*order):
            self.events.put(("panel", order, time.monotonic(), 0))
        if name in {"look", "aim", "turn", "see", "map"} and self.brain.asleep:
            return "You are asleep with your head down and see nothing. Do not answer from memory, say you were asleep."
        if name in {"look", "aim", "turn"} and (self.brain.frozen or self.gate):
            return "You were told to stop, so you cannot move until they say go on. Say so."
        if name == "look":
            word = value.strip()
            word = {"sky": "up", "the sky": "up", "ceiling": "up", "the ceiling": "up"}.get(word, word)
            if word in {"around", "room"}:
                return self.look_around()
            if word in {"me", "person", "user", "you"}:
                do("look_me", None)
                self.arrive()
                return self.picture("Looking at them.")
            if word in {"this", "that", "it"}:
                if self.direct_capture:
                    return self.picture("Zoom is unavailable in direct capture mode. Here is the current view.")
                do("closer", None)
                return self.picture("Zoomed in on what they hold up." if self.zoom_lands() else "The zoom did not land.")
            if any(k in word or word in k for k in self.room.places):
                do("look_place", word)
                self.arrive()
                return self.picture(f"Looking at {word}.")
            if turned := self.turn_to(word):
                return turned
            thing = self.things.find(word, self.room.pose) if self.things else None
            if thing is None:
                return self.picture(f"{word} is not on the map, so the head did not move. That does not mean it is not here. If it is in this picture, aim at it. Else look around for it.")
            if self.direct_capture:
                self.gaze(thing.at)
                return self.picture(f"Looking at the {thing.name}. Zoom is unavailable in direct capture mode.")
            self.events.put(("inspect", thing, time.monotonic(), 0))
            return self.picture(f"Zoomed in on the {thing.name}." if self.zoom_lands() else "The zoom did not land.")
        if name == "map":
            return self.map_view()
        if name == "turn":
            wish = np.array([float(args.get("pan", 0)), -float(args.get("tilt", 0))])
            at = self.neck.within(wish)
            self.gaze(at)
            return self.picture("Turned." if np.allclose(at, wish) else "That is out of reach, turned as far as the head goes.")
        if name == "aim":
            return self.aim_at(args)
        if name == "see":
            return self.picture("Now.")
        if name == "gesture" and value in MOVES:
            do(value, None)
            return f"Doing {value}."
        if name == "remember" and value:
            do("remember", value[:20])
            return f"Remembered this spot as {value[:20]}."
        if name == "zoom_out":
            if self.direct_capture:
                return self.picture("Direct capture uses a fixed view; zoom is unavailable.")
            do(name, None)
            end = time.monotonic() + 3
            time.sleep(.3)
            while self.zoomed(time.monotonic()) and time.monotonic() < end:
                time.sleep(.05)
            return "The camera did not zoom out yet. Say so." if self.zoomed(time.monotonic()) else self.picture("Zoomed out, confirmed by the camera.")
        if name == "sleep":
            now = time.monotonic()      # an overheard word sent it to bed in the middle of a question
            words = " ".join([t for at, role, t in list(self.history)[-6:] if role == "user" and now - at < 25]
                             + [getattr(self.ears and self.ears.link, "heard", "") or ""]).lower()
            if not BEDTIME.search(words):
                return "They did not ask you to sleep. Stay awake and go on with what they asked."
            do(name, None)
            return "Done."
        if name == "character" and value in CHARACTERS:
            do(name, value)
            return f"You sound like {value} from now on."
        if name == "mode" and value in {"meeting", "focus", "spontaneous"}:
            do(value, None)
            return f"Switching to {value} mode."
        return "You cannot do that."

    def close_up(self, question, timeout=5, asked=False):
        """Wait until the zoom has landed, then look properly. Runs on a side thread."""
        if not self.zoom_lands(timeout) or not self.eyes:
            return ""
        return (self.eyes.asked if asked else self.eyes.ask)(self.sharp, question)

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
        if where is None or b.talking or b.frozen or b.asleep or now < self.next_shake \
                or now - self.user_at < 6 or getattr(self.ears and self.ears.link, "waiting", 0):   # it is busy with your question
            return
        self.next_shake = now + 20
        b.note(now, "something is waving, has a look")
        person = b.person(now)
        b.closer(bearing(where, self.room.pose, self.room.focal), now, person.at if person else self.room.pose)
        if now - self.user_at < CHAT:       # otherwise it just looks
            self.remark("", "they are waving something at you and you zoomed in on it", HOLDING)

    def reach_for(self, target):
        """Called from the mouth's thread. Queues the look, returns what is true."""
        thing = self.things.find(target, self.room.pose) if self.things else None
        if thing is None:
            return self.missing(target)
        if self.direct_capture:
            self.gaze(thing.at)
            return f"Looked at the {thing.name} without zooming in."
        self.events.put(("inspect", thing, time.monotonic(), 0))
        saw = self.close_up(f"Describe the {target} in the middle of this picture in a few words: kind and colour.", asked=True)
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
            if kind == "gaze":
                if not self.gate and not self.brain.frozen:
                    self.brain.look(value[0], now, value[1])
                continue
            if kind == "closer":
                if not self.gate and not self.brain.frozen:
                    person = self.brain.person(now)
                    self.brain.closer(value, now, person.at if person else self.room.pose)
                continue
            if kind == "inspect":
                if not self.gate and not self.brain.frozen:
                    person = self.brain.person(now)
                    self.brain.inspect(value, now, person.at if person else None, 2.5)
                continue
            if kind in {"heard", "said", "bang", "gesture", "panel", "tool"}:
                # Filed when spoken, not when the transcript arrived.
                self.recorder.add({"heard": "you", "said": "focus"}.get(kind, kind), start,
                                  f"{value!r}, transcribed {now - end:.1f} s after you finished" if kind == "heard" else repr(value))
            if kind == "error":
                self.brain.note(now, value)
            elif kind == "searching":
                self.brain.note(now, "looks it up on the web")
                self.cue("idea")
            elif kind == "said":
                self.brain.note(now, f"says: {value}")
                self.brain.chat_at = now
                if now - self.user_at < 15:
                    self.brain.busy_at = now    # it was talking with somebody, not just hearing the TV
                self.history.append((now, "assistant", value))
            elif kind == "wake":
                if self.gate:
                    continue
                self.recorder.add("you", start, repr(value))
                self.brain.note(now, f"you: {value}")
                self.brain.wake_up(now)
                self.history.append((now, "user", value))
                if len(WAKE.sub("", value).split()) > 2:     # "Hey Focus" alone wants no speech, a question does
                    self.think(f'They said: "{value}"')
            elif kind == "panel" and value[0] == "power":
                if value[1] == "off":
                    self.stop_panel_dance()
                    self.leaving = True         # now, without a good night. run() puts the head down
                    if self.neck.moving(now) or self.homing_at:
                        self.s.call("stop_move_gimbal")
                        self.neck.end = self.neck.expected(now)
                    self.stopping.set()
                    return
            elif kind == "panel" and value[0] == "character":
                self.cast(value[1], now)
            elif kind == "panel" and value[0] == "dance":
                if self.gate not in (None, "taken over") or self.leaving or self.held:
                    continue
                if self.status() not in (None, "taken over"):
                    continue
                self.stop_panel_dance()
                try:
                    self.s.ensure_manual()
                except (RuntimeError, TimeoutError) as error:
                    self.brain.note(now, f"Dance not started: {error}")
                    continue
                if self.gate == "taken over":
                    self.leave(now)
                self.brain.obey("dance", None, now)
                self.panel_dance_steps = self.brain.steps
                self.dance_pose = self.room.pose.copy()
                self.dance_next = self.dance_end = now
                self.on_target = False
            elif kind == "panel" and value[0] in PANEL_ACTIONS:
                if self.gate not in (None, "taken over") or self.leaving or self.held:
                    continue
                if self.status() not in (None, "taken over"):
                    continue
                self.stop_panel_dance()
                try:
                    self.s.ensure_manual()
                    if self.gate == "taken over":
                        self.leave(now)
                    if not self.brain.frozen:
                        self.brain.cancel()
                    self.panel_gesture_moves = list(gesture_commands(value[0], bpm=255, tilt=self.room.pose[1]))
                    circle = value[0] == "small_circle"
                    self.panel_gesture_speed = 80 if circle else 88
                    self.panel_gesture_interval = .050 if circle else None
                    self.panel_gesture_index = 0
                    self.panel_gesture_start = time.monotonic()
                    self.panel_gesture_end = self.panel_gesture_start
                    if value[0] == "peekaboo":
                        from .secret import GIF_SECONDS
                        self.panel_gesture_end += GIF_SECONDS
                except (RuntimeError, TimeoutError) as error:
                    self.brain.note(now, f"Gesture not started: {error}")
                    self.panel_gesture_moves = None
            elif kind == "panel" and value[0] == "gimbal":
                if self.gate not in (None, "taken over") or self.leaving or self.held:
                    continue
                direction, _, speed = (value[1] or "").partition(":")
                try:
                    self.stop_panel_dance()
                    if direction == "stop":
                        self.s.call("stop_move_gimbal")
                    elif direction in {"up", "down", "left", "right"} and speed in {"step", "10", "20", "60"} and (speed == "step" or now - start < .6):
                        self.s.ensure_manual()
                        if self.gate == "taken over":
                            self.gate = None
                            self.room.tracked = False
                            if self.ears and not self.mic_off:
                                self.ears.enabled.set()
                        if not self.brain.frozen:
                            self.brain.obey("stop", None, now)
                        self.neck.early, self.neck.order = False, None
                        if speed == "step":
                            self.s.call("move_gimbal", direction=direction, type="relative", angle=4, speed=20 if direction in ("left", "right") else 10, timeout=4000)
                        else:
                            self.s.call("start_move_gimbal", direction=direction, speed=int(speed), time=-1)
                except (RuntimeError, TimeoutError) as error:
                    self.brain.note(now, f"Manual control: {error}")
            elif kind == "panel" and value[0] in {"voice", "mic"}:
                self.toggle(*value, now)
            elif kind == "panel":
                if value[0] == "stop":
                    self.stop_panel_dance()
                if value[0] == "zoom_out" and self.lens_sure and not self.direct_capture:
                    self.lens, self.lens_sure, self.lens_at = 0, False, now - LENS
                self.change(self.brain.obey(*value, now) if value[0] in MODES or not self.gate else None, now)
            elif self.gate:
                continue
            elif kind == "chat":
                self.recorder.add("you", start, repr(value))
                self.brain.overhear(value, now)
                self.brain.chat_at = self.user_at = now
                self.history.append((now, "user", value))
                found = command(value)
                if found and found[0] == "stop" and len(value) < 25:   # too urgent for a round trip
                    self.change(self.brain.obey("stop", None, now), now)
            elif kind == "bang":
                self.brain.bang(now)
            elif kind == "gesture" and not self.brain.frozen:
                self.brain.play(value, now)
            elif kind == "heard":
                self.user_at = now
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
        self.settings[what] = setting
        if what == "voice" and self.mouth:
            self.mouth.silent = off
            if self.sounds:
                self.sounds.off = off
            if off:
                self.mouth.hush()
        elif what == "mic" and self.ears:
            self.mic_off = off
            if off:
                self.ears.enabled.clear()
            elif not self.gate:
                self.ears.enabled.set()
        self.brain.note(now, f"{'voice' if what == 'voice' else 'microphone'} {'muted' if off else 'on'}")

    def cast(self, character, now, greet=True):
        """Who it sounds like from here on."""
        if self.sounds is None or character not in CHARACTERS:
            return
        self.settings["character"] = character
        self.mouth.hush()
        self.sounds.character = character
        self.brain.note(now, f"sounds like {character.title()}")
        if greet and not self.gate and not self.brain.asleep and not (self.ears and self.ears.link):   # in a talk the answer is the greeting
            self.cue("hello") if self.sounds.wordless else self.think("[they just gave you back your speaking voice. say hi in three words]")

    def cue(self, name, gain=.16):
        """A few notes, never into a call, over a talker or while muted."""
        if self.sounds and not (self.gate or self.held or self.brain.talking or self.mouth.busy):
            self.sounds.cue(name, gain)

    def hum(self, degrees, seconds):
        """The sound of the head turning. Small corrections stay silent, and so does everything while you talk."""
        b = self.brain
        quiet = b.idle or not (b.playing or b.glance is not None)
        if self.gate or self.held or b.talking or self.mouth.busy or abs(degrees) < (12 if quiet else 6):
            return
        self.sounds.move(degrees, seconds, LATENCY, .035 if quiet else .07)

    def gesture_cue(self, now):
        """A gesture that answers you comes with its notes. What it does by itself only has the motor."""
        b = self.brain
        if b.playing != self.cued:
            self.cued = b.playing
            if b.playing in GESTURES and not b.idle and (b.playing != "hm" or now - self.hm_at > 30):
                self.hm_at = now if b.playing == "hm" else self.hm_at
                self.cue(GESTURES[b.playing], .08 if b.playing == "hm" else .16)

    def change(self, mode, now):
        if mode in MODES:
            self.settings["mode"] = mode if mode != "resume" else self.brain.style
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
                self.brain.note(now, f"{mode} mode")
                if self.duplex:
                    self.ears.converse = self.converse if mode == "spontaneous" else None
            MEETING.unlink(missing_ok=True)
            if self.gate == "taken over":
                self.leave(now)

    # The loop

    def stop_panel_dance(self):
        self.stop_panel_gesture()
        if self.panel_dance_steps is not None:
            self.s.call("stop_move_gimbal")
            self.panel_dance_steps = None
            if self.brain.playing == "dance":
                self.brain.cancel()

    def stop_panel_gesture(self):
        if self.panel_gesture_moves is not None:
            self.s.call("stop_move_gimbal")
            self.panel_gesture_moves = None
            self.panel_gesture_index = 0

    def queued_basic_gesture(self, now):
        if self.panel_gesture_index >= len(self.panel_gesture_moves):
            if now >= self.panel_gesture_end:
                self.panel_gesture_moves = None
            return
        when, direction, angle = self.panel_gesture_moves[self.panel_gesture_index]
        sent = time.monotonic()
        deadline = self.panel_gesture_start
        if self.panel_gesture_interval is None:
            deadline += when
        if sent < deadline:
            return
        if self.panel_gesture_interval is not None:
            # Like the standalone runner, count from dispatch, not from the first beat.
            self.panel_gesture_start = sent + self.panel_gesture_interval
        self.s.command("move_gimbal", direction=direction, angle=angle,
                       type="relative", speed=self.panel_gesture_speed, timeout=4000)
        self.panel_gesture_index += 1
        move_end = time.monotonic() + LATENCY + travel_time(angle / GAIN, int(direction in ("up", "down")))
        self.panel_gesture_end = max(self.panel_gesture_end, move_end)

    def queued_dance(self, now):
        """Feed the firmware queue without waiting for visual arrival at each beat."""
        self.gesture_cue(now)
        self.set_lens(0, now)
        self.check_lens(now)
        if self.zoomed(now):
            time.sleep(.02)
            return
        if self.panel_dance_steps:
            time.sleep(max(0, self.dance_next - time.monotonic()))
            step = self.panel_dance_steps.popleft()
            target = self.neck.within(step.target)
            delta = target - self.dance_pose
            axis = int(np.argmax(np.abs(delta)))
            degrees = delta[axis]
            if abs(degrees) < .1:
                return
            direction = (("left", "right"), ("up", "down"))[axis][int(degrees > 0)]
            sent = time.monotonic()
            self.s.call("move_gimbal", direction=direction, angle=round(abs(degrees)*GAIN, 1),
                        type="relative", speed=88, timeout=4000)
            duration = travel_time(degrees, axis)
            self.dance_pose[axis] = target[axis]
            self.dance_next = sent + duration * DANCE_INTERVAL_SCALE
            self.dance_end = max(self.dance_end, sent + LATENCY) + duration
        elif now < self.dance_end:
            self.see(now, self.dance_pose, False)
        else:
            self.panel_dance_steps = None
            self.brain.cancel()
            self.on_target = False

    def tick(self):
        now = time.monotonic()
        self.handle(now)
        if self.leaving:
            return
        gate = self.status()
        if self.gate or self.recorder.on and self.recorder.elapsed(now) < LIMIT:
            self.brain.busy_at = now    # no dozing off in the middle of this
        if self.gate:
            self.waiting(gate, now)
            time.sleep(.2)
            return
        if gate or self.held:
            self.enter(gate or "meeting", now)
            return
        if self.panel_dance_steps is not None:
            if self.brain.playing == "dance" and self.panel_dance_steps is self.brain.steps:
                try:
                    self.queued_dance(now)
                except (RuntimeError, TimeoutError) as error:
                    self.stop_panel_dance()
                    self.brain.note(now, f"Dance interrupted: {error}")
                return
            self.stop_panel_dance()
        if self.panel_gesture_moves is not None:
            try:
                self.queued_basic_gesture(now)
            except (RuntimeError, TimeoutError) as error:
                self.stop_panel_gesture()
                self.brain.note(now, f"Gesture interrupted: {error}")
            return
        if self.ears:
            # A moment to say good night, then the line is cut.
            if self.brain.asleep and (now - self.brain.asleep_at > 7 or not self.ears.link):
                self.ears.asleep.set()
            elif not self.brain.asleep:
                self.ears.asleep.clear()
        self.neck.reach[1] = 36 if self.brain.asleep else 22      # chin on its chest
        if self.brain.asleep and not self.brain.playing:
            time.sleep(.25)             # nothing to see, spare the Mac
        self.brain.talking = bool(self.ears and self.ears.state == "hearing")
        # Only while you talk. News of every turn of its head made it narrate them, unasked.
        if self.ears and self.ears.link and self.brain.talking and now - self.told_at > 3:
            self.told_at = now
            try:
                self.ears.link.tell(self.scene())
                self.ears.link.brief(self.context())
            except Exception:
                pass                    # it is closing
        if self.was_asleep and not self.brain.asleep:
            self.home(now)
        self.was_asleep = self.brain.asleep
        moving = self.neck.moving(now) or bool(self.homing_at)
        faces, arrived = self.see(now, self.neck.expected(now), not moving)
        now = time.monotonic()
        self.notice(now, faces, not moving)
        self.neck.arrived(now)
        self.recorder.add("frame", now, self.frame)
        if self.homing_at and self.homing(now):
            self.gesture_cue(now)
            self.sure_at = now
            return
        self.moved_base(now, moving)
        on_target = self.on_target
        # Consume a dance handoff on this frame, not on the frame after aim notices it.
        if (self.brain.playing == "dance" and self.brain.current and self.brain.steps
                and self.brain.current.hold == 0 and not self.zoomed(now)):
            on_target = on_target or self.neck.can_handoff(self.brain.goal, now)
        target = self.brain.tick(now, on_target, arrived)
        target = self.steady(now, moving, target)
        self.gesture_cue(now)
        self.on_target = False
        if self.lens_sure:
            self.set_lens(self.brain.zoom, now)
        self.check_lens(now)
        if target is not None and not self.zoomed(now):
            # Beats without a hold run into each other instead of settling. The last one settles.
            self.neck.quick = bool(self.brain.playing and self.brain.current and self.brain.steps and self.brain.current.hold == 0)
            self.neck.slow = bool(self.brain.playing and self.brain.current and self.brain.current.slow)
            # A hold starts once the pose reads. The small second-axis trim overlaps it.
            # A close-up has to be centred first, the head cannot trim while zoomed.
            zoom_next = not self.direct_capture and self.brain.zoom_next
            near = self.neck.reads_as(target, now) and not zoom_next
            dancing = self.brain.playing == "dance"
            speed = {"hm": 80, "dance": 88}.get(self.brain.playing)
            self.on_target = self.neck.aim(target, now, dead=4 if zoom_next else 2,
                                           speed=speed, dance=dancing) or near
        if self.recorder.on:
            b = self.brain
            self.recorder.add("state", now, dict(
                pose=self.room.pose.round(1).tolist(), tracked=self.room.tracked, moving=self.neck.moving(now),
                target=None if target is None else np.round(target, 1).tolist(), playing=b.playing, frozen=b.frozen,
                lens=self.lens, things=[t.name for t in self.things.known] if self.things else [],
                people=[dict(id=p.id, name=p.name, at=p.at.round(1).tolist(), looking=p.looking)
                        for p in self.people.visible(now)], fps=round(self.fps, 1),
                mic=round(self.ears.level) if self.ears else None))

    known = None                   # the last performance, if its map may still be good
    quick = False                  # start after the first look, learn the room while playing
    shot = None                    # where the last picture for the model was taken, and its focal length
    on_target = False
    cued, hm_at = None, -99.
    mic_off = False
    homing_at = calm_since = calm_pose = None
    was_asleep = False
    sure_at, retreated = 0., False
    told_at = 0.

    def steady(self, now, moving, target):
        """Lost means no acting. Go home once, the best known view, then hold still."""
        if self.brain.frozen:
            return None
        if self.room.tracked or self.brain.asleep or self.people.visible(now):     # whoever it looks at is bearing enough
            self.sure_at, self.retreated = now, False
            return target
        if target is not None and target[1] < -20:     # a blank ceiling is not being lost either
            self.sure_at = now
            return target
        if self.lens > 0:                      # a close-up is not being lost
            self.sure_at = now
            return target
        if now - self.sure_at < 1.5 or now - self.brain.woke_at < 6:   # still lifting its head off the desk
            return target
        if self.brain.playing or self.brain.glance is not None:
            self.brain.cancel()
            self.brain.glance = None
        if moving or self.retreated:
            return None
        self.retreated = True
        if not self.direct_capture:
            self.lens_sure, self.lens_at = False, now - LENS   # maybe the zoom is not what we think
        self.brain.avoid.append(float(self.room.pose[0]))
        self.brain.note(now, "lost its bearings, going home")
        return np.array(self.room.places["home"], float)

    def moved_base(self, now, moving):
        """Plenty of texture, nothing familiar: somebody moved us. Learn the new view."""
        if self.zoomed(now) or self.brain.asleep or self.brain.frozen:
            return
        if self.room.tracked or moving or self.room.points < 80:
            self.lost_since = None if self.room.tracked else self.lost_since
            return
        self.lost_since = self.lost_since or now
        if self.people.visible(now):    # they are in front of the room, it did not go away
            if now - self.lost_since > 1:
                self.lost_since = None
                self.room.adopt(self.frame, [p.box for p in self.people.visible(now)])
            return
        if now - self.lost_since > 6:
            self.lost_since = None
            self.prepare_map_view()
            self.brain.cancel()
            self.brain.note(now, "nothing looks familiar, starting a new map")
            self.room.reset()
            self.panorama.__init__()
            self.brain.avoid.clear()
            self.people.tracks.clear()
            if self.things:
                self.things.all = []
            self.home(now)          # without a map nobody knows where the middle is, and it would lean on its stops

    def load(self):
        if self.things:
            self.things.prepare()
        if self.eyes and self.eyes.prepare() and self.things:
            self.things.describe = self.eyes.ask
        if self.wake_word:
            self.wake_word.prepare()

    def run(self, seconds=None):
        end = time.monotonic() + seconds if seconds else None
        loading = threading.Thread(target=self.load, daemon=True)
        loading.start()
        if not self.direct_capture:
            zoom = self.s.call("get_camera_settings")["zoom_level"]
        try:
            scan_stopped = False
            try:
                while loading.is_alive():       # the buttons work meanwhile
                    self.heed()
                    loading.join(.1)
                self.wake()
            except ScanCancelled:
                if self.leaving:
                    raise
                scan_stopped = True
                self.homing_at = self.neck.order = None
                self.neck.early = False
                self.neck.busy_until = 0.
                self.neck.end = self.room.pose.copy()
                if self.brain is None:
                    self.brain = Brain(self.room, self.people, time.monotonic(), say=self.say, **self.options)
                    self.brain.things = self.things
                    self.brain.remark = self.remark
                self.ready = True
            if self.settings.get("mode", "spontaneous") != "spontaneous":
                self.change(self.settings["mode"], time.monotonic())
            for what in ("mic", "voice"):
                if self.settings.get(what) == "off":
                    self.toggle(what, "off", time.monotonic())
            self.cast(self.settings.get("character", "marin"), time.monotonic(), greet=False)
            for thread in (self.ears, self.mouth):
                if thread:
                    thread.start()
            if scan_stopped:
                self.brain.obey("stop", None, time.monotonic())
            elif not self.options["reel"]:
                self.brain.play("nod", time.monotonic())
                self.cued = "nod"
                if self.sounds and not self.held:
                    self.sounds.welcome()
            last = time.monotonic()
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
            if self.things:
                self.things.quit = True
            self.recorder.cancel()  # unsent means unwanted
            if self.leaving and self.ready and self.gate is None:
                self.tuck_in()
            elif self.ready and self.brain.asleep and self.gate is None:
                self.s.call("move_gimbal", direction="up", angle=round(float(np.clip(self.neck.end[1] * GAIN, 1, 40)), 1),
                            type="relative", speed=30, timeout=4000)
                time.sleep(1.2)
            if not self.direct_capture and self.gate != "disconnected":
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
            return dict(mode="waiting for your call to end" if self.call or self.held else "waking up", boot=self.boot)
        return dict(
            manual_ready=self.ready and self.gate in (None, "taken over") and not (self.leaving or self.held or b.asleep),
            boot=self.boot, style={None: b.style, "meeting": "meeting"}.get(self.gate, ""), bounds=self.bounds().tolist(),
            mode=self.gate or ("learning the room" if not self.ready else "asleep" if b.asleep and not b.playing else "frozen" if b.frozen else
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
            wakes=bool(self.wake_word and self.wake_word.model and not self.mic_off), muted=bool(self.mouth and self.mouth.silent), mic_off=self.mic_off,
            character=self.sounds.character if self.sounds else None,
            speaking=bool(self.mouth and self.mouth.busy),
            log=[(round(t - now, 1), text) for t, text in list(b.log)[-12:]])


def main(args):
    if (args.voice or args.speak) and not config.current():
        raise SystemExit("It has no key to talk with. Start the app with python -m focus and add one in Settings, or export OPENAI_API_KEY.")
    stage = Stage()
    if args.off and not args.no_panel:
        stage.on.clear()
    signal.signal(signal.SIGTERM, stage.leave)
    signal.signal(signal.SIGINT, stage.leave)
    if not args.no_panel:
        from .panel import only
        stage.url = only(stage, args.port)
        if not stage.url:
            return
        print("Panel ·", stage.url, flush=True)
    run_stage(args, stage)


def warm():
    """Load the models before anybody presses Turn on."""
    Things().prepare(start=False)
    Eyes().prepare()
    Wake().prepare()


def run_stage(args, stage):
    if not args.no_panel and not args.reel:
        threading.Thread(target=warm, daemon=True).start()
    while not stage.quit.is_set():
        if not stage.on.wait(.3):
            continue
        stage.reason = ""
        try:
            with Studio() as studio:
                stage.ready(studio, opening_stream=not args.no_panel)
                if not stage.quit.is_set():
                    if args.no_panel:
                        perform(args, studio, stage)
                    else:
                        with studio.panel_stream():
                            perform(args, studio, stage)
        except ScanCancelled:
            pass                    # Turn off, during the start
        except Exception as error:
            if args.no_panel:
                raise
            traceback.print_exc()
            stage.reason = str(error)[:200]
            stage.on.clear()
        finally:
            stage.app = None
        if args.no_panel or args.seconds:
            break
        print(f"Off · {stage.reason or 'camera and microphone released'}", flush=True)


class Stage:
    """Outlives the performance, so the page can switch it off and on again."""

    def __init__(self):
        self.app, self.reason = None, ""
        self.known = None               # the last performance, for its map
        self.on, self.quit = threading.Event(), threading.Event()
        self.on.set()
        self.settings = {}
        self.boot = f"{time.time():.0f}"
        self.url = None

    def show(self):
        """Somebody started Focus a second time."""
        if self.url:
            webbrowser.open(self.url)

    def leave(self, *_):
        self.quit.set()
        if self.app:
            self.app.stopping.set()

    def state(self):
        app = self.app
        if app:
            on = self.on.is_set()
            return app.snapshot_state() | (dict(boot=self.boot, power="on") if on and not app.leaving else
                                           dict(boot=self.boot, power="starting", mode="waking up") if on else
                                           dict(boot=self.boot, power="stopping", mode="turning off"))
        on = self.on.is_set()
        return dict(boot=self.boot, power="starting" if on else "off", mode="waking up" if on else "off", reason=self.reason)

    def ready(self, studio, *, opening_stream=False):
        for left in range(20, -1, -1):          # Studio's status flickers after a reconnect
            try:
                return check(studio.call("get_device_status"), direct=studio.direct_capture or opening_stream)
            except RuntimeError as error:
                if not left:
                    raise
                print(f"Waiting · {error}", flush=True)
                if self.quit.wait(1):
                    return


def perform(args, studio, stage):
    with studio.take():
        talks = bool(config.current())
        app = Alive(studio, ears=talks if args.voice is None else args.voice, speak=talks if args.speak is None else args.speak, mischief=args.mischief, reel=args.reel,
                    reach=args.reach, things=not args.reel, brain=talks)
        app.quick = not args.reel
        app.known, stage.known = stage.known, None
        if app.known:
            app.neck.end = app.known.neck.end.copy()
        stage.app = app
        if stage.quit.is_set() or not stage.on.is_set():
            stage.known = app.known
            return
        app.settings = stage.settings
        try:
            app.run(args.seconds)
        finally:
            if app.leaving and app.ready and app.gate is None:
                stage.known = app
            elif app.leaving and app.known:     # off again before it lifted its head
                stage.known = app.known
            if app.leaving and app.gate is None:
                studio.tracking = False     # Studio's own tracking would lift the head again
