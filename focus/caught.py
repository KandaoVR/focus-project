"""One take triggered by a change in head orientation, with no eye-gaze model."""
import time
from dataclasses import dataclass

import numpy as np

from .act import Rig
from .actions import DEFAULT, sequence
from .live import Follow, correction


def turn_score(face):
    """Nose offset along the eye line, in eye spacings. Reject tiny faces."""
    first, second, nose = face[4:10].reshape(3, 2)
    line = second - first
    length2 = float(line @ line)
    if length2 < 16**2:
        return None
    return abs(float((nose - (first + second) / 2) @ line) / length2)


@dataclass
class TurnCue:
    away: int = 0
    front: int = 0
    armed: bool = False
    last_seen: float | None = None
    armed_at: float | None = None

    def update(self, score, now):
        if ((self.last_seen is not None and now - self.last_seen > 1.5)
                or (self.armed_at is not None and now - self.armed_at > 6)):
            self.away = self.front = 0
            self.armed = False
            self.armed_at = None
        if score is None:
            self.front = self.away = 0
            return False
        self.last_seen = now
        self.away = self.away + 1 if score >= .23 else 0
        if self.away >= 2:
            self.armed = True
            self.armed_at = now
        self.front = self.front + 1 if self.armed and score <= .13 else 0
        return self.front >= 2


class Caught(Follow):
    trigger_face = None

    def await_turn(self, side, owner=None, timeout=18):
        cue = TurnCue()
        end = time.monotonic() + timeout
        total = 0
        print("Look to one side, then turn toward the lens.", flush=True)
        while time.monotonic() < end:
            face = self.detect()
            score = turn_score(face) if face is not None else None
            armed = cue.armed
            if cue.update(score, time.monotonic()):
                self.trigger_face = face
                return side
            if not armed and cue.armed:
                print("Watching · turn back now", flush=True)
            if cue.armed and cue.away >= 2 and total < 12:
                x = face[0] + face[2] / 2 - 320
                if abs(x) < 38:
                    continue
                _, angle = correction((x, 0))
                angle = int(np.clip(angle, total - 12, 12 - total))
                if abs(angle) >= 2:
                    if owner is not None and owner.owner_side(self.s) is None:
                        raise RuntimeError("Owner match lost before following.")
                    print("Following", angle, flush=True)
                    self.s.pan(angle, 26)
                    total += abs(angle)
                    side = 1 if angle > 0 else -1
                    self.watch(.52)
        raise RuntimeError("No clear turn toward the lens within the cue window.")

    def hold(self, seconds):
        # Measure pauses from the stable view and require a fresh subject.
        start = time.monotonic()
        recent = []
        while time.monotonic() - start < seconds or len(recent) < 2:
            face = self.detect()
            recent.append(face is not None and turn_score(face) is not None)
        if not all(recent[-2:]):
            raise RuntimeError("Face lost while hiding. Skipping peek.")
        print(f"  held {time.monotonic() - start:.2f}s", flush=True)

    def rehearse(self, side=1, owner=None, action=DEFAULT, *, immediate=False):
        if immediate:
            self.trigger_face = self.detect()
            if self.trigger_face is None or turn_score(self.trigger_face) is None:
                raise RuntimeError("Come into view before starting a trick.")
        else:
            side = self.await_turn(side, owner)
        beats = sequence(action, side)
        if owner is not None and owner.owner_side(self.s) is None:
            raise RuntimeError("Owner match lost before reaction.")
        rig = Rig(self.s, face=self.trigger_face)
        print(f"Playing {action}", flush=True)
        for step in beats:
            print(f"  {step.name}", flush=True)
            if step.tilt:
                rig.move(step.degrees, step.speed, tilt=True)
            else:
                rig.move(step.degrees, step.speed)
            if step.hold:
                self.hold(step.hold)
                if owner is not None and owner.owner_side(self.s) is None:
                    raise RuntimeError("Owner match lost. Ending take.")
        rig.check_home()
        self.center(limit=2)
        print(f"Done · {self.count} face-analysis frames")
