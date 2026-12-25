"""One narrated pass through the gesture library."""
import subprocess
import time

from .actions import ACTIONS
from .caught import Caught


def showcase(studio, side=-1, names=None):
    actor = Caught(studio)
    for name in names or ACTIONS:
        studio.guard()
        print(f"Next · {name}", flush=True)
        with subprocess.Popen(["/usr/bin/say", "-v", "Samantha", name.replace("-", " ")]) as prompt:
            try:
                while prompt.poll() is None:
                    studio.guard()
                    time.sleep(.10)
            finally:
                if prompt.poll() is None:
                    prompt.terminate()
        actor.count = 0
        actor.rehearse(side=side, action=name, immediate=True)
        time.sleep(.6)


if __name__ == "__main__":
    from .studio import Studio
    with Studio() as studio, studio.take():
        showcase(studio)
