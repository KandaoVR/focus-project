import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

from focus.feedback import RATE, Recorder, lay


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.r = Recorder(Path(folder.name))

    def fill(self):
        self.r.start(100)
        rng = np.random.default_rng(1)
        for i in range(30):
            t = 100.2 + i * .1
            self.r.add("frame", t, rng.integers(0, 255, (360, 640, 3), np.uint8))
            self.r.add("mic", t, (np.ones(1600) * 1000).astype(np.int16).tobytes())
        self.r.add("voice", 102, (np.ones(12000) * 2000).astype(np.int16).tobytes())
        self.r.add("focus", 102, "'Who, me?'")
        self.r.add("you", 101, "'Focus 看我'")
        self.r.add("state", 101, dict(pose=[1, 2]))
        self.r.add("log", 99, "before the recording")

    def test_send(self):
        self.fill()
        self.r.send(103.5, "too jumpy").join()
        self.assertTrue(self.r.last.startswith("sent sent-"), self.r.last)
        path, = self.r.folder.glob("sent-*")
        self.assertEqual({p.name for p in path.iterdir()},
                         {"recording.mp4", "timeline.md", "moments.jpg", "states.jsonl", "sound.wav"})
        text = (path / "timeline.md").read_text()
        self.assertIn("too jumpy", text)
        self.assertLess(text.index("看我"), text.index("Who, me?"))
        self.assertNotIn("before the recording", text)
        self.assertEqual(json.loads((path / "states.jsonl").read_text())["t"], 1)
        length = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                                "-of", "csv=p=0", str(path / "recording.mp4")]))
        self.assertAlmostEqual(length, 3.5, delta=.15)

    def test_cancel_leaves_nothing(self):
        self.fill()
        self.r.cancel()
        self.assertEqual(list(self.r.folder.iterdir()), [])
        self.assertIsNone(self.r.send(105))

    def test_sound_lands_on_time(self):
        track = lay([(1., np.full(1600, 500, np.int16).tobytes()), (1.1, np.full(1600, 500, np.int16).tobytes())], 16000, 2)
        loud = np.flatnonzero(track)
        self.assertAlmostEqual(loud[0] / RATE, 1, delta=.01)
        self.assertAlmostEqual(loud[-1] / RATE, 1.2, delta=.01)


if __name__ == "__main__":
    unittest.main()
