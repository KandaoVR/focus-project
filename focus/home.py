"""Four-leg physical homing. Run independently with python -m focus.home."""
import argparse
import os
import time

from .studio import Studio


LEGS = (("left", 270), ("right", 140), ("up", 180), ("down", 90))


class Homing:
    def __init__(self, studio, speed=None):
        self.studio = studio
        self.speed = int(os.environ.get("FOCUS_HOME_SPEED", "81")) if speed is None else speed
        if not 1 <= self.speed <= 100:
            raise ValueError("Homing speed must be between 1 and 100")
        self.legs = iter(LEGS)
        self.started = None
        self.running_seen = False

    def advance(self, now):
        """Start the next leg only after the previous motor movement has finished."""
        if self.started is not None:
            elapsed = now - self.started
            running = self.studio.motor_running()
            self.running_seen |= running is True
            if running is True:
                if elapsed > self.wait + 8:
                    raise TimeoutError("Gimbal did not stop during homing")
                return False
            # Some Studio builds do not expose motor status. An idle sample
            # before motion begins (or already at the stop) is also ambiguous.
            if not self.running_seen and elapsed < self.wait:
                return False
        leg = next(self.legs, None)
        if leg is None:
            return True
        direction, angle = leg
        self.wait = 1.0 + angle / (min(40, self.speed) * .75)
        self.studio.command("move_gimbal", direction=direction, angle=angle,
                            type="relative", speed=self.speed, timeout=4000)
        self.started = now
        self.running_seen = False
        return False


def main():
    parser = argparse.ArgumentParser(description="Run the four homing legs once on the connected Focus.")
    parser.add_argument("--speed", type=int, help="1–100 (default: FOCUS_HOME_SPEED or 81)")
    args = parser.parse_args()
    with Studio() as studio:
        sequence = Homing(studio, args.speed)
        with studio.take(motor_only=True):
            print(f"Homing at speed {sequence.speed}: left limit, right 140°, up limit, down 90°", flush=True)
            try:
                while not sequence.advance(time.monotonic()):
                    studio.guard(motor_only=True)
                    time.sleep(.1)
            finally:
                studio.call("stop_move_gimbal")
            print("Homing sequence finished.")


if __name__ == "__main__":
    main()
