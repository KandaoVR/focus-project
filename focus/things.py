"""What is in the room, and where. A local detector names things, the map remembers them.

Optional: needs the "things" extra. Without it Focus only knows places you teach it.
"""
from dataclasses import dataclass, field
import hashlib
import itertools
import os
import queue
import re
import threading
import urllib.request

import numpy as np

from .faces import LOCAL
from .slam import bearing, project, rays

MODEL = "yoloe-11s-seg-pf.pt"
DIGEST = "292bdf157a9ec7315f34b567cb93467c5043cd1889a1cc18abbfdeb88d7a948d"
URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/" + MODEL


def prepare_model():
    """Fetch and verify the detector weights without loading the detector."""
    path = LOCAL / MODEL
    if not path.exists():
        LOCAL.mkdir(exist_ok=True, mode=0o700)
        with urllib.request.urlopen(URL, timeout=45) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != DIGEST:
            raise ValueError("Model download failed checksum verification")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:  # a .pt file can run code
        raise ValueError(f"Unexpected {MODEL} checksum")
    return path

# The detector knows 4,585 labels, "newlywed" among them. Only these reach Focus.
# name: other labels that mean the same / words people say
LABELS = {
    "air conditioner": "air conditioning, exhaust hood / aircon, ac, 空调",
    "mouse": " / 鼠标", "keyboard": "laptop keyboard, musical keyboard / 键盘",
    "laptop": " / macbook, computer, 电脑", "monitor": "computer monitor, computer screen, screen, television / tv, display, 屏幕, 显示器",
    "speaker": " / 音箱", "headphones": "headphone, headset / 耳机", "microphone": "boom microphone / mic, 麦克风",
    "camera": "webcam, video camera, film camera / 相机, 摄像头", "tripod": " / 三脚架",
    "lamp": "table lamp, bedside lamp, wall lamp / light, 灯", "fan": "floor fan, mechanical fan, ceiling fan / 风扇",
    "clock": "wall clock, alarm clock, digital clock / 钟", "watch": " / 手表",
    "phone": "smartphone, iphone / 手机", "tablet": "tablet computer / ipad, 平板",
    "book": "paperback book, hardback book, comic book, notebook / 书", "pen": "pencil, fountain pen / 笔",
    "cup": "mug, coffee cup, paper cup, insulated cup / 杯子", "bottle": "thermos bottle, glass bottle, baby bottle, wine bottle / 瓶子",
    "plant": "pitcher plant / 植物", "flower": " / 花", "vase": "glass vase / 花瓶",
    "toy": "stuffed toy, teddy, doll, rag doll, figurine, duck, wood duck, piggy bank, snowman, robot / 玩具, 鸭子",
    "picture": "frame, picture frame, photo frame, decorative picture, poster, watercolor painting, oil painting / painting, 画",
    "mirror": "bathroom mirror / 镜子", "window": "bay window, bedroom window, glass window / 窗", "door": "bathroom door, glass door / 门",
    "curtain": "blind, shower curtain / 窗帘", "shelf": "bookshelf / 架子", "cabinet": "side cabinet, file cabinet, drawer / 柜子",
    "chair": "office chair, computer chair, swivel chair, folding chair, stool / 椅子", "sofa": "couch / 沙发", "pillow": "throw pillow / 枕头", "bed": "day bed, bunk bed / 床",
    "bag": "handbag, backpack, tote bag, shoulder bag, paper bag, shopping bag / 包", "box": "cardboard box, storage box, carton / 盒子",
    "hat": "cap, baseball hat, straw hat / 帽子", "guitar": "bass guitar / 吉他", "piano": " / 钢琴",
    "cat": "persian cat / 猫", "dog": " / 狗", "umbrella": " / 伞", "printer": " / 打印机", "remote": " / 遥控器",
    "calendar": " / 日历", "scissors": " / 剪刀", "controller": "game controller, Wii controller / gamepad, 手柄", "tissue": " / 纸巾", "towel": "face towel, hand towel, bath towel / 毛巾",
}
LABEL, WORDS = {}, {}
for _name, _text in LABELS.items():
    _same, _said = ([w.strip() for w in part.split(",") if w.strip()] for part in _text.split("/"))
    LABEL |= dict.fromkeys([_name, *_same], _name)
    WORDS[_name] = [_name, *_same, *_said]


