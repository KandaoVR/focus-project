"""The timing of a take, independent of the motor transport."""
import random
import time

import numpy as np

from .vision import background, features, displacement


def routine(side=1, playful=False):
    # Signed degrees are deltas. Leave a beat for the person to turn.
    angle = side * (random.choice([6, 8, 9]) if playful else 8)
    yield "innocent", 0, 0, 1.5
    yield "follow", angle, 24, random.uniform(.55, 1.1) if playful else .8
    yield "caught", -angle, 48, 1.0
    yield "peek", angle, 18, 1.35
    yield "reset", -angle, 25, 0


class Rig:
    def __init__(self, studio, face=None):
        self.studio = studio
        image = studio.frame()
        self.extract = background if face is not None else features
        self.scale = np.array(image.shape[1::-1]) / [640, 360] if face is not None else 1
        self.home = features(image) if face is None else background(image, face)
        if self.home[1] is None or len(self.home[0]) < 60:
            raise RuntimeError("Add texture or light before scanning")
        self.position = np.zeros(2)
        self.map = {}

    def move(self, angle, speed, *, tilt=False):
        if self.studio.motor_running() is True:
            raise RuntimeError("Gimbal still moving. No new move issued.")
        start = time.monotonic()
        if tilt:
            self.studio.move(1, angle, speed)
        else:
            self.studio.pan(angle, speed)
        previous = None
        stable = 0
        saw_running = False
        while time.monotonic() - start < 3:
            running = self.studio.motor_running()
            saw_running |= running is True
            frame = self.extract(self.studio.frame())
            delta = displacement(self.home, frame)
            if delta is not None:
                delta = delta * self.scale
            if running is True or delta is None or abs((delta - self.position)[int(tilt)]) < 10:
                stable, previous = 0, None
                continue
            if previous is not None and np.linalg.norm(delta - previous) < 3:
                stable += 1
            else:
                stable = 0
            previous = delta
            # A false status before the motor starts is not an end signal.
            # Require two visually stable frames after a confirmed stop, three otherwise.
            confirmed_stop = saw_running and running is False
            if stable >= (1 if confirmed_stop else 2):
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
