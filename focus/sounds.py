"""Who it sounds like. Marin talks. Focus chimes and Duck quacks, in the rhythm and melody of what Marin would have said.

Everything here is synthesised on this Mac. The words of the wordless ones are on the panel.
"""
import threading
import time
import weakref

import numpy as np

from .synth import RATE, bell, clock, fade, servo, step

_audio, _speakers = threading.Lock(), weakref.WeakSet()


def speaker(kind, *args, **options):
    """Every output stream is opened here, so refresh_audio knows what is still playing."""
    import sounddevice as sd
    with _audio:
        stream = getattr(sd, kind)(*args, **options)
        _speakers.add(stream)
    return stream


def refresh_audio():
    """PortAudio lists the devices once, and after a sleep or a replug those ids are dead. Only a restart of it
    finds them again. That frees every open stream, so never while a speaker thread still holds one."""
    import sounddevice as sd
    with _audio:
        if any(not s.closed for s in _speakers):
            return False
        sd._terminate()
        sd._initialize()
        return True


CHARACTERS = ("marin", "focus", "duck")
SCALE = [554.4, 659.3, 740, 830.6, 987.8, 1108.7, 1318.5, 1480]     # the notes of the film
CUES = {  # (seconds, pitch)
    "hello": [(0, 554.4), (.12, 830.6), (.24, 1108.7)],
    "idea": [(0, 830.6), (.25, 1108.7), (.5, 1396.9)],               # the end of the film
    "hm": [(0, 830.6), (.16, 1108.7)],
    "yes": [(0, 1108.7), (.13, 1108.7)],
    "no": [(0, 740), (.17, 554.4)],
    "sad": [(0, 880), (.22, 740), (.5, 554.4)],
    "sleepy": [(0, 740), (.45, 659.3), (1.0, 415.3)],
    "oh": [(0, 1661.2)],
    "song": [(.25*i, p) for i, p in enumerate((554.4, 659.3, 740, 880, 740, 987.8, 880))],
}
GESTURES = {"nod": "yes", "shake": "no", "dance": "song", "sulk": "sad", "startle": "oh", "hm": "hm", "yawn": "sleepy", "wakes": "hello",
            "double-take": "idea", "inspect": "idea", "who-me": "hm", "dare": "hello", "busy": "idea", "curious": "hm",
            "peek": "hm", "eye-roll": "sad"}


def quack(pitch, seconds=.2):
    """A buzz through a beak: two resonances, a falling pitch, then a cheap old chip."""
    t = clock(seconds)
    f0 = pitch * .42 * (1 + .25*np.exp(-t*40)) * (1 - .22*t/seconds)
    buzz = 2 * (np.cumsum(f0) / RATE % 1) - 1
    f = np.fft.rfftfreq(len(t), 1/RATE)
    beak = np.exp(-((f-1150)/260)**2) + .7*np.exp(-((f-2500)/420)**2) + .06*(f < 6000)
    x = np.fft.irfft(np.fft.rfft(buzz) * beak, len(t))
    x = np.repeat((x / np.abs(x).max())[::5], 5)[:len(t)]
    return 1.8 * fade(np.round(x*12)/12 * np.minimum(1, t*70) * np.exp(-t*5), .004, .04)


def chord(seconds=3.):
    """The warm end of the film."""
    t = clock(seconds)
    return fade(sum(a*np.sin(2*np.pi*f*t + 1.5*np.sin(2*np.pi*.13*t + p)) for f, a, p in
                    ((138.6, .8, 1), (207.7, .7, 2), (277.2, .5, 3), (349.2, .35, 4), (415.3, .3, 5))) / 2.6 * (1-np.exp(-t*2.5)), .05, 1.4)


