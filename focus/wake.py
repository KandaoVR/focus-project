"""The wake word, recognised on this Mac. While Focus sleeps no sound leaves and nothing is billed."""
from concurrent.futures import ThreadPoolExecutor
import re

import numpy as np

REPO, REVISION = "mlx-community/whisper-base-mlx", "1e3e249fb8d01c655324bd6841b1deadffd6d04c"
# "weak up" is how it hears some accents.
WAKE = re.compile(r"\b(hey|hi|hello|ok|okay)\W+fo[ck]us+\b|\b(wake|weak|wakey)\W*up\b", re.I)

HINT = "Hey Focus. Wake up, Focus!"           # without it the room turns "hey Focus" into "pay focus"


def woken(text):
    """Also a bare "Focus", or one misheard word before it."""
    words = re.findall(r"\w+", text.lower())
    return bool(WAKE.search(text)) or len(words) <= 2 and any(re.fullmatch(r"fo[ck]us+", w) for w in words)


class Wake:
    pool, model = ThreadPoolExecutor(1), None  # one thread owns the model, loaded once for every time it is switched on

    def load(self):
        if self.model:
            return
        from huggingface_hub import snapshot_download
        try:
            path = snapshot_download(REPO, revision=REVISION, local_files_only=True)
        except Exception:
            print("  fetching the wake word model, 0.15 GB, once", flush=True)
            path = snapshot_download(REPO, revision=REVISION)
        from mlx_audio.stt.utils import load_model
        Wake.model = load_model(path)
        self.words(np.zeros(16000, np.int16).tobytes())

    def prepare(self):
        try:
            self.pool.submit(self.load).result()
        except Exception as error:
            self.model = None
            print(f"  no wake word: {type(error).__name__}. Add --extra eyes, or wake it on the panel.", flush=True)

    def words(self, pcm):
        sound = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        sound = np.concatenate([np.zeros(4800, np.float32), sound, np.zeros(8000, np.float32)])
        return self.model.generate(sound, language="en", temperature=0., initial_prompt=HINT, condition_on_previous_text=False).text.strip()

    def hear(self, pcm):
        """Any words, in any language. For those without a speech service."""
        sound = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        return self.pool.submit(lambda: self.model.generate(sound, temperature=0., condition_on_previous_text=False).text.strip()).result(20)

    def __call__(self, pcm):
        """What was said, if it was a wake word."""
        if self.model is None:
            return ""
        text = self.pool.submit(self.words, pcm).result(10)
        return text if woken(text) else ""
