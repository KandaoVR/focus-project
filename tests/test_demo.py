import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from focus.act import routine
from focus.live import SHAKE, correction
from focus.studio import Studio, check
from focus.vision import displacement, features
from focus.voice import intent


class DemoTests(unittest.TestCase):
    def test_follow(self):
        self.assertIsNone(correction([4, 17]))
        self.assertEqual(correction([-80, 15]), (0, -7))
        self.assertEqual(correction([-5, 38]), (1, 4))

    def test_shake(self):
        self.assertEqual(sum(x[0] for x in SHAKE), 0)
        for angle, speed, _ in SHAKE:
            self.assertTrue(0 < abs(angle) <= 12 and 0 < speed <= 50)

    def test_beat(self):
        for side in (1,-1):
            beats = list(routine(side, True))
            self.assertEqual(sum(b[1] for b in beats), 0)
            self.assertEqual(beats[2][3], 1)

    def test_image_feedback(self):
        frame = np.random.default_rng(5).integers(0,256,(360,640,3),np.uint8)
        moved = cv2.warpAffine(frame,np.float32([[1,0,-44],[0,1,18]]),(640,360))
        np.testing.assert_allclose(displacement(features(frame),features(moved)),[-44,18],atol=1)
        self.assertIsNone(displacement(features(frame),features(frame*0)))

    def test_cue(self):
        self.assertEqual(intent("Focus, look at me!"),"peek")
        self.assertEqual(intent("看我。"),"peek")
        self.assertEqual(intent("开会，停！"),"meeting")
        self.assertIsNone(intent("Don't look at me"))

    def test_guard(self):
        status = dict(device_connected=True, privacy_mode_active=False, is_upgrading=False,
                      is_recording=False, virtual_camera_enabled=False, preview_enabled=True,
                      current_mode="manual")
        with patch("focus.studio.MEETING") as lock:
            lock.exists.return_value = False
            check(status)
            for key in ("is_recording","virtual_camera_enabled","privacy_mode_active"):
                with self.assertRaises(RuntimeError):
                    check({**status, key:True})
            lock.exists.return_value = True
            with self.assertRaises(RuntimeError):
                check(status)

    def test_terminal_unsettled(self):
        s = Studio()
        s.call = MagicMock(side_effect=[{"operation_id":"example"},{"status":"succeeded","settled":False}])
        self.assertFalse(s.command("move_gimbal")["settled"])
        self.assertEqual(s.call.call_count, 2)

    def test_motor_only_session_keeps_preview_closed(self):
        studio = Studio()
        status = dict(device_id="example", device_connected=True, privacy_mode_active=False,
                      is_upgrading=False, is_recording=False, virtual_camera_enabled=False,
                      preview_enabled=False, current_mode="ai_tracking")
        settings = {"ai_tracking": {"enabled": True}}
        studio.call = MagicMock(side_effect=lambda name: status if name == "get_device_status" else settings)
        def command(name, **args):
            if name == "set_control_mode":
                status["current_mode"] = args["mode"]
        studio.command = MagicMock(side_effect=command)
        with patch.object(studio, "_set_preview") as preview, patch.object(studio, "_open_capture") as capture:
            with studio.take(motor_only=True):
                studio.guard(motor_only=True)
            status["current_mode"] = "ai_tracking"
            studio.ensure_manual()
            preview.assert_not_called()
            capture.assert_not_called()

    def test_direct_capture_reuses_stream_and_restores_preview(self):
        studio = Studio()
        studio.direct_capture = True
        studio.guard = MagicMock(return_value={"preview_enabled": True})
        studio.raw = MagicMock()
        capture = MagicMock()
        capture.get.return_value = 30.0
        frame = np.zeros((2, 2, 3), np.uint8)
        capture.read.return_value = True, frame
        with patch.object(studio, "_camera_index", return_value=2), \
                patch("focus.studio.cv2.VideoCapture", return_value=capture) as open_camera:
            self.assertIs(studio.frame(), frame)
            self.assertIs(studio.frame(), frame)
            studio.pause_capture()
        open_camera.assert_called_once_with(2, cv2.CAP_DSHOW)
        capture.release.assert_called_once_with()
        self.assertEqual([call.args for call in studio.raw.call_args_list],
                         [("set_preview",), ("set_preview",)])
        self.assertEqual([call.kwargs["enabled"] for call in studio.raw.call_args_list], [False, True])

    def test_interrupt_restores_tracking(self):
        s = Studio()
        settings = dict(ai_tracking={"enabled":True,"framing":"head","speed":"normal"},
                        control_mode="ai_tracking", preview_enabled=True, zoom_level=20,
                        resolution={},fps=30,virtual_camera_enabled=False)
        status = dict(device_id="example", current_mode="manual",device_connected=True,
                      privacy_mode_active=False)
        s.call = MagicMock(side_effect=[status, settings, status, settings])
        s.command = MagicMock()
        s.guard = MagicMock()
        with patch("focus.studio.check"), self.assertRaises(KeyboardInterrupt):
            with s.take():
                raise KeyboardInterrupt
        self.assertEqual([call.args[0] for call in s.command.call_args_list],
                         ["set_control_mode","stop_move_gimbal","set_ai_tracking"])

    def test_preview_timeout_can_be_confirmed_by_status(self):
        studio = Studio()
        studio.raw = MagicMock(side_effect=TimeoutError("set_preview"))
        studio.call = MagicMock(return_value={"preview_enabled": False})
        studio._set_preview(False)
        studio.call.assert_called_once_with("get_device_status")
        with self.assertRaisesRegex(TimeoutError, "set_preview"):
            studio._set_preview(True)


if __name__ == "__main__":
    unittest.main()
