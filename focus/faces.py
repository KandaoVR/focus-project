"""A single local opt-in owner profile. Never use it for access control."""
import hashlib
import os
import urllib.request
from pathlib import Path

import cv2
import numpy as np

LOCAL = Path(os.getenv("FOCUS_DATA_DIR", Path(__file__).resolve().parent.parent / ".local"))
PROFILE = LOCAL / "owner.npy"
MODELS = {
    "face_detection_yunet_2023mar.onnx": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "face_recognition_sface_2021dec.onnx": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}


def setup():
    LOCAL.mkdir(exist_ok=True, mode=0o700)
    for name, digest in MODELS.items():
        path = LOCAL / name
        if not path.exists():
            folder = name.rsplit("_", 1)[0]
            url = f"https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/{folder}/{name}"
            with urllib.request.urlopen(url, timeout=45) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("Model download failed checksum verification")
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected {name} checksum")
    print("Local models ready")


class Faces:
    def __init__(self):
        detect, recognize = [str(LOCAL / name) for name in MODELS]
        self.detector = cv2.FaceDetectorYN.create(detect, "", (320, 320), .85)
        self.recognizer = cv2.FaceRecognizerSF.create(recognize, "")

    def observe(self, image):
        h, w = image.shape[:2]
        self.detector.setInputSize((w, h))
        _, faces = self.detector.detect(image)
        if faces is None or len(faces) != 1:
            return None
        face = faces[0]
        crop = self.recognizer.alignCrop(image, face)
        v = self.recognizer.feature(crop).flatten()
        return v / max(np.linalg.norm(v), 1e-9), (face[0] + face[2]/2)/w

    def enroll(self, studio):
        samples = [self.observe(studio.frame()) for _ in range(5)]
        if any(s is None for s in samples):
            raise RuntimeError("Face the camera alone and retry")
        vectors = np.stack([v for v, _ in samples])
        if (vectors @ vectors.T).min() < .5:
            raise RuntimeError("Unstable match. Try again.")
        with PROFILE.open("xb") as f:
            PROFILE.chmod(0o600)
            np.save(f, vectors)
        print("Stored five local embeddings. Run forget to remove.")

    def owner_side(self, studio):
        owner = np.load(PROFILE, allow_pickle=False)
        xs = []
        for _ in range(3):
            sample = self.observe(studio.frame())
            if sample is None or np.median(owner @ sample[0]) < .50:
                return None
            xs.append(sample[1])
        return 1 if np.median(xs) >= .5 else -1
