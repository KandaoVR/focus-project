import unittest

from focus.basic_gestures import commands
from focus.neck import GAIN


class BasicGestureRunnerTest(unittest.TestCase):
    def test_turns_remain_at_new_heading(self):
        for direction in ("left", "right"):
            self.assertEqual(list(commands("turn_" + direction)), [(0, direction, round(90 * GAIN, 1))])

    def test_stand_uses_current_tilt(self):
        self.assertEqual(list(commands("stand", tilt=-10)), [])
        for tilt, direction in ((-20, "down"), (0, "up")):
            self.assertEqual(list(commands("stand", tilt=tilt)), [(0, direction, round(10 * GAIN, 1))])

    def test_circle_is_small_and_closes(self):
        pan = tilt = 0
        previous = -1
        moves = list(commands("small_circle"))
        self.assertEqual(len(moves), 3 * 16)
        for step, (when, direction, angle) in enumerate(moves, 1):
            self.assertGreater(when, previous)
            previous = when
            pan += angle * (int(direction == "right") - int(direction == "left")) / GAIN
            tilt += angle * (int(direction == "down") - int(direction == "up")) / GAIN
            self.assertLessEqual(abs(pan), 60.2)
            self.assertLessEqual(abs(tilt), 30.2)
            if step % 16 == 4:
                self.assertAlmostEqual(tilt, 30, delta=.2)
            if step % 16 == 0:
                self.assertAlmostEqual(pan, 0)
                self.assertAlmostEqual(tilt, 0)
        self.assertAlmostEqual(pan, 0)
        self.assertAlmostEqual(tilt, 0)

    def test_nod_returns_to_neutral(self):
        moves = list(commands("nod"))
        self.assertEqual([move[1] for move in moves], ["down", "up", "down"])
        self.assertAlmostEqual(sum(move[2] if move[1] == "down" else -move[2]
                                   for move in moves), 0, delta=.2)

    def test_shake_returns_to_neutral(self):
        moves = list(commands("shake"))
        self.assertEqual([move[1] for move in moves],
                         ["left", "right", "left", "right", "left"])
        self.assertAlmostEqual(sum(move[2] if move[1] == "right" else -move[2]
                                   for move in moves), 0, delta=.2)

    def test_amplitude_scales_angles_not_timing(self):
        normal = list(commands("nod", amplitude=1))
        large = list(commands("nod", amplitude=1.5))
        self.assertEqual([row[0:2] for row in normal], [row[0:2] for row in large])
        for expected, actual in zip(normal, large):
            self.assertAlmostEqual(expected[2] * 1.5, actual[2], delta=.11)
