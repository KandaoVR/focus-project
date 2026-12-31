"""Play timed relative gimbal moves."""
import time


def play(studio, moves):
    start = time.monotonic()
    for index, (when, direction, angle) in enumerate(moves, 1):
        time.sleep(max(0, start + when - time.monotonic()))
        # Confirm this ID while it is current, before submitting another relative move.
        try:
            studio.command("move_gimbal", direction=direction, angle=angle,
                           type="relative", speed=88, timeout=4000)
        except (RuntimeError, TimeoutError) as error:
            raise RuntimeError(f"Move #{index} at {when:.3f}s ({direction} {angle:g} deg): {error}") from error
