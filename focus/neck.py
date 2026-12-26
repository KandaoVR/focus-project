"""Pointing the head. Closed loop: the map says where we are, the motor only takes orders."""
import numpy as np

GAIN = .88     # ask for this much of a turn. The motor goes about 13% too far, measured against the room
LATENCY = .33  # command to visible motion, measured. Holds are what a viewer sees.


def travel_time(degrees):
    """Seconds of visible motion after the latency, fitted to 10, 24 and 42 degree moves."""
    return .68 + .0135 * abs(degrees)


class Neck:
    """Closed-loop pointing. The map says where we are, the motor only takes orders."""

    def __init__(self, studio, room, reach=(60, 22)):
        self.studio, self.room, self.reach = studio, room, np.array(reach, float)
        self.busy_until = self.began = 0.
        self.start = self.end = np.zeros(2)
        self.confirmed = 0
        self.goal = None
        self.quick = False             # beats overlap instead of settling
        self.on_move = lambda degrees, seconds: None    # for the sound of it
        self.early = False             # handed over while still coasting to self.end

    def moving(self, now):
        return now < self.busy_until

    def arrived(self, now):
        """End the wait early once the room confirms the pose twice."""
        # A quick beat hands over early. The next command needs .33 s to bite anyway.
        close = (self.room.tracked and now - self.began > .4
                 and np.linalg.norm(self.room.pose - self.end) < (3 if self.quick else 1.5))
        self.confirmed = self.confirmed + 1 if close else 0
        if self.confirmed >= (1 if self.quick else 2):
            self.busy_until = min(self.busy_until, now)
            self.early = self.quick

    def reads_as(self, target, now):
        """The main move toward this target is over, only a trim is left."""
        return bool(self.goal is not None and not self.moving(now) and np.array_equal(self.goal, target)
                    and np.linalg.norm(np.clip(target, -self.reach, self.reach) - self.room.pose) < 7)

    def expected(self, now):
        """Dead reckoning for frames where the room is unrecognisable."""
        if now >= self.busy_until:
            return self.end.copy()
        way = self.end - self.start
        done = np.clip((now - self.began - LATENCY - .08) / travel_time(np.abs(way).max()), 0, 1)
        return self.start + way * done ** 1.6   # it eases in and stops hard

    def aim(self, target, now, dead=2., speed=60):
        """One axis per command, larger error first. True once on target."""
        if self.moving(now):
            return False
        goal, target = target, np.clip(target, -self.reach, self.reach)
        # By the time the next command bites, a coasting head has reached its end.
        here = self.end if self.early else self.room.pose
        error = target - here
        axis = int(abs(error[1]) > abs(error[0]))
        if abs(error[axis]) <= dead:
            return True
        # ponytail: cap one step at 45 degrees so vision checks long trips on the way
        degrees = float(np.clip(error[axis], -45, 45))
        way = (("left", "right"), ("up", "down"))[axis][degrees > 0]
        self.studio.call("move_gimbal", direction=way, angle=round(abs(degrees) * GAIN, 1),
                         type="relative", speed=speed, timeout=4000)
        self.start, self.early = here.copy(), False
        self.end = self.start.copy()
        self.end[axis] += degrees
        self.goal = np.array(goal, float)
        self.on_move(degrees, travel_time(degrees))
        self.began, self.busy_until = now, now + LATENCY + travel_time(degrees) + .1
        return False
