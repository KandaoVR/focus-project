import unittest
from unittest.mock import MagicMock, call, patch

import cv2
import numpy as np

from focus.caught import Caught, TurnCue, turn_score
from focus.vision import background, displacement
from focus.voice import spoken_cue


def face(score, x=320):
    return np.float32([x-40, 140, 80, 80, x-20, 165, x+20, 165, x+40*score, 180,
                       x-14, 199, x+14, 199, .97])


class CueTests(unittest.TestCase):
    def test_normalized_for_scale_and_roll(self):
        row = face(-.30)
        points = row[4:10].reshape(3,2)
        points[:] = points @ np.array([[0, 2],[-2, 0]])
        self.assertAlmostEqual(turn_score(row), .3)
        self.assertIsNone(turn_score(face(0) * .25))

    def test_no_reaction_to_staring_or_flicker(self):
        cue = TurnCue()
        for n, value in enumerate([.02, .01, .28, .19, .02, .05, .30, .35, .09, None, .06]):
            self.assertFalse(cue.update(value, n*.2))
        self.assertTrue(cue.update(.01, 2.2))

    def test_stale_target(self):
        cue = TurnCue()
        for t, value in [(0,.4),(.2,.3),(2,.01),(2.3,.02)]:
            self.assertFalse(cue.update(value, t))

    def setUp(self):
        self.studio = MagicMock()
        with patch("focus.live.cv2.FaceDetectorYN.create"):
            self.actor = Caught(self.studio)

    def test_stops_with_second_person(self):
        self.studio.frame.return_value = np.zeros((360,640,3), np.uint8)
        self.actor.detector.detect.return_value = (2,np.stack([face(0),face(.3)]))
        with self.assertRaisesRegex(RuntimeError, "Multiple"):
            self.actor.rehearse()
        self.studio.pan.assert_not_called()

    def test_tracking_budget(self):
        self.actor.watch = MagicMock()
        self.actor.detect = MagicMock(side_effect=[face(-.3, 135)] * 6 + [face(0)] * 2)
        self.assertEqual(self.actor.await_turn(1), -1)
        self.assertEqual(self.studio.pan.call_args_list, [call(-7,26),call(-5,26)])

    def test_unknown_person(self):
        owner = MagicMock()
        owner.owner_side.return_value = None
        self.actor.detect = MagicMock(return_value=face(.3, 120))
        with self.assertRaisesRegex(RuntimeError, "Owner"):
            self.actor.rehearse(owner=owner)
        self.studio.pan.assert_not_called()

    @patch("focus.caught.time.monotonic", side_effect=[0,.2,.65,.95,1.2])
    @patch("focus.caught.Rig")
    def test_no_blind_peek(self, rig, clock):
        self.actor.await_turn = MagicMock(return_value=1)
        self.actor.detect = MagicMock(return_value=None)
        with self.assertRaisesRegex(RuntimeError, "Skipping peek"):
            self.actor.rehearse()
        rig.return_value.move.assert_called_once_with(-12,50)

    def test_room_match_ignores_moving_subject(self):
        rng = np.random.default_rng(14)
        room = rng.integers(0, 256, (360, 640, 3), np.uint8)
        shifted = cv2.warpAffine(room, np.float32([[1, 0, -72], [0, 1, 12]]), (640, 360))
        box = np.float32([220, 80, 200, 180])
        person = rng.integers(0, 256, (300, 310, 3), np.uint8)
        room[60:, 150:460] = person
        shifted[60:, 200:510] = person
        home = background(room, box)
        self.assertTrue(all(k.pt[0] < 140 or k.pt[0] > 500 for k in home[0]))
        np.testing.assert_allclose(displacement(home, background(shifted)), [-72, 12], atol=1)

    @patch("focus.voice.subprocess.Popen")
    def test_cue_stops_on_abort(self, popen):
        guard = MagicMock()
        proc = popen.return_value.__enter__.return_value
        proc.poll.return_value = None
        with self.assertRaises(KeyboardInterrupt):
            with spoken_cue(guard):
                raise KeyboardInterrupt
        guard.assert_called_once()
        proc.terminate.assert_called_once()

    def test_complete_take_with_moving_background(self):
        # Simulate the preview lagging each accepted gimbal command by one frame.
        rng = np.random.default_rng(7)
        wall = rng.integers(0,256,(360,640,3),np.uint8)
        shifted = cv2.warpAffine(wall, np.float32([[1,0,54],[0,1,-3]]), (640,360))
        now = 0
        pans = []
        def frame():
            nonlocal now
            now += .20
            if not pans:
                return wall
            before_motion = now - pans[-1][0] < .25
            return shifted if (len(pans) - int(before_motion)) % 2 else wall

        self.studio.frame.side_effect = frame
        self.studio.pan.side_effect = lambda a, s: pans.append((now,a,s))
        rows = [face(.3), face(.31)] + [face(.02)] * 30
        self.actor.detector.detect.side_effect = [(1, [row]) for row in rows]
        with patch("time.monotonic", side_effect=lambda: now):
            self.actor.rehearse(action="classic")
        self.assertEqual([(a,s) for _,a,s in pans], [(-12,50),(12,12)])
        # One late frame + three stable frames + at least one full second.
        self.assertGreaterEqual(pans[1][0]-pans[0][0], 1.8 - 1e-6)