@dataclass
class Thing:
    name: str
    at: np.ndarray                 # yaw, pitch
    size: np.ndarray               # degrees
    count: int = 1
    missed: int = 0
    whole: bool = True             # not cut off by the edge of the view
    visited: float = field(default=-1e9)
    id: int = field(default_factory=itertools.count(1).__next__)      # two pictures need telling apart
    about: str = ""                # what a closer look said, "a woman with a yellow halo"
    box: object = None             # where it was in the last picture, while that is being looked at


class Things(threading.Thread):
    """Offer it still frames. It looks when idle, about every two seconds."""

    quit = False

    def __init__(self, detect=None):
        super().__init__(daemon=True)
        self.detect = detect
        self.describe = None           # (picture, question) to words
        self.inbox = queue.Queue(maxsize=1)
        self.all = []
        self.offered = 0.
        self.state = "loading"

    @property
    def known(self):
        """Seen at least twice. One look can be wrong."""
        return [t for t in list(self.all) if t.count >= 2]

    def load(self):
        path = prepare_model()
        # Set before import: no usage reports, no surprise installs, settings stay in here.
        os.environ |= dict(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", YOLO_VERBOSE="false", YOLO_CONFIG_DIR=str(LOCAL))
        from ultralytics import YOLO
        import torch
        model, device = YOLO(path), "mps" if torch.backends.mps.is_available() else "cpu"

        def detect(frame):
            r = model.predict(frame, imgsz=640, conf=.3, device=device, verbose=False)[0].boxes
            return [(model.names[int(c)], float(p), b) for c, p, b in zip(r.cls, r.conf, r.xyxy.cpu().numpy())]
        detect(np.zeros((360, 640, 3), np.uint8))   # the first run compiles for several seconds
        return detect

    loading, loaded = threading.Lock(), None    # one detector for every time it is switched on

    def prepare(self, start=True):
        """Load before the camera wakes. The import stalls every thread for seconds."""
        try:
            with Things.loading:
                if not self.detect:
                    self.detect = Things.loaded = Things.loaded or self.load()
        except Exception as error:
            self.state = f"off ({type(error).__name__})"
            print(f"  cannot name things: {type(error).__name__}. Add --extra things to the command.", flush=True)
            return
        self.state = "looking"
        if start:
            self.start()

    def run(self):
        while not self.quit:
            try:
                frame, pose, focal, now, faces, sharp = self.inbox.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self.merge(self.detect(frame), pose, focal, now, faces)
                self.study(frame if sharp is None else sharp)
            except Exception as error:
                self.state = f"retrying ({type(error).__name__})"

    def offer(self, frame, pose, focal, now, faces=(), sharp=None, every=2.):
        if now - self.offered > every and self.inbox.empty() and self.is_alive():
            self.offered = now
            self.inbox.put_nowait((frame, np.array(pose), focal, now, faces, sharp))

    def study(self, sharp):
        """A few words about one thing in this picture that has none yet."""
        new = next((t for t in self.known if t.box is not None and t.whole and not t.about), None)
        if new is None or self.describe is None:
            return
        scale = sharp.shape[1] / 640
        x0, y0, x1, y1 = new.box
        pad = .1 * max(x1-x0, y1-y0)
        crop = sharp[max(0, int((y0-pad)*scale)):int((y1+pad)*scale), max(0, int((x0-pad)*scale)):int((x1+pad)*scale)]
        new.about = self.describe(crop, f"This is a {new.name}. Say in at most eight words what it shows or looks like, with its colours.").strip(" .")[:70]

    def merge(self, found, pose, focal, now, faces=()):
        kept = []
        for label, score, box in sorted(found, key=lambda f: -f[1]):
            name = LABEL.get(label)
            w, h = box[2]-box[0], box[3]-box[1]
            if name is None or w*h > .45*640*360 or min(w, h) < 12:
                continue
            x, y = (box[0]+box[2])/2, (box[1]+box[3])/2
            if any(f[0] < x < f[0]+f[2] and f[1] < y < f[1]+f[3] for f in faces):
                continue            # glasses are not a phone
            # Two names for one object: the surer one wins.
            if any(overlap(box, b) > .5 for _, b in kept):
                continue
            kept.append((name, box))
        for t in self.all:
            t.box = None
        touched = set()
        for name, box in kept:
            at = bearing([(box[0]+box[2])/2, (box[1]+box[3])/2], pose, focal)
            size = np.degrees([(box[2]-box[0])/focal, (box[3]-box[1])/focal])
            whole = bool(box[0] > 4 and box[1] > 4 and box[2] < 636 and box[3] < 356)
            old = min((t for t in self.all if t.name == name and id(t) not in touched
                       and np.linalg.norm(t.at - at) < max(8, .6*max(*t.size, *size))),
                      key=lambda t: np.linalg.norm(t.at - at), default=None)
            if old is None and any(same(name, at, size, t) for t in self.all):
                continue    # already has a name. If that one is wrong it fades, then this one gets in
            if old is None:
                old = Thing(name, at, size, whole=whole)
                self.all = [*self.all, old]
            else:
                if whole or not old.whole:   # a cut-off view must not move a good one
                    blend = .5 if whole == old.whole else 1.
                    old.at, old.size = old.at + blend*(at-old.at), old.size + blend*(size-old.size)
                    old.whole = whole
                old.count, old.missed = old.count + 1, 0
            old.box = box
            touched.add(id(old))
        # Should have been in view and was not, again and again: it is gone.
        for t in self.all:
            if id(t) in touched:
                continue
            x, y = project(rays([[320, 180]], t.at, focal), pose, focal)[0]
            if np.linalg.norm(t.at - pose) < 40 and 60 < x < 580 and 50 < y < 310:
                t.missed += 1
        kept = []
        for t in sorted(self.all, key=lambda t: -t.count):      # boxes can drift into each other
            if t.missed < (3 if t.count < 2 else 12) and not any(same(t.name, t.at, t.size, k) for k in kept):
                kept.append(t)
        self.all = kept

    def find(self, text, pose=(0, 0)):
        """The thing somebody means, nearest first."""
        text = f" {(text or '').lower()} "
        number = re.search(r"#\s*(\d+)", text)
        if number:
            return next((t for t in self.known if t.id == int(number[1])), None)
        def said(word):
            return word in text if not word.isascii() else f" {word} " in text or f" {word}s " in text
        # Longest word first, so "laptop keyboard" is not the laptop.
        hits = [(max((len(w) for w in WORDS[t.name] if said(w)), default=0), t) for t in self.known]
        hits = [h for h in hits if h[0]]
        if not hits:                    # "the lotus", "the scooter"
            hits = [(0, t) for t in self.known if self.shared(t, text)]
        return min(hits, key=lambda h: (-h[0], -self.shared(h[1], text), np.linalg.norm(h[1].at - pose)))[1] if hits else None

    @staticmethod
    def shared(thing, text):
        """Words of the request that are in what we know about it."""
        return len({w for w in re.findall(r"[a-z]{3,}", text)} & set(re.findall(r"[a-z]{3,}", thing.about.lower())) - {"the", "and", "with"})


def same(name, at, size, t):
    """One object, not two: much the same box, or the same name inside another."""
    a, b = [*(at - size/2), *(at + size/2)], [*(t.at - t.size/2), *(t.at + t.size/2)]
    return overlap(a, b) > .4 or name == t.name and overlap(a, b, True) > .6


def overlap(a, b, of_smaller=False):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0
    both = w * h
    if of_smaller:
        return both / min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1]))
    return both / ((a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - both)
