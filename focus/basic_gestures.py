"""Standalone Focus hardware test for simple nod and shake gestures."""
import argparse

from .brain import MOVES
from .gokuraku_full import play
from .neck import GAIN
from .studio import Studio


def commands(name, *, bpm=72, amplitude=1.0, start=0.0):
    """Yield timed relative moves for one gesture, always ending at neutral."""
    beat = 60 / bpm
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
