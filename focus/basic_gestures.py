"""Standalone Focus hardware test for simple nod and shake gestures."""
import argparse

from .brain import MOVES
from .neck import GAIN, travel_time


PANEL_ACTIONS = {"nod", "shake", "turn_left", "turn_right", "stand", "small_circle", "peekaboo"}
CIRCLE_RADIUS = 30


def commands(name, *, bpm=72, amplitude=1.0, start=0.0, tilt=0.0, radius=CIRCLE_RADIUS):
    """Yield timed relative motor orders; tilt is the starting angle, positive down."""
    if name == "peekaboo":
        from .secret import commands as peekaboo_commands
        for when, direction, angle in peekaboo_commands():
            yield start + when, direction, angle * amplitude
        return
    beat = 60 / bpm
    if name in {"turn_left", "turn_right"}:
        direction = "left" if name == "turn_left" else "right"
        yield start, direction, round(90 * GAIN * amplitude, 1)
        return
    if name == "stand":
        change = -10 - tilt
        if abs(change) > .5:
            yield start, "down" if change > 0 else "up", round(abs(change) * GAIN * amplitude, 1)
        return
    if name == "small_circle":
        # An eight-point orbit, split into single-axis commands so the motor never
        # has two relative orders competing at the same instant.
        from math import cos, pi, sin
        previous = (0.0, 0.0)
        when = start
        for index in range(1, 3 * 8 + 1):
            angle = 2 * pi * index / 8
            point = (radius * (cos(angle) - 1), radius * sin(angle))
            for change, positive, negative in (
                    (point[0] - previous[0], "right", "left"),
                    (point[1] - previous[1], "down", "up")):
                if abs(change) > .01:
                    yield when, positive if change > 0 else negative, round(abs(change) * GAIN * amplitude, 1)
                    when += max(beat / 2, travel_time(change, axis=int(positive == "down")))
            previous = point
        return
    previous_pan = previous_tilt = 0
    for index, pose in enumerate(MOVES[name], 1):
        pan, tilt = pose[:2]
        when = start + (index - 1) * beat
        for change, positive, negative in (
                (pan - previous_pan, "right", "left"),
                (tilt - previous_tilt, "down", "up")):
            if change:
                yield (when, positive if change > 0 else negative,
                       round(abs(change) * GAIN * amplitude, 1))
        previous_pan, previous_tilt = pan, tilt


def main():
    from .playback import play
    from .studio import Studio
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gesture", choices=("nod", "shake", "both"))
    parser.add_argument("--bpm", type=float, default=255,
                        help="one pose per beat (default: %(default)s)")
    parser.add_argument("--amplitude", type=float, default=1.0)
    parser.add_argument("--live", action="store_true",
                        help="send moves to the connected Focus camera")
    args = parser.parse_args()
    if args.bpm <= 0 or args.amplitude <= 0:
        parser.error("--bpm and --amplitude must be positive")
    names = ("nod", "shake") if args.gesture == "both" else (args.gesture,)
    moves = []
    start = 0.0
    for name in names:
        part = list(commands(name, bpm=args.bpm, amplitude=args.amplitude, start=start))
        moves.extend(part)
        start += len(MOVES[name]) * 60 / args.bpm + 60 / args.bpm
    if not args.live:
        for when, direction, angle in moves:
            print(f"{when:6.3f}s  {direction:5} {angle:.1f} deg")
        return
    with Studio() as studio, studio.take(motor_only=True):
        play(studio, moves)


if __name__ == "__main__":
    main()
