"""Timestamp motor reports and mirrored motion. No face, mic or recording needed."""
import argparse
from dataclasses import dataclass
import time

import cv2
import numpy as np

from .studio import Studio
from .vision import background, registration


@dataclass
class Sample:
    motor_at: float
    running: bool
    preview_at: float
    frame: np.ndarray


def trace(studio, axis, degrees, speed):
    start = time.monotonic()
    studio.move(axis, degrees, speed)
    ack = time.monotonic() - start
    samples = []
    # Defer registration to avoid blocking capture. Bound both duration and RAM.
    while time.monotonic() - start < 2.0 and len(samples) < 48:
        running = studio.call("get_gimbal_status")["running"]
        motor_at = time.monotonic() - start
        image = studio.frame()
        samples.append(Sample(motor_at, running, time.monotonic() - start,
                              cv2.resize(image, (640, 360), interpolation=cv2.INTER_AREA)))
    if not samples or samples[-1].running:
        raise RuntimeError("Motor still active at deadline. Ending test without reversing.")
    return ack, samples


def static_room(image, head):
    if head is None:
        return background(image)
    x, y, width, height = head
    points, descriptors = background(image)
    if descriptors is None:
        return points, None
    keep = [i for i, p in enumerate(points)
            if not (x-8 <= p.pt[0] < x+width+8 and y-8 <= p.pt[1] < y+height+8)]
    return [points[i] for i in keep], descriptors[keep]


def reflected_offset(home, frame, matrix, head):
    """Track the lens patch after compensating for the fixed scene's motion."""
    x, y, w, h = head
    aligned = cv2.warpPerspective(frame, matrix, (640, 360),
                                  flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    crop = aligned[y:y+h, x:x+w]
    # Track central texture with space around it for a small head rotation.
    dx, dy = w//4, h//4
    template = home[y+dy:y+h-dy, x+dx:x+w-dx]
    if template.std() < 5:
        return None
    scores = cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (u, v) = cv2.minMaxLoc(scores)
    if score < .72 or u in (0, scores.shape[1]-1) or v in (0, scores.shape[0]-1):
        return None
    return (u-dx, v-dy)


def measure(home, samples, head):
    anchor = static_room(home, head)
    for sample in samples:
        match = registration(anchor, background(sample.frame))
        room = lens = None
        if match is not None:
            matrix, room = match
            if head is not None:
                lens = reflected_offset(home, sample.frame, matrix, head)
        yield sample, room, lens


def run(studio, axis, angle, speeds, head=None):
    tools = studio.rpc("tools/list", {})["tools"]
    if not any(t["name"] == "get_gimbal_status" for t in tools):
        raise RuntimeError("This Studio build lacks get_gimbal_status")
    with studio.take():
        time.sleep(.5)
        if studio.call("get_gimbal_status")["running"]:
            raise RuntimeError("Wait for the motor to stop")
        home = cv2.resize(studio.frame(), (640, 360), interpolation=cv2.INTER_AREA)
        trials = []
        for degrees, speed in zip((angle, -angle), speeds):
            ack, samples = trace(studio, axis, degrees, speed)
            trials.append((degrees, speed, ack, samples))
    for degrees, speed, ack, samples in trials:
        print(f"{degrees:+}° speed={speed} ack={ack:.3f}s")
        print("motor_s running frame_s room_xy_px lens_xy_px")
        for s, room, lens in measure(home, samples, head):
            xy = "-" if room is None else tuple(map(round, room))
            print(f"{s.motor_at:.3f} {int(s.running)} {s.preview_at:.3f} {xy} {lens or '-'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tilt", action="store_true")
    parser.add_argument("--angle", type=int, default=8)
    parser.add_argument("--speeds", type=int, nargs=2, default=[48, 18])
    parser.add_argument("--head", type=int, nargs=4, metavar=("X","Y","W","H"),
                        help="Box around the reflected lens in a 640x360 image")
    args = parser.parse_args()
    if not 1 <= abs(args.angle) <= 12 or any(not 1 <= v <= 50 for v in args.speeds):
        parser.error("Use 1–12 degrees either way and speeds 1–50")
    if args.head:
        x,y,w,h = args.head
        if min(x,y)<0 or min(w,h)<24 or x+w>640 or y+h>360:
            parser.error("Choose a box at least 24x24 inside 640x360")
    with Studio() as studio:
        run(studio, int(args.tilt), args.angle, args.speeds, args.head)


if __name__ == "__main__":
    main()
