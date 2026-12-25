"""Who is where. Tracks live in world degrees, so they survive the head turning away."""
from dataclasses import dataclass, field

import cv2
import numpy as np

from .caught import turn_score
from .faces import LOCAL, MODELS, PROFILE
from .slam import bearing

PEOPLE = LOCAL / "people"
SAME = .45  # cosine similarity. A social cue, never authentication.


def profiles():
    """Local, opt-in face vectors keyed by the name given at enrollment."""
    known = {p.stem: np.load(p, allow_pickle=False) for p in sorted(PEOPLE.glob("*.npy"))}
    if PROFILE.is_file():
        known.setdefault("owner", np.load(PROFILE, allow_pickle=False))
    return known


@dataclass
class Person:
    id: int
    at: np.ndarray                 # world yaw, pitch
    seen: float
    box: np.ndarray
    born: float
    velocity: float = 0.           # degrees of yaw per second
    looking: bool = False          # head turned to the lens, not measured gaze
    looking_since: float | None = None
    turned_away: bool = False      # has looked elsewhere since the last catch
    streak: int = 0
    votes: dict = field(default_factory=dict)
    checked: float = -9.
    vector: np.ndarray | None = None
    mouth: np.ndarray | None = None
    talk: list = field(default_factory=list)  # (time, mouth motion)

    @property
    def name(self):
        """A known name, "stranger", or None while undecided."""
        if not self.votes:
            return None
        name, n = max(self.votes.items(), key=lambda kv: kv[1])
        return name if n > 1.5 else None  # two agreeing looks, votes fade

    def talking(self, start, end):
        return float(np.mean([v for t, v in self.talk if start <= t <= end] or [0]))


class People:
    def __init__(self, known=None, detector=None, recognizer=None):
        detect, recognize = [str(LOCAL / name) for name in MODELS]
        self.detector = detector or cv2.FaceDetectorYN.create(detect, "", (640, 360), .72)
        self.recognizer = recognizer or cv2.FaceRecognizerSF.create(recognize, "")
        self.known = profiles() if known is None else known
        self.tracks = []
        self.count = 0
        self.met = {}                  # id: face vector. Memory only, so you stay person 1 today

    def detect(self, frame):
        _, faces = self.detector.detect(frame)
        return [] if faces is None else list(faces)

    def recall(self, p, v):
        """Seen this face earlier today? Then it is the same person, not a new one."""
        if p.vector is None:
            others = {t.id for t in self.tracks if t is not p and p.seen - t.seen < .7}
            best = max((i for i in self.met if i not in others and i != p.id), key=lambda i: self.met[i] @ v, default=None)
            if best is not None and self.met[best] @ v >= SAME:
                self.tracks = [t for t in self.tracks if t is p or t.id != best]
                p.id = best
        p.vector = self.met[p.id] = v

    def identify(self, v):
        scores = {name: float(np.median(vectors @ v)) for name, vectors in self.known.items()}
        best = max(scores, key=scores.get)
        return best if scores[best] >= SAME else "stranger"

    def update(self, frame, faces, pose, focal, now):
        """Returns the people who just arrived."""
        arrived, taken = [], set()
        for face in sorted(faces, key=lambda f: -f[2]):
            at = bearing(face[:2] + face[2:4] / 2, pose, focal)
            near = [p for p in self.tracks if p.id not in taken
                    and np.linalg.norm(p.at + [p.velocity * min(now-p.seen, .5), 0] - at) < 9 + 14 * min(now-p.seen, 1)]
            if near:
                p = min(near, key=lambda p: np.linalg.norm(p.at - at))
                dt = now - p.seen
                if 0 < dt < .6:
                    p.velocity += .35 * (np.clip((at[0]-p.at[0]) / dt, -60, 60) - p.velocity)
                elif dt >= .6:
                    p.velocity = 0
                p.at, p.seen, p.box = at, now, face[:4]
            elif not self.known and len(faces) == 1 and (gone := [p for p in self.tracks if now - p.seen > .3]):
                # One face lost, one face found: the same person moved. Enrolled faces are checked properly instead.
                p = max(gone, key=lambda p: p.seen)
                p.at, p.seen, p.box, p.velocity = at, now, face[:4], 0
            else:
                self.count += 1
                p = Person(self.count, at, now, face[:4], now)
                self.tracks.append(p)
                arrived.append(p)
            taken.add(p.id)
            self.look(p, turn_score(face), now)
            self.listen(p, frame, face, now)
            # Frontal faces only, and a little less often once settled.
            if p.looking and now - p.checked > (2 if p.name or not self.known and p.vector is not None else .4):
                p.checked = now
                v = self.recognizer.feature(self.recognizer.alignCrop(frame, face)).flatten()
                v = v / max(np.linalg.norm(v), 1e-9)
                self.recall(p, v)
                if not self.known:
                    continue
                who = self.identify(v)
                p.votes = {k: v * .8 for k, v in p.votes.items()}
                p.votes[who] = min(p.votes.get(who, 0) + 1, 4)
        self.tracks = [p for p in self.tracks if now - p.seen < 20]
        return arrived

    @staticmethod
    def look(p, score, now):
        looking = score is not None and score <= (.16 if p.looking else .12)
        p.streak = p.streak + 1 if looking != p.looking else 0
        if p.streak >= 2:
            p.looking, p.streak = looking, 0
            p.looking_since = now if looking else None
            if not looking:
                p.turned_away = True

    @staticmethod
    def listen(p, frame, face, now):
        """Mouth motion, to pair a voice with a face."""
        (x1, y1), (x2, y2) = face[10:12], face[12:14]
        w = max(abs(x2-x1), 8)
        cx, cy = (x1+x2)/2, (y1+y2)/2
        crop = frame[max(0, int(cy-.5*w)):int(cy+.8*w), max(0, int(cx-.8*w)):int(cx+.8*w)]
        if crop.size == 0:
            return
        crop = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (24, 20)).astype(float)
        crop = (crop - crop.mean()) / max(crop.std(), 6)
        if p.mouth is not None:
            p.talk.append((now, float(np.abs(crop - p.mouth).mean())))
            del p.talk[:-120]
        p.mouth = crop

    def visible(self, now, within=.7):
        return [p for p in self.tracks if now - p.seen < within]

    def speaker(self, start, end, now):
        """The visible face whose mouth moved most while the words were spoken."""
        faces = [p for p in self.tracks if p.seen >= start - .3]
        return max(faces, key=lambda p: p.talking(start, end), default=None)


def enroll(name, frames):
    """Save five vectors for one consenting person. Images are not kept."""
    people = People(known={})
    vectors = []
    for frame in frames:
        small = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
        faces = people.detect(small)
        if len(faces) == 1:
            v = people.recognizer.feature(people.recognizer.alignCrop(small, faces[0])).flatten()
            vectors.append(v / np.linalg.norm(v))
        if len(vectors) == 5:
            break
    if len(vectors) < 5 or (np.stack(vectors) @ np.stack(vectors).T).min() < .5:
        raise RuntimeError("Face the camera alone, in decent light, and retry")
    PEOPLE.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = PEOPLE / f"{name}.npy"
    np.save(path, np.stack(vectors))
    path.chmod(0o600)
    print(f"Focus will recognise {name}. Remove with: python -m focus forget --name {name}")
