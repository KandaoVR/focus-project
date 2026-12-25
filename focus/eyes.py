"""A closer look, on this Mac. A small vision model answers in words, so no picture leaves.

Optional: needs the "eyes" extra and Apple silicon. It is small and can be wrong.
"""
from concurrent.futures import ThreadPoolExecutor
import os

import cv2
import numpy as np

REPO, REVISION = "mlx-community/LFM2.5-VL-450M-8bit", "2f52612f8e65a1f45a152c5ad085f7d7ed852b27"
HOLDING = "What is the person holding or showing? Answer in a few words."


class Eyes:
    def __init__(self):
        self.pool = ThreadPoolExecutor(1)      # one thread owns the model
        self.model = None

    def load(self):
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        from huggingface_hub import snapshot_download
        try:
            path = snapshot_download(REPO, revision=REVISION, local_files_only=True)
        except Exception:
            print("  fetching the vision model, 0.5 GB, once", flush=True)
            path = snapshot_download(REPO, revision=REVISION)
        from mlx_vlm import load
        self.model = load(path)
        self.answer(np.zeros((360, 640, 3), np.uint8), "What is this?")

    def prepare(self):
        try:
            self.pool.submit(self.load).result()
            return True
        except Exception as error:
            self.model = None
            print(f"  no close-up vision: {type(error).__name__}. Add --extra eyes to the command.", flush=True)
            return False

    def answer(self, frame, question):
        from PIL import Image
        from mlx_vlm import generate
        from mlx_vlm.prompt_utils import apply_chat_template
        model, processor = self.model
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        prompt = apply_chat_template(processor, model.config, question, num_images=1)
        result = generate(model, processor, prompt, image=[image], max_tokens=45, temperature=0, verbose=False)
        return " ".join(getattr(result, "text", result).split())

    def ask(self, frame, question, timeout=6):
        """Words, or an empty string."""
        if self.model is None or frame is None:
            return ""
        try:
            return self.pool.submit(self.answer, frame, question).result(timeout)
        except Exception:
            return ""


class Shake:
    """Something waved about while the head is still. Tuned on recorded takes: typing stays under .3."""

    def __init__(self):
        self.before, self.history = None, []

    def feed(self, frame, faces, still):
        """The middle of the movement in pixels, once it has gone on for a second."""
        small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (5, 5), 0).astype(np.int16)
        before, self.before = self.before, small if still else None
        if before is None or not still:
            self.history = []
            return None
        moved = (np.abs(small - before) > 18).astype(np.uint8)
        for x, y, w, h in faces:                   # a talking head is not a wave
            x, y, w, h = (int(v / 4) for v in (x, y, w, h))
            moved[max(0, y-6):y+h+6, max(0, x-6):x+w+6] = 0
        self.history = [*self.history, moved][-10:]
        if len(self.history) < 10 or np.sort([m.mean() for m in self.history])[3] < .006:
            return None
        y, x = np.nonzero(sum(self.history))
        self.history = []
        return np.array([np.median(x), np.median(y)]) * 4
