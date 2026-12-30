import unittest
from unittest.mock import Mock, patch

from focus.home import Homing


class HomingTests(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    def test_default_sequence_waits_for_each_motor_stop(self):
        studio = Mock()
        home = Homing(studio)
        now = 0
        for index, (direction, angle) in enumerate(
                [("left", 270), ("right", 140), ("up", 180), ("down", 90)], 1):
            studio.motor_running.return_value = False
            self.assertFalse(home.advance(now))
            studio.command.assert_called_with("move_gimbal", direction=direction, angle=angle,
                                              type="relative", speed=81, timeout=4000)
            self.assertFalse(home.advance(now + .05))  # idle before startup
            studio.motor_running.return_value = True
            self.assertFalse(home.advance(now + .5))
            self.assertEqual(studio.command.call_count, index)
            now += 2
        studio.motor_running.return_value = False
        self.assertTrue(home.advance(now))
        self.assertEqual(studio.command.call_count, 4)

    @patch.dict("os.environ", {"FOCUS_HOME_SPEED": "55"})
    def test_speed_and_missing_feedback(self):
        studio = Mock()
        studio.motor_running.return_value = None
        home = Homing(studio)
        home.advance(0)
        self.assertEqual(studio.command.call_args.kwargs["speed"], 55)
        self.assertFalse(home.advance(.5))
        self.assertEqual(studio.command.call_count, 1)
        home.advance(20)
        self.assertEqual(studio.command.call_args.kwargs["direction"], "right")
        with self.assertRaises(ValueError):
            Homing(studio, 0)
