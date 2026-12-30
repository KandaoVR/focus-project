"""A closer look. When somebody asks about what it sees, one small picture goes to the chosen provider for the answer.
What it looks at by itself is described by a small vision model on this Mac, and so is everything without a key.

Optional: needs the "eyes" extra and Apple silicon. It is small and can be wrong.
"""
from concurrent.futures import ThreadPoolExecutor
import base64
import json
import os
import urllib.request

import cv2
import numpy as np

from . import config

REPO, REVISION = "mlx-community/LFM2.5-VL-450M-8bit", "2f52612f8e65a1f45a152c5ad085f7d7ed852b27"
HOLDING = "What is the person holding or showing? Answer in a few words."


ASKED, WIDTH = "gpt-6-luna", 768       # who answers a question, and how wide a picture it gets, about 50 KB


def shrink(frame, width=WIDTH):
    """Small enough for a slow line and a small bill."""
    if frame.shape[1] > width:
        frame = cv2.resize(frame, (width, round(frame.shape[0] * width / frame.shape[1])), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()


EYES = ("You are the eyes of a small webcam robot. Say only what is really in the picture, in one short sentence. "
        "Count carefully, half hidden people too. If the question assumes something that is not there, say so. Never guess who somebody is.")


def ask_openai(frame, question, timeout=9):
    picture = "data:image/jpeg;base64," + base64.b64encode(shrink(frame, WIDTH if frame.shape[1] < 2 * frame.shape[0] else 1200)).decode()
    body = dict(model=ASKED, store=False, max_output_tokens=300, reasoning=dict(effort="low"),
                instructions=EYES,
                input=[dict(role="user", content=[dict(type="input_text", text=question),
                                                  dict(type="input_image", image_url=picture)])])
    request = urllib.request.Request("https://api.openai.com/v1/responses", json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + config.key("openai")})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    return " ".join(c["text"] for item in data["output"] for c in item.get("content") or [] if c["type"] == "output_text").strip()


class Eyes:
    pool, model = ThreadPoolExecutor(1), None  # one thread owns the model, loaded once for every time it is switched on

    def load(self):
        if self.model:
            return
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        from huggingface_hub import snapshot_download
        try:
            path = snapshot_download(REPO, revision=REVISION, local_files_only=True)
        except Exception:
            print("  fetching the vision model, 0.5 GB, once", flush=True)
            path = snapshot_download(REPO, revision=REVISION)
        from mlx_vlm import load
        Eyes.model = load(path)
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

    def asked(self, frame, question):
        """Somebody wants to know. The good eyes first, the ones on this Mac if the line is down."""
        service = config.current()
        if frame is not None and service and service["name"] != "gemini":    # Gemini looks for itself, in its own line
            try:
                from .chat import look
                if answer := ask_openai(frame, question) if service["name"] == "openai" else look(service, frame, question):
                    return answer
            except Exception as error:
                print(f"  picture question failed ({type(error).__name__}), asking the small model", flush=True)
        return self.ask(frame, question)

    def ask(self, frame, question, timeout=6):
        """Words, or an empty string. Stays on this Mac."""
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
