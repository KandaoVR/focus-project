import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from focus import director
from focus.actions import ACTIONS
from focus.showcase import showcase
from focus.__main__ import main


class DirectorTests(unittest.TestCase):
    def setUp(self):
        local = tempfile.TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.file = Path(local.name) / "history.json"
        self.enterContext(patch.object(director, "HISTORY", self.file))

    def test_local_arc_and_expiry(self):
        for expected in (*director.ARC, director.ARC[0]):
            self.assertEqual(director.direct("local", "caught"), expected)
            director.remember(expected)
        self.assertEqual(director.history(), ["dare", "classic", "double-take"])
        os.utime(self.file, (1, 1))
        self.assertEqual(director.history(), [])

    @patch.dict(os.environ, OPENAI_API_KEY_9061="fake", SONIOX_API_KEY="unused")
    @patch("focus.director.subprocess.run")
    def test_pi_receives_only_labels(self, run):
        self.file.write_text('["not a gesture", "busy", "classic"]')
        run.return_value = subprocess.CompletedProcess([], 0, "dare\n")
        self.assertEqual(director.direct("pi", "caught"), "dare")
        args = run.call_args.kwargs
        data = json.loads(args["input"])
        self.assertEqual(set(data), {"recent", "event", "allowed"})
        self.assertEqual(data["recent"], ["busy", "classic"])
        self.assertNotIn("SONIOX_API_KEY", args["env"])
        for bad in ("classic", "busy", "pan", "dare\nbusy", ""):
            run.return_value.stdout = bad
            with self.assertRaises(RuntimeError):
                director.direct("pi", "caught")

    @patch("focus.__main__.Studio")
    @patch("focus.__main__.MEETING")
    @patch("focus.__main__.direct")
    def test_meeting_skips_agent(self, direct, meeting, studio):
        meeting.exists.return_value = True
        with patch("sys.argv", ["focus", "caught", "--agent", "pi"]):
            main()
        direct.assert_not_called()
        studio.assert_not_called()

    @patch("focus.__main__.Studio")
    def test_preview_is_read_only(self, studio):
        with patch("sys.argv", ["focus", "preview", "--agent", "local"]):
            main()
        studio.assert_not_called()
        self.assertFalse(self.file.exists())

    @patch("focus.__main__.check")
    @patch("focus.__main__.MEETING")
    @patch("focus.__main__.Studio")
    @patch("focus.__main__.Caught")
    def test_only_success_advances_memory(self, caught, studio, meeting, check):
        meeting.exists.return_value = False
        with patch("sys.argv", ["focus", "caught", "--agent", "local"]):
            caught.return_value.rehearse.side_effect = RuntimeError("lost")
            with self.assertRaises(RuntimeError):
                main()
            self.assertFalse(self.file.exists())
            caught.return_value.rehearse.side_effect = None
            main()
            self.assertEqual(director.history(), ["double-take"])

    @patch("focus.showcase.time.sleep")
    @patch("focus.showcase.subprocess.Popen")
    @patch("focus.showcase.Caught")
    def test_showcase(self, caught, popen, sleep):
        studio = MagicMock()
        showcase(studio)
        self.assertEqual([c.kwargs["action"] for c in caught.return_value.rehearse.call_args_list],
                         list(ACTIONS))
        self.assertEqual(studio.guard.call_count, len(ACTIONS))
        self.assertEqual(popen.call_count, len(ACTIONS))
