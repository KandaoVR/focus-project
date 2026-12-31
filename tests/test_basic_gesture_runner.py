import unittest

from focus.basic_gestures import commands


class BasicGestureRunnerTest(unittest.TestCase):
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
