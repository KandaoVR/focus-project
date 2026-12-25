"""Short, editable camera performances. Angles are signed relative steps."""
import random
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Beat:
    name: str
    degrees: int
    speed: int
    hold: float = 0
    tilt: bool = False  # Positive tilts down. Only horizontal beats mirror.


HIDE = Beat("look away", -8, 48, 1.0)
PEEK = Beat("sneak back", 8, 18)

ACTIONS = {
    "classic": (HIDE, PEEK),
    "double-take": (
        HIDE,
        Beat("half peek", 5, 19, .24),
        Beat("oops", -5, 50, .44),
        Beat("can't resist", 8, 15),
    ),
    "who-me": (
        HIDE,
        Beat("stare", 8, 25, .48),
        Beat("deny", -4, 41, .12),
        Beat("deny again", 8, 50, .12),
        Beat("innocent", -4, 30),
    ),
    "busy": (
        HIDE,
        Beat("study the desk", 4, 23, .50, tilt=True),
        Beat("look up", -4, 39, .18, tilt=True),
        PEEK,
    ),
    "dare": (
        HIDE,
        Beat("overshoot", 12, 45, .55),
        Beat("lock eyes", -4, 15),
    ),
}
DEFAULT = "double-take"


def choose(name=None, playful=False):
    if playful:
        return random.choice([key for key in ACTIONS if key != "classic"])
    return name or DEFAULT


def sequence(name, side=1):
    """Validate the full take before the first move. Keep the head near home."""
    if side not in (-1, 1):
        raise ValueError("Expected a left or right side")
    result = []
    pan = tilt = 0
    for beat in ACTIONS[name]:
        step = beat if beat.tilt else replace(beat, degrees=beat.degrees * side)
        if not (0 < abs(step.degrees) <= 12 and 1 <= step.speed <= 50 and 0 <= step.hold <= 2):
            raise ValueError(f"Invalid beat: {step.name}")
        if step.tilt:
            tilt += step.degrees
        else:
            pan += step.degrees
        if abs(pan) > 8 or abs(tilt) > 5:
            raise ValueError(f"Too far from home: {step.name}")
        result.append(step)
    if pan or tilt or not result or len(result) > 6:
        raise ValueError("Expected a short sequence returning to home")
    return tuple(result)


def describe(name, side=1):
    print(name)
    for step in sequence(name, side):
        axis = "tilt" if step.tilt else "pan"
        print(f"  {step.name:16} {axis:4} {step.degrees:+3}°  speed {step.speed:2}  hold {step.hold:.2f}s")
