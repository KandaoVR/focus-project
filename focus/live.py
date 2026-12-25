"""Short, interruptible face-follow rehearsal. No enrollment or file capture."""
import time

import cv2
import numpy as np

from .faces import LOCAL

# Choreography uses signed deltas. Wind up, two fast reversals, smaller rebound, rest.
SHAKE = ((-4, 28, .49), (9, 49, .53), (-9, 50, .52), (7, 47, .48), (-3, 30, .57))


def correction(offset):
    # Work in a normalized 640x360 image. Pan+ means right, tilt+ means down.
    axis = int(abs(offset[1]) > abs(offset[0]))
    error = offset[axis]
    if abs(error) <= 20:
        return None
    return axis, int(np.clip(round(error / 9), -7, 7))


class Follow:
    def __init__(self, studio):
        self.s = studio
        self.detector = cv2.FaceDetectorYN.create(str(LOCAL / "face_detection_yunet_2023mar.onnx"),
                                                  "", (640,360), .78)
        self.count = 0
        self.started = time.monotonic()

    def detect(self):
        frame = cv2.resize(self.s.frame(), (640,360), interpolation=cv2.INTER_AREA)
        self.count += 1
        _, faces = self.detector.detect(frame)
        if faces is None or not len(faces):
            return None
        if len(faces) > 1:
            raise RuntimeError("Multiple faces. Ending take.")
        return faces[0]

    def observe(self):
        face = self.detect()
        if face is None:
            return None
        x,y,w,h = face[:4]
        return np.array([x+w/2-320, y+h/2-180])

    def watch(self, duration):
        until = time.monotonic()+duration
        point = self.observe()
        while time.monotonic() < until:
            point = self.observe()
        return point

    def locate(self):
        samples = []
        for _ in range(7):
            p = self.observe()
            if p is None:
                samples.clear()
            else:
                samples.append(p)
            if len(samples) == 2:
                result = np.mean(samples, axis=0)
                print("Face offset (px)", result.round(1), flush=True)
                return result
        raise RuntimeError("Lost the single face. Ending take.")

    def center(self, limit=4):
        for _ in range(limit):
            move = correction(self.locate())
            if move is None:
                return
            axis, degrees = move
            print("Tilt" if axis else "Pan", degrees, flush=True)
            self.s.move(axis, degrees, 32)
            self.watch(.57)
        if correction(self.locate()):
            raise RuntimeError("Could not center within the movement budget")

    def reversal(self, previous, degrees, dwell):
        # Allow preview latency. Observe the reversal before sending another command.
        start = time.monotonic()
        p = None
        while time.monotonic()-start < dwell+.43:
            p = self.observe()
            if p is not None and time.monotonic()-start >= dwell:
                if (previous[0]-p[0])*np.sign(degrees) >= 4*abs(degrees):
                    return p
        return p

    def rehearse(self):
        self.center()
        print("Distracted · glance away", flush=True)
        self.s.pan(8, 28)
        self.watch(.85)
        print("Caught · find face again", flush=True)
        self.center()
        self.watch(.45)
        previous = self.locate()
        print("Who, me?", flush=True)
        misses = 0
        for degrees, speed, dwell in SHAKE:
            self.s.pan(degrees, speed)
            p = self.reversal(previous, degrees, dwell)
            if p is not None:
                previous = p
            print("Shake", degrees, "offset", None if p is None else p.round(1), flush=True)
            misses = misses+1 if p is None else 0
            if misses >= 2:
                raise RuntimeError("Lost face during shake")
        self.center()
        print(f"{self.count} preview frames in {time.monotonic()-self.started:.1f}s")


if __name__ == "__main__":
    from .studio import Studio
    with Studio() as studio, studio.take():
        Follow(studio).rehearse()
