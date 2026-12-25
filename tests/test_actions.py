import unittest
from unittest.mock import MagicMock, patch

from focus.actions import ACTIONS, Beat, choose, sequence
from focus.caught import Caught
from tests.test_caught import face


class ActionTests(unittest.TestCase):
    def test_all_paths_balance_and_mirror(self):
        for name in ACTIONS:
            with self.subTest(action=name):
                right, left = sequence(name), sequence(name, -1)
                self.assertEqual(right[0].hold, 1)
                for path in (right, left):
                    for tilt in (True, False):
                        self.assertEqual(sum(b.degrees for b in path if b.tilt == tilt), 0)
                for a, b in zip(right, left):
                    self.assertEqual(a.degrees, b.degrees if b.tilt else -b.degrees)

    def test_variations(self):
        self.assertEqual(choose(), "double-take")
        with patch("focus.actions.random.choice", return_value="busy") as pick:
            self.assertEqual(choose(playful=True), "busy")
            self.assertEqual(set(pick.call_args.args[0]), set(ACTIONS) - {"classic"})

    def test_reject_bad_path(self):
        for bad in [(Beat("drift", 2, 30),),
                    (Beat("far", 9, 30), Beat("further", 4, 30), Beat("return", -9, 30), Beat("finish", -4, 30)),
                    (Beat("fast", 5, 51), Beat("return", -5, 30))]:
            with patch.dict(ACTIONS, {"bad": bad}), self.assertRaises(ValueError):
                sequence("bad")

    def setUp(self):
        with patch("focus.live.cv2.FaceDetectorYN.create"):
            self.actor = Caught(MagicMock())

    @patch("focus.caught.Rig")
    def test_no_subject_no_trick(self, rig):
        self.actor.detect = MagicMock(return_value=None)
        with self.assertRaisesRegex(RuntimeError, "Come into view"):
            self.actor.rehearse(immediate=True)
        rig.assert_not_called()

    @patch("focus.caught.Rig")
    def test_lost_owner_suppresses_remaining_beats(self, rig):
        self.actor.detect = MagicMock(return_value=face(.04))
        self.actor.hold = MagicMock()
        owner = MagicMock()
        owner.owner_side.side_effect = [1, 1, None]
        with self.assertRaisesRegex(RuntimeError, "Owner match lost"):
            self.actor.rehearse(owner=owner, immediate=True)
        self.assertEqual(rig.return_value.move.call_count, 2)

    @patch("focus.caught.Rig")
    def test_reactive_double_take(self, rig):
        self.actor.detect = MagicMock(side_effect=[face(.32),face(.35),face(.08),face(.03)])
        self.actor.hold = MagicMock()
        self.actor.center = MagicMock()
        self.actor.rehearse()
        self.assertEqual([call.args for call in rig.return_value.move.call_args_list],
                         [(-12,50),(9,25),(-9,50),(12,12)])
        rig.return_value.check_home.assert_called_once()
        self.actor.center.assert_called_once_with(limit=2)
