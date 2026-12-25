"""Record a moment so a human can say "this felt wrong" and show it.

One click keeps the camera frames, the microphone, Focus's own voice, every event and
the pose. Send turns them into a folder in .local/feedback. Cancel deletes them.
Nothing is uploaded from here.
"""
from datetime import datetime
import json
import shutil
import subprocess
import threading
import wave

import cv2
import numpy as np

from .faces import LOCAL

FOLDER = LOCAL / "feedback"
LIMIT = 300  # seconds
RATE = 24000


def clock(t):
    return f"{int(t//60)}:{t%60:04.1f}"


def lay(chunks, rate, seconds):
    """Place (start, int16 bytes) on one track. Late chunks queue, they never overlap."""
    track, cursor = np.zeros(int(seconds * RATE) + RATE, np.int16), 0
    for start, data in chunks:
        x = np.frombuffer(data, np.int16)
        if rate != RATE:
            x = np.interp(np.arange(len(x)*RATE//rate) * rate/RATE, np.arange(len(x)), x).astype(np.int16)
        place = int(start * RATE)
        # Callback jitter under 150 ms is noise. Butt the blocks together.
        if place < cursor or place - cursor < .15 * RATE:
            place = cursor
        x = x[:max(0, len(track) - place)]
        track[place:place+len(x)] = x
        cursor = place + len(x)
    return track[:int(seconds * RATE)]


class Recorder:
    def __init__(self, folder=FOLDER):
        self.folder, self.lock = folder, threading.Lock()
        self.path = self.started = None
        self.saving = False
        self.last = None               # what happened to the previous one

    @property
    def on(self):
        return self.started is not None

    def start(self, now):
        with self.lock:
            if self.on or self.saving:
                return
            self.path = self.folder / datetime.now().strftime("draft-%Y%m%d-%H%M%S")
            (self.path / "frames").mkdir(parents=True, mode=0o700)
            self.frames, self.events, self.states = [], [], []
            self.mic, self.voice = [], []
            self.started, self.last = now, None

    def elapsed(self, now):
        return now - self.started if self.on else 0.

    def add(self, kind, at, value):
        """Called from the loop, the ears and the mouth."""
        with self.lock:
            if not self.on or not 0 <= at - self.started <= LIMIT:
                return
            t = at - self.started
            if kind == "frame":
                name = f"frames/{len(self.frames):05d}.jpg"
                cv2.imwrite(str(self.path / name), value, [cv2.IMWRITE_JPEG_QUALITY, 85])
                self.frames.append((t, name))
            elif kind in {"mic", "voice"}:
                getattr(self, kind).append((t, value))
            elif kind == "state":
                self.states.append(dict(t=round(t, 2), **value))
            else:
                self.events.append((t, kind, value))

    def cancel(self):
        with self.lock:
            if self.on:
                shutil.rmtree(self.path, ignore_errors=True)
                self.started, self.last = None, "discarded"

    def send(self, now, note=""):
        with self.lock:
            if not self.on:
                return None
            seconds, self.started, self.saving = min(now - self.started, LIMIT), None, True

        def work():
            try:
                self.last = f"sent {self.build(seconds, note).name}"
            except Exception as error:
                self.last = f"could not save: {type(error).__name__}, raw files are in {self.path.name}"
            finally:
                self.saving = False
        thread = threading.Thread(target=work)  # not a daemon, quitting must not cut it off
        thread.start()
        return thread

    def build(self, seconds, note):
        tracks = [lay(self.mic, 16000, seconds), lay(self.voice, RATE, seconds)]
        with wave.open(str(self.path / "sound.wav"), "wb") as out:
            out.setparams((2, 2, RATE, 0, "NONE", ""))
            out.writeframes(np.column_stack(tracks).tobytes())
        if self.frames:
            self.movie(seconds)
            self.sheet()
        (self.path / "states.jsonl").write_text("".join(json.dumps(s) + "\n" for s in self.states))
        (self.path / "timeline.md").write_text(self.timeline(seconds, note, tracks))
        shutil.rmtree(self.path / "frames")
        # The rename is the signal that a feedback is complete.
        return self.path.rename(self.path.with_name(self.path.name.replace("draft-", "sent-")))

    def movie(self, seconds):
        ends = [t for t, _ in self.frames[1:]] + [seconds]
        lines = [f"file '{self.frames[0][1]}'\nduration {self.frames[0][0]:.3f}\n"] if self.frames[0][0] > .02 else []
        lines += [f"file '{name}'\nduration {max(end - t, .01):.3f}\n" for (t, name), end in zip(self.frames, ends)]
        lines.append(f"file '{self.frames[-1][1]}'\n")
        (self.path / "edit.txt").write_text("".join(lines))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", "edit.txt",
                        "-i", "sound.wav", "-t", f"{seconds:.3f}", "-vf", "fps=15", "-c:v", "libx264", "-crf", "23",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", "recording.mp4"],
                       cwd=self.path, check=True, timeout=180)
        (self.path / "edit.txt").unlink()

    def sheet(self, most=16):
        """Stills at the moments something happened, padded with evenly spaced ones."""
        times = [t for t, kind, _ in self.events if kind != "log"] + [t for t, kind, _ in self.events if kind == "log"]
        times = times[:most] + list(np.linspace(0, self.frames[-1][0], max(4, most - len(times))))
        chosen = sorted({min(range(len(self.frames)), key=lambda i: abs(self.frames[i][0] - t)) for t in times})[:most]
        tiles = []
        for i in chosen:
            image = cv2.resize(cv2.imread(str(self.path / self.frames[i][1])), (480, 270))
            cv2.rectangle(image, (0, 0), (92, 30), (0, 0, 0), -1)
            cv2.putText(image, clock(self.frames[i][0]), (8, 22), cv2.FONT_HERSHEY_SIMPLEX, .65, (90, 255, 185), 2)
            tiles.append(image)
        tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % 4)
        cv2.imwrite(str(self.path / "moments.jpg"),
                    np.vstack([np.hstack(tiles[i:i+4]) for i in range(0, len(tiles), 4)]))

    def timeline(self, seconds, note, tracks):
        def level(x):
            return int(np.sqrt(np.mean(x.astype(float)**2))) if len(x) else 0
        lines = ["# Focus feedback", "", f"Note: {note or '(none)'}", "",
                 f"{seconds:.1f} s, {len(self.frames)} frames. Microphone "
                 + (f"level {level(tracks[0])}, peak {int(np.abs(tracks[0].astype(int)).max(initial=0))}." if self.mic else "off."),
                 "In recording.mp4 the left channel is the room, the right is Focus's own voice.", ""]
        lines += [f"- {clock(t)} **{kind}** {value}" for t, kind, value in sorted(self.events, key=lambda e: e[0])]
        return "\n".join(lines) + "\n"