class Syllables:
    """Finds the beats in speech as it streams by: (seconds into this piece, pitch 0 to 1, loudness)."""

    HOP = 240       # 10 ms at 24 kHz

    def __init__(self):
        self.rest, self.past = np.zeros(0), np.zeros(1200)
        self.slow, self.since, self.high = 0., 99, .4

    def feed(self, pcm):
        x = np.concatenate([self.rest, np.frombuffer(pcm, np.int16) / 32768])
        early, found = len(self.rest), []
        for i in range(0, len(x) - self.HOP + 1, self.HOP):
            hop = x[i:i+self.HOP]
            self.past = np.concatenate([self.past[self.HOP:], hop])
            level = float(np.sqrt(np.mean(hop*hop)))
            self.since += 1
            if level > .015 and (self.since > 13 and level > 1.3*self.slow or self.since > 30):
                self.since = 0
                found.append((max(0, i-early) / 24000, self.pitch(), min(1., .45 + 4*level)))
            self.slow += .12 * (level - self.slow)
        self.rest = x[len(x) // self.HOP * self.HOP:]
        return found

    def pitch(self):
        """Where the voice is between 130 and 420 Hz. A consonant has none and keeps the last."""
        x = self.past - self.past.mean()
        spectrum = np.fft.rfft(x, 4096)
        match = np.fft.irfft(np.abs(spectrum) ** 2)
        lag = 57 + int(np.argmax(match[57:185]))
        if match[lag] > .4 * match[0] > 0:
            self.high = float(np.clip(np.log(24000/lag/130) / np.log(420/130), 0, 1))
        return self.high


class Sounds:
    """One mixer. Anything may start while something else still rings."""

    tap = staticmethod(lambda kind, at, value: None)

    def __init__(self, character="focus"):
        self.character = character
        self.lock = threading.Lock()
        self.ringing = []              # [sound, position]
        self.stream = None
        self.until = 0.                # the microphone is deaf while it makes a noise
        self.off = False
        self.syllables = Syllables()

    @property
    def wordless(self):
        return self.character != "marin"

    @property
    def busy(self):
        return time.monotonic() < self.until

    def note(self, pitch, seconds=.7):
        return quack(pitch) if self.character == "duck" else bell(pitch, seconds)

    def play(self, sound, gain, delay=0., motor=False):
        if self.off:
            return
        with self.lock:
            self.ringing.append([sound.astype(np.float32) * gain, -int(delay * RATE), motor])
            self.until = max(self.until, time.monotonic() + delay + len(sound)/RATE + .15)
        self.sound()

    def cue(self, name, gain=.16):
        if self.wordless:
            for delay, pitch in CUES[name]:
                self.play(self.note(pitch), gain, delay)

    def welcome(self):
        if self.character == "focus":
            self.play(chord(), .2)
        self.cue("idea" if self.character == "focus" else "hello")

    def move(self, degrees, seconds, delay, gain=.07):
        """The motor of the film. A duck waddles."""
        if self.character == "focus":
            self.play(servo(seconds * 24, 190, 260 + min(480, 9*abs(degrees))), gain, delay, True)
        elif self.character == "duck":
            for i in range(max(2, round(seconds / .19))):
                self.play(step(), 3*gain, delay + .19*i, True)

    def speak(self, pcm):
        """24 kHz speech in, notes out, at the same moments. The motor is another way of speaking, so it stops for words."""
        with self.lock:
            self.ringing = [item for item in self.ringing if not item[2]]
        for at, high, loud in self.syllables.feed(pcm):
            self.play(self.note(SCALE[round(high * (len(SCALE)-1))], .45), .17 * loud, at)

    def stop(self):
        with self.lock:
            self.ringing, self.until = [], 0.

    def mix(self, frames):
        out = np.zeros(frames, np.float32)
        with self.lock:
            for item in self.ringing:
                sound, at, _ = item
                a, b = max(0, -at), min(frames, len(sound) - at)
                if a < b:
                    out[a:b] += sound[at+a:at+b]
                item[1] += frames
            self.ringing = [i for i in self.ringing if i[1] < len(i[0])]
        return np.tanh(out)

    def sound(self):
        """Opened for a noise, closed after a quiet second, so a sleeping Focus costs nothing."""
        with self.lock:
            if self.stream is not None and self.stream.is_alive():
                return
            self.stream = threading.Thread(target=self.run, daemon=True)
            self.stream.start()

    def run(self):
        try:
            with speaker("OutputStream", RATE, 960, channels=1, dtype="float32", latency="low") as stream:
                quiet = 0
                while True:
                    with self.lock:
                        quiet = 0 if self.ringing else quiet + 1
                        if quiet > 50:
                            self.stream = None      # under the lock, so the next noise opens a new one
                            return
                    block = self.mix(960)
                    if not quiet:
                        self.tap("voice", time.monotonic(), (block[::2]*32767).astype(np.int16).tobytes())
                    stream.write(block[:, None])
        except Exception as error:
            print(f"  no sound: {type(error).__name__}", flush=True)
            with self.lock:
                self.ringing, self.until, self.stream = [], 0., None
