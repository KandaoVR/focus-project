"""Pointing the head. Closed loop: the map says where we are, the motor only takes orders."""
import numpy as np

GAIN = .88     # ask for this much of a turn. The motor goes about 13% too far, measured against the room
DANCE_INTERVAL_SCALE = .1
LATENCY = .33  # command to visible motion, measured. Holds are what a viewer sees.


TOP = 45.      # how far up it may look. Its own stop may come first
SCAN_DOWN = 30
CREEP = 10.    # degrees a second when it sneaks
STEP = .16     # seconds between the small steps of a creep, short enough to blend


def travel_time(degrees, axis=0, slow=False):
    """Seconds of visible motion after the latency, measured in front of a mirror.
    Sideways it is off at once. Up and down it gathers speed first, and only there the speed setting counts."""
    if axis == 0:
        return .16 + .016 * abs(degrees)
    return (.40 + .024 * abs(degrees)) * (1.5 if slow else 1)


class Neck:
    """Closed-loop pointing. The map says where we are, the motor only takes orders."""

    def __init__(self, studio, room, reach=(75, 22)):
        self.studio, self.room, self.reach = studio, room, np.array(reach, float)
        self.busy_until = self.began = 0.
        self.start = self.end = np.zeros(2)
        self.confirmed, self.last = 0, None
        self.order = None              # axis, where it was, degrees
        self.goal = None
        self.quick = False             # beats run into each other instead of settling
        self.slow = False              # sneak instead of turn
        self.on_move = lambda degrees, seconds: None    # for the sound of it
        self.misses = [0, 0]           # orders in a row that this axis ignored, as the room saw it
        self.on_stuck = lambda axis: None
        self.retry_at = 0.
        self.refused = 0
        self.early = False             # handed over while still coasting to self.end

    def within(self, target):
        """The nearest pose it may take."""
        return np.clip(target, [-self.reach[0], -TOP], self.reach)

    def moving(self, now):
        return now < self.busy_until

    def arrived(self, now):
        """Believe the room, not the clock. Over early once the pose agrees, longer while the head still coasts."""
        if self.early or not self.room.tracked:
            return
        pose, last = self.room.pose.copy(), self.last
        self.last = pose
        close = now - self.began > .4 and np.linalg.norm(pose - self.end) < (3 if self.quick else 1.5)
        self.confirmed = self.confirmed + 1 if close else 0
        if self.confirmed >= (1 if self.quick else 2):
            self.busy_until = min(self.busy_until, now)
        elif (self.busy_until - .12 < now < self.began + 2.5 and self.moving(now)
              and last is not None and np.linalg.norm(pose - last) > .4):
            self.busy_until = now + .15     # tilting takes as long as it takes. A second order now would add up

    def judge(self, now):
        """Compare the last order with what the room says happened. A motor that ignores two in a row gets no more."""
        if self.order is None:
            return
        axis, was, degrees = self.order
        self.order = None
        if self.early or was is None or not self.room.tracked or abs(degrees) < 4:
            return
        if abs(self.room.pose[axis] - was) > .25 * abs(degrees):
            self.misses[axis] = 0
        else:
            self.misses[axis] += 1
            if self.misses[axis] == 2:
                self.retry_at = now + 30        # maybe it was only at its stop
                self.on_stuck(axis)

    def lost_order(self, now):
        """Studio drops a command now and then. In a chain nobody would notice, and every later pose would be off."""
        return bool(self.room.tracked and np.linalg.norm(self.reckon(now) - self.start) > 5
                    and np.linalg.norm(self.room.pose - self.start) < 1.5)

    def can_handoff(self, target, now):
        """The pending move covers this waypoint and its replacement can be sent now."""
        return (self.early and not self.moving(now) and np.array_equal(self.goal, target)
                and np.max(np.abs(self.within(target) - self.end)) <= 2 and not self.lost_order(now))

    def reads_as(self, target, now):
        """The main move toward this target is over, only a trim is left."""
        return bool(self.goal is not None and not self.moving(now) and np.array_equal(self.goal, target)
                    and np.linalg.norm(self.within(target) - self.room.pose) < 7)

    def expected(self, now):
        """Dead reckoning for frames where the room is unrecognisable."""
        return self.end.copy() if now >= self.busy_until and not self.early else self.reckon(now)

    def reckon(self, now):
        way = self.end - self.start
        axis = int(abs(way[1]) > abs(way[0]))
        done = np.clip((now - self.began - LATENCY - .08) / travel_time(way[axis], axis, self.slow), 0, 1)
        return self.start + way * done ** (2.2 if axis else 1.4)   # it eases in and stops hard

    def aim(self, target, now, dead=2., *, scanning=False, speed=None, dance=False):
        """One axis per command, larger error first. True once on target."""
        if self.moving(now):
            return False
        goal = target
        target = np.clip(target, (-120, -60), (120, SCAN_DOWN)) if scanning else self.within(target)
        self.judge(now)
        if max(self.misses) >= 2 and now > self.retry_at:
            self.misses = [min(m, 1) for m in self.misses]
        # By the time the next command bites, a coasting head has reached its end.
        here = self.end if self.early and not self.lost_order(now) else self.room.pose
        error = (target - here) * [m < 2 for m in self.misses]
        axis = int(abs(error[1]) > abs(error[0]))
        if abs(error[axis]) <= dead:
            return True
        # A dance sweep crosses up to 56 degrees in one beat.
        sneak = self.slow and axis == 0     # the pan motor knows one speed, so a creep is many small steps
        most = 60 if dance and axis == 0 else 45
        if sneak:
            most = CREEP * STEP
        degrees = float(np.clip(error[axis], -most, most))
        way = (("left", "right"), ("up", "down"))[axis][degrees > 0]
        try:
            if speed is None:
                speed = 30 if self.slow else 100 if self.quick else 50
            self.studio.call("move_gimbal", direction=way, angle=round(abs(degrees) * GAIN, 1),
                             type="relative", speed=speed, timeout=4000)
            self.refused = 0
        except RuntimeError:            # Studio says no now and then. One no must not end the show
            self.refused += 1
            if self.refused > 10:
                raise
            self.start = self.end = here.copy()
            self.began, self.busy_until, self.early = now, now + .5, False
            return False
        self.order = axis, self.room.pose[axis] if self.room.tracked else None, degrees
        # Studio moves one axis at a time and a new order replaces the last, measured six ways. So a diagonal is
        # two moves, and the second is sent early enough to bite just as the first one ends.
        diagonal = abs(error[1-axis]) > max(dead, 4) and abs(error[axis]) <= most and not self.slow
        self.start = here.copy()
        self.early = diagonal or (self.quick and (axis == 0 or dance)) or (axis == 0 and sneak)
        self.last = None
        self.end = self.start.copy()
        self.end[axis] += degrees
        self.goal = np.array(goal, float)
        seconds = travel_time(degrees, axis, self.slow)
        self.on_move(degrees, seconds)
        # The next command also needs LATENCY to bite. Sent now, it takes over just as this one ends.
        # A tilt cuts a turn off sooner than another turn does: 18 degrees needed .7 s to be complete.
        wait = STEP if sneak else seconds + .28 if diagonal and axis == 0 else seconds if self.early else LATENCY + seconds + .1
        self.began, self.busy_until = now, now + wait - (.06 if self.early else 0)     # .06, the loop needs a turn to notice
        return False
