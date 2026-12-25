"""The timing of a take, independent of the motor transport."""
import random
import time

import numpy as np

from .vision import features, displacement


def routine(side=1, playful=False):
    # Signed degrees are deltas. Leave a beat for the person to turn.
    angle = side * (random.choice([6, 8, 9]) if playful else 8)
    yield "innocent", 0, 0, 1.5
    yield "follow", angle, 24, random.uniform(.55, 1.1) if playful else .8
    yield "caught", -angle, 48, 1.0
    yield "peek", angle, 18, 1.35
    yield "reset", -angle, 25, 0


class Rig:
    def __init__(self, studio):
        self.studio = studio
        self.home = features(studio.frame())
        if self.home[1] is None or len(self.home[0]) < 60:
            raise RuntimeError("Add texture or light before scanning")
        self.position = np.zeros(2)
        self.map = {}

    def move(self, angle, speed):
        start = time.monotonic()
        self.studio.pan(angle, speed)
        previous = None
        stable = 0
        while time.monotonic() - start < 3:
            frame = features(self.studio.frame())
            delta = displacement(self.home, frame)
            if delta is None or abs(delta[0] - self.position[0]) < 10:
                stable, previous = 0, None
                continue
            if previous is not None and np.linalg.norm(delta - previous) < 3:
                stable += 1
            else:
                stable = 0
            previous = delta
            if stable >= 2:
                self.position = delta
                print(f"  image shift {delta[0]:+.0f}, {delta[1]:+.0f} px after {time.monotonic()-start:.2f}s")
                return frame
        raise RuntimeError("Could not confirm motion and a stable view. Check framing in Studio.")

    def scan(self):
        for side in (1, -1):
            self.map[side] = self.move(side * 5, 20)
            self.move(-side * 5, 20)
            self.check_home()
        print("Ready · left, home, right registered")

    def check_home(self):
        if np.linalg.norm(self.position) > 24:
            raise RuntimeError("Return drift exceeded 24 px. Reframe in Studio.")


def perform(rig=None, side=1, playful=False):
    for beat, angle, speed, hold in routine(side, playful):
        print(f"{beat:10} {angle:+}°  speed {speed:2}  hold {hold:.2f}s", flush=True)
        if rig:
            if angle:
                rig.move(angle, speed)
            if beat in {"caught", "reset"}:
                rig.check_home()
            time.sleep(hold)
