"""Replay the head movements in docs/images/secret.gif, starting from neutral."""
import argparse
import time

from reel.secretbeats import HEAD
from .playback import play
from .neck import GAIN
from .studio import Studio

FPS = 24  # Blender scene, not the GIF sample rate
GIF_SECONDS = 16.57
AMPLITUDE_SCALE = 1.5


def commands():
    # Establish the opening pose; the GIF ends during the hold after frame 394.
    poses = [(1, 0, 0), *[pose for pose in HEAD if (pose[0] - 1) / FPS < GIF_SECONDS]]
    for (frame, pan, tilt), (_, next_pan, next_tilt) in zip(poses, poses[1:]):
        for delta, positive, negative in ((next_pan - pan, "right", "left"),
                                          (next_tilt - tilt, "down", "up")):
            if delta:
                angle = round(abs(delta) * GAIN, 1) * AMPLITUDE_SCALE
                yield (frame - 1) / FPS, positive if delta > 0 else negative, angle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="move the gimbal (default: preview)")
    args = parser.parse_args()
    if not args.live:
        for when, direction, angle in commands():
            print(f"{when:6.3f}s  {direction:5}  {angle:.2f} deg")
        return
    with Studio() as studio, studio.take(motor_only=True):
        start = time.monotonic()
        play(studio, commands())
        time.sleep(max(0, start + GIF_SECONDS - time.monotonic()))


if __name__ == "__main__":
    main()
