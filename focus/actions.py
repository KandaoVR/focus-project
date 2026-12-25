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


# Holds begin after visible motion. The motor imposes its own reversal delay.
HIDE = Beat("freeze facing away", -12, 50, 1.0)
PEEK = Beat("creep back", 12, 12)

ACTIONS = {
    "classic": (HIDE, PEEK),
    "double-take": (
        HIDE,
        Beat("almost back", 9, 25, .18),
        Beat("caught twice", -9, 50, .66),
        PEEK,
    ),
    "who-me": (
        Beat("avert eyes", -6, 50, 1.0),
        Beat("no", 12, 50, .10),
        Beat("absolutely not", -12, 50, .10),
        Beat("innocent", 6, 23),
    ),
    "busy": (
        Beat("study the desk", 9, 46, 1.0, tilt=True),
        Beat("inspect the corner", -10, 18, .54),
        Beat("caught working", -9, 48, .27, tilt=True),
        Beat("slide back", 10, 20),
    ),
    "dare": (
        Beat("look at the ceiling", -7, 38, 1.0, tilt=True),
        Beat("stare down", 12, 50, .78, tilt=True),
        Beat("raise chin", -5, 14, tilt=True),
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
        if abs(pan) > 12 or abs(tilt) > 9:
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
