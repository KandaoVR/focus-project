import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from focus.act import Rig
from focus.mirror import Sample, measure, reflected_offset
from focus.studio import Studio


class MirrorTests(unittest.TestCase):
    def test_lens_motion_relative_to_static_scene(self):
        rng = np.random.default_rng(14)
        room = rng.integers(0, 256, (360, 640, 3), np.uint8)
        marker = rng.integers(0, 256, (50, 50, 3), np.uint8)
        home = room.copy()
        home[155:205,295:345] = marker
        room[149:199,307:357] = marker
        shifted = cv2.warpAffine(room,np.float32([[1,0,-68],[0,1,11]]),(640,360))
        sample = Sample(.5, False, .55, shifted)
        _, wall, lens = next(measure(home, [sample], [270,130,100,100]))
        np.testing.assert_allclose(wall, [-68,11], atol=1)
        self.assertEqual(lens, (12,-6))

    def test_no_texture_means_no_measurement(self):
        image = np.zeros((360,640,3), np.uint8)
        self.assertIsNone(reflected_offset(image, image, np.eye(3), (20,20,60,60)))

    def test_legacy_studio(self):
        s = Studio()
        s.rpc = MagicMock(return_value={"tools":[]})
        self.assertIsNone(s.motor_running())
        self.assertIsNone(s.motor_running())
        s.rpc.assert_called_once()

    def test_confirmed_stop_needs_two_frames(self):
        with patch("focus.act.features", return_value=(range(100), True)), \
             patch("focus.act.displacement", return_value=np.array([52,1])):
            for statuses, count in [([False, True, True, False, False],4),
                                    ([False]*4,3), ([None]*4,3)]:
                studio = MagicMock()
                studio.motor_running.side_effect = statuses
                rig = Rig(studio)
                rig.move(-8,45)
                self.assertEqual(studio.frame.call_count, count+1)

    def test_no_overlap(self):
        with patch("focus.act.features", return_value=(range(100), True)):
            studio = MagicMock()
            studio.motor_running.return_value = True
            with self.assertRaisesRegex(RuntimeError, "still moving"):
                Rig(studio).move(5,30)
            studio.pan.assert_not_called()
