import base64
import queue
import random
import threading
import time
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from focus.alive import Alive
from focus.brain import MOVES, Brain
from focus.neck import GAIN, Neck, travel_time
from focus.calls import is_call
from focus.people import People, Person
from focus.slam import Map, bearing
from focus.sounds import CUES, GESTURES, Sounds, Syllables
from focus.talk import Gate, addressed, command
from focus.things import Thing, Things
from tests.simulator import FOCAL, FakeStudio, Recognizer, Room, Walker


class DirectCaptureTests(unittest.TestCase):
    def test_opens_video_before_moving_the_gimbal(self):
        for direct in (False, True):
            with self.subTest(direct=direct):
                app = Alive(Mock(direct_capture=direct), reel=True, watch_calls=False)
                app.s.call.return_value = {"zoom_level": 0}
                app.snapshot = Mock(side_effect=RuntimeError("stream unavailable"))
                app.home = Mock()
                with self.assertRaisesRegex(RuntimeError, "stream unavailable"):
                    app.learn(42)
                app.home.assert_not_called()

                frame = np.zeros((360, 640, 3), np.uint8)
                app.snapshot = Mock(return_value=frame)
                def check_first_frame(now):
                    self.assertIs(app.frame, frame)
                    raise InterruptedError
                app.home.side_effect = check_first_frame
                with self.assertRaises(InterruptedError):
                    app.learn(42)
                app.home.assert_called_once()

    def test_map_waits_for_confirmed_wide_view(self):
        for direct in (False, True):
            studio = Mock(direct_capture=direct)
            studio.preview_for_zoom.return_value = nullcontext()
            app = Alive(studio, reel=True, watch_calls=False)
            app.snapshot = Mock()
            studio.call.side_effect = [{"zoom_level": 70}, {}, {"zoom_level": 70}, {}, {"zoom_level": 0}]
            with patch("focus.alive.time.sleep"):
                app.prepare_map_view()
            self.assertEqual([c.kwargs for c in studio.call.call_args_list if c.args == ("set_zoom",)],
                             [{"level": 0}, {"level": 0}])
            self.assertEqual(studio.preview_for_zoom.call_count, int(direct))
            app.snapshot.assert_called_once()

    def test_runs_without_studio_zoom_when_preview_is_unavailable(self):
        studio = Mock(direct_capture=True)
        studio.call.side_effect = RuntimeError("PREVIEW_DISABLED")
        app = Alive(studio, reel=True, watch_calls=False)
        app.brain = Mock()
        app.wake = Mock()
        app.tick = Mock()

        def direct_tick():
            app.set_lens(50, 1.)
            app.events.put(("panel", ("zoom_out", None), 1., 1.))
            app.handle(2.)
            app.check_lens(2.)
            app.stopping.set()

        app.tick.side_effect = direct_tick
        app.run()
        app.wake.assert_called_once_with()
        app.tick.assert_called_once_with()
        studio.call.assert_not_called()
        self.assertFalse(app.zoomed(2.))
        self.assertFalse(app.zoom_lands())


class SlamTests(unittest.TestCase):
    def test_bearing_round_trip(self):
        self.assertTrue(np.allclose(bearing([320, 180], [31, -8], 430), [31, -8]))

    def test_maps_then_recovers_after_a_blind_jump(self):
        room, m = Room(), Map()
        for yaw in range(0, 41, 10):
            self.assertTrue(m.update(room.view([yaw, 0])))
            np.testing.assert_allclose(m.pose, [yaw, 0], atol=.6)
        # Covered lens: fall back to the commanded pose, then relocalise from a wrong guess.
        self.assertFalse(m.update(np.zeros((360, 640, 3), np.uint8), guess=[10, 0]))
        for _ in range(3):
            found = m.update(room.view([3, 5]), guess=[38, 0])
        self.assertTrue(found)
        np.testing.assert_allclose(m.pose, [3, 5], atol=.6)



class PanoramaTests(unittest.TestCase):
    def test_live_view_lands_on_the_same_wall(self):
        from focus.panorama import Panorama
        room, p = Room(), Panorama()
        for yaw in (-20, 0, 20):
            p.add(room.view([yaw, 0]), [yaw, 0], FOCAL)
        # A pose between keyframes must agree with what they stitched.
        seen = p.render([-10, -8, 26, 8], room.view([8, 3]), [8, 3], FOCAL).astype(float)
        memory = p.render([-10, -8, 26, 8]).astype(float) / .42
        self.assertEqual(seen.shape, (144, 324, 3))
        self.assertLess(np.median(np.abs(seen - memory)), 5)

    def test_people_are_not_painted_into_the_room(self):
        from focus.panorama import Panorama
        room, p = Room(), Panorama()
        view = room.view([0, 0])
        view[120:, 270:370] = (0, 0, 255)
        p.add(view, [0, 0], FOCAL, [(290, 142, 60, 76)])
        p.add(room.view([12, 0]), [12, 0], FOCAL)
        red = p.render([-3, 0, 3, 8]).astype(int)
        self.assertLess(((red[..., 2] - red[..., 0]) > 95).mean(), .2)


class WordTests(unittest.TestCase):
    def test_commands(self):
        for text, want in {
            "Hey Focus, look at me!": ("look_me", None), "Focus, stop.": ("stop", None),
            "Focus 看我": ("look_me", None), "开会了": ("meeting", None), "会开完了": ("resume", None),
            "Focus, the meeting is over": ("resume", None), "Focus, look left": ("left", None),
            "Focus, remember this as the door": ("remember", "door"),
            "Focus, look at the door": ("look_place", "door"), "记住这里是门口": ("remember", "门口"),
            "Focus, stop staring at me": ("look_away", None), "Focus, don't dance": None,
            "Focus, how are you today": None, "Oh, zoom into the mouse.": ("zoom_to", "mouse"),
            "zoom in on my lamp": ("zoom_to", "lamp"), "Zoom back.": ("zoom_out", None), "zoom in please": ("zoom_in", None),
            "放大空调": ("zoom_to", "空调"), "Can you look at my air conditioner?": ("look_place", "air conditioner"), "别看我": ("look_away", None),
        }.items():
            self.assertEqual(command(text), want, text)
        self.assertTrue(addressed("okay focus dance"))
        self.assertFalse(addressed("the weather is nice"))

    def test_gate_keeps_silence_local(self):
        gate, rng = Gate(), np.random.default_rng(1)
        block = lambda level: (rng.normal(0, level, 1600)).astype(np.int16).tobytes()
        sent = sum(len(gate.feed(i*.1, block(60))[1]) for i in range(50))
        self.assertEqual(sent, 0)
        kinds = [gate.feed(5+i*.1, block(1500 if i < 8 else 60))[0] for i in range(20)]
        self.assertEqual((kinds.count("start"), kinds.count("end")), (1, 1))
        for i in range(10):
            gate.feed(8+i*.1, block(60))
        def bangs(levels):
            gate = Gate()
            return sum(bool(gate.feed(i*.1, block(v)) and gate.bang) for i, v in enumerate(levels))
        self.assertEqual(bangs([60]*20 + [12000] + [60]*10), 1)
        self.assertEqual(bangs([60]*20 + [9000]*8 + [60]*10), 0)

    def test_calls(self):
        self.assertTrue(is_call("us.zoom.xos", 5, me=1))
        self.assertTrue(is_call("com.google.Chrome.helper", 5, me=1))
        self.assertTrue(is_call("com.apple.FaceTime", 5, me=1))
        for quiet in ("com.apple.CoreSpeech", "com.kandao.webcam-controller-app", ""):
            self.assertFalse(is_call(quiet, 5, me=1))
        self.assertFalse(is_call("us.zoom.xos", 1, me=1))


def seen(name="air conditioning", score=.9, box=(300, 100, 400, 140)):
    return name, score, np.array(box, float)


class ThingTests(unittest.TestCase):
    def test_remembers_where_things_are(self):
        t = Things(detect=lambda f: [])
        t.merge([seen()], [0, 0], FOCAL, 1)
        self.assertEqual(t.known, [])                          # one look can be wrong
        # The same spot on the wall, seen from another angle and called something else.
        x = 350 - FOCAL * np.tan(np.radians(10))
        t.merge([seen("exhaust hood", box=(x-50, 100, x+50, 140)), seen("newlywed", box=(0, 0, 90, 90))], [10, 0], FOCAL, 2)
        self.assertEqual([k.name for k in t.known], ["air conditioner"])
        for words in ("my air conditioner please", "the AC", "空调"):
            self.assertIs(t.find(words), t.known[0], words)
        self.assertIsNone(t.find("place"))                     # contains "ac"
        for i in range(12):
            t.merge([], [0, 0], FOCAL, 3 + i)
        self.assertEqual(t.all, [])                            # taken away

    def test_surest_name_wins(self):
        t = Things(detect=lambda f: [])
        for i in range(2):
            t.merge([seen("laptop", .4), seen("keyboard", .8)], [0, 0], FOCAL, i)
        self.assertEqual([k.name for k in t.known], ["keyboard"])
        for i in range(2):
            t.merge([seen("laptop", .4)], [0, 0], FOCAL, i)
        self.assertEqual([k.name for k in t.known], ["keyboard"])   # not two things in one spot
        for i in range(20):
            t.merge([seen("laptop", .4)], [0, 0], FOCAL, i)
        self.assertEqual([k.name for k in t.known], ["laptop"])     # but it can change its mind


class BrainTests(unittest.TestCase):
    def setUp(self):
        self.people = People(known={}, detector=Walker(None), recognizer=Recognizer())
        self.brain = Brain(Map(), self.people, 0., rng=random.Random(1))

    def person(self, at=(0, 0), **kw):
        p = Person(len(self.people.tracks)+1, np.array(at, float), 1., np.array([0, 0, 60, 76]), 0., **kw)
        self.people.tracks.append(p)
        return p

    def test_gestures_come_home_inside_the_envelope(self):
        for name, beats in MOVES.items():
            self.assertEqual(beats[-1][:2], (0, 34) if name == "yawn" else (0, 0), name)      # it stays down asleep
            self.assertTrue(all(abs(p) <= 36 and abs(t) <= (34 if name == "yawn" else 20) and h <= 2.5 for p, t, h, *_ in beats), name)

    def test_only_listens_when_spoken_to(self):
        self.assertIsNone(self.brain.hear("let's go dance tonight with everyone", 0, 1, 1))
        self.assertIsNone(self.brain.playing)
        self.brain.hear("Focus, dance", 0, 1, 1)
        self.assertEqual(self.brain.playing, "dance")

    def test_alone_with_you_it_goes_and_looks(self):
        things = self.brain.things = Things(detect=lambda f: [])
        for i in range(2):
            things.merge([seen()], [0, 0], FOCAL, i)
        self.brain.hear("oh zoom into the air conditioner", 0, 1, 1)
        self.assertIsNone(self.brain.playing)                  # nobody here, so not for us
        self.person(talk=[(.5, .9)])
        self.brain.hear("we should zoom into the subject", 0, 1, 1)
        self.assertNotEqual(self.brain.playing, "inspect")
        self.brain.hear("oh zoom into the air conditioner", 0, 1, 1)
        self.assertEqual(self.brain.playing, "inspect")

    def test_listens_instead_of_clowning(self):
        self.person(turned_away=True, looking=True)
        self.brain.talking, self.brain.next_whim, self.brain.next_catch = True, 0, 0
        for t in range(10, 20):
            self.people.tracks[0].seen = t * .1
            self.brain.tick(t * .1, True)
            self.assertIsNone(self.brain.playing)

    def test_you_look_and_it_looks_back(self):
        p = self.person(looking=True, turned_away=True)
        self.brain.next_whim = 1e9
        self.brain.whim(p, 9.)                         # idly busy with something else
        p.seen = 10.
        self.brain.tick(10., False)
        self.assertEqual(self.brain.playing, "hm")
        self.brain.play("dance", 20.)                  # but what you asked for is finished first
        p.turned_away, p.seen = True, 20.1
        self.brain.tick(20.1, False)
        self.assertEqual(self.brain.playing, "dance")

    def test_it_never_hides_from_you_by_itself(self):
        p, seen = self.person(), set()
        for i in range(6000):
            t = i * .1
            p.seen, self.brain.busy_at = t, t
            if i % 80 == 0:
                p.looking = not p.looking
                p.turned_away = p.turned_away or not p.looking
            self.brain.tick(t, True)
            seen.add(self.brain.playing)
        self.assertIn("hm", seen)
        self.assertFalse(seen & {"caught", "who-me", "busy", "dare", "double-take"}, seen)

    def test_no_trick_twice_in_a_row(self):
        p, played = self.person(), []
        for i in range(40):
            self.brain.whim(p, 1.)
            played.append(self.brain.recent[-1])
        self.assertTrue(all(a != b for a, b in zip(played, played[1:])))

    def test_voice_is_paired_with_the_moving_mouth(self):
        quiet = self.person((-20, 0), talk=[(.5, .1)])
        loud = self.person((20, 0), talk=[(.5, .9)])
        self.brain.hear("Focus, look at me", 0, 1, 1)
        np.testing.assert_allclose(self.brain.glance, loud.at)
        self.assertIsNot(self.brain.focus, quiet.id)

    def test_strangers_are_refused_but_can_always_stop_it(self):
        self.people.known = {"friend": np.eye(3)}
        self.person(votes={"stranger": 3}, looking=True, talk=[(.5, .9)])
        self.brain.hear("Focus, dance", 0, 1, 1)
        self.assertEqual(self.brain.playing, "shake")
        self.assertEqual(self.brain.hear("stop", 0, 1, 1), "stop")
        self.assertTrue(self.brain.frozen)
        self.assertIsNone(self.brain.tick(2, False))

    def test_recognition_needs_two_votes(self):
        self.people.known = {"friend": np.array([[1., 0, 0]])}
        face = np.float32([290, 142, 60, 76, 305, 170, 335, 170, 320, 185, 310, 200, 330, 200, .9])
        for i in range(12):
            self.people.update(np.zeros((360, 640, 3), np.uint8), [face], np.zeros(2), 430, i*.1)
            if i < 4:
                self.assertIsNone(self.people.tracks[0].name)
        self.assertEqual(self.people.tracks[0].name, "friend")

    def test_gets_bored_and_sleeps_alone(self):
        t, seen = 0, set()
        while t < 330:
            t += .1
            self.brain.tick(t, True)
            seen.add(self.brain.playing)
        self.assertTrue(self.brain.asleep)
        self.assertIn("yawn", seen)
        self.brain.bang(t)
        self.assertTrue(self.brain.asleep)          # only words or a button
        self.brain.wake_up(t)
        self.assertEqual((self.brain.asleep, self.brain.playing), (False, "wakes"))


class SleepTests(unittest.TestCase):
    def test_asleep_nothing_goes_out_and_only_the_wake_word_wakes(self):
        from focus.talk import Ears
        from focus.wake import woken
        for text in ("Hey Focus!", "hey, focus.", "Wake up!", "Weak up", "Please focus.", "Focus!"):
            self.assertTrue(woken(text), text)
        for text in ("I need to focus on this", "let's wrap it up", "make up your mind", "Folks, look"):
            self.assertFalse(woken(text), text)
        events, asked = queue.Queue(), []
        ears = Ears(events)
        ears.converse = lambda partial: self.fail("it opened a paid session while asleep")
        ears.spot = lambda pcm: asked.append(len(pcm)) or ("wake up" if len(asked) == 2 else "")
        ears.asleep.set()
        noise = np.random.default_rng(1)
        t = 0.
        for burst in range(2):
            for loud in [False] * 8 + [True] * 10 + [False] * 14:
                tone = np.sin(np.arange(1600) * 2 * np.pi * 180 / 16000) * (6000 if loud else 0)
                ears.audio.put((t, (tone + noise.normal(0, 20, 1600)).astype(np.int16).tobytes()))
                t += .1
        threading.Timer(1, ears.quit.set).start()
        ears.session()
        self.assertEqual(len(asked), 2)
        self.assertEqual([events.get_nowait()[0] for _ in range(events.qsize())].count("wake"), 1)

    def test_the_microphone_is_found_again_after_a_sleep(self):
        """Its id is dead until PortAudio restarts, it shows up late, and nothing may be playing meanwhile."""
        from focus import sounds
        from focus.talk import Ears

        class PortAudioError(Exception):
            pass
        log, playing = [], Mock(closed=False)
        lists = [["Focus"], ["MacBook"], ["MacBook", "Focus"]]     # at launch, just awake, a moment later

        def microphone(rate, block, device, *rest, **options):
            log.append(("open", device))
            if device != 1:
                raise PortAudioError
            return nullcontext()
        fake = SimpleNamespace(PortAudioError=PortAudioError, RawInputStream=microphone,
            query_devices=lambda: [dict(name=n, max_input_channels=1) for n in lists[0]],
            RawOutputStream=lambda: playing,
            _terminate=lambda: log.append("restart"), _initialize=lambda: lists.pop(0))
        ears = Ears(queue.Queue())
        waits = []

        def wait(seconds):
            waits.append(seconds)
            playing.closed = len(waits) >= 2
        with patch.dict("sys.modules", sounddevice=fake), patch.object(sounds, "_speakers", set()), \
                patch.object(ears.quit, "wait", wait):
            sounds.speaker("RawOutputStream")
            ears.session = ears.quit.set
            ears.run()
        self.assertEqual(log, [("open", 0), ("open", 0), "restart", "restart", ("open", 1)])

    def test_a_line_that_stopped_listening_is_given_up(self):
        from focus.duplex import Duplex
        line = Duplex.__new__(Duplex)
        line.failed, line.notes, line.next_send, line.put = None, queue.Queue(), 0., lambda **e: None
        line.waiting = line.pictures = 0
        line.unheard, line.deaf_since, line.said_at = 0, time.monotonic() - 50, 0.
        line.send(bytes(320))
        for _ in range(6):
            line.finalize(0, 1)
        with self.assertRaises(ConnectionError):
            line.send(bytes(320))

    def test_a_picture_goes_out_small_and_the_mac_answers_when_it_cannot(self):
        from focus import eyes
        frame = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), np.uint8)
        self.assertEqual(cv2.imdecode(np.frombuffer(eyes.shrink(frame), np.uint8), 1).shape, (432, 768, 3))
        e = eyes.Eyes()
        e.ask = lambda frame, question: "from the Mac"
        with patch("focus.config.current", return_value=dict(name="openai")), patch("builtins.print"):
            with patch("focus.eyes.ask_openai", side_effect=OSError):
                self.assertEqual(e.asked(frame, "?"), "from the Mac")
            with patch("focus.eyes.ask_openai", return_value="Three people."):
                self.assertEqual(e.asked(frame, "?"), "Three people.")

    def test_its_own_voice_is_not_yours_however_late_it_is_processed(self):
        from focus.talk import Ears
        ears, sent = Ears(queue.Queue()), []       # not talking any more when the queue is worked off
        link = type("L", (), dict(duplex=True, active=time.monotonic(), finalize=lambda s, a, b: None, keepalive=lambda s, t: None, close=lambda s: None,
                                  send=lambda s, block, muted=False: sent.append((np.abs(np.frombuffer(block, np.int16)).max() > 1000, muted))))()
        ears.converse = lambda partial: link
        noise, t = np.random.default_rng(1), 0.
        for own, loud in [(False, False)] * 8 + [(False, True)] * 8 + [(True, True)] * 10 + [(False, False)] * 8:
            tone = np.sin(np.arange(1600) * 2 * np.pi * 180 / 16000) * (6000 if loud else 0)
            ears.audio.put((t, (tone + noise.normal(0, 20, 1600)).astype(np.int16).tobytes(), own))
            t += .1
        threading.Timer(1, ears.quit.set).start()
        ears.session()
        self.assertEqual(sum(loud and muted for loud, muted in sent), 10)
        self.assertLessEqual(sum(loud and not muted for loud, muted in sent), 8)

    def test_the_page_outlives_the_performance(self):
        from focus.alive import Stage
        stage = Stage()
        self.assertEqual(stage.state()["power"], "starting")
        stage.on.clear()
        self.assertEqual(stage.state()["mode"], "off")
        stage.leave()
        self.assertTrue(stage.quit.is_set())


DARK = dict(content=[dict(type="image", data=base64.b64encode(
    cv2.imencode(".jpg", np.zeros((360, 640, 3), np.uint8))[1].tobytes()).decode())])


class _Simulated(unittest.TestCase):
    """Real loop, real SLAM, pretend room. Time is faked so this runs fast."""

    def app(self, **options):
        self.now = 0.
        clock = lambda: self.now
        def sleep(s):
            self.now += s
        for target, new in (("focus.alive.time.monotonic", clock), ("focus.alive.time.sleep", sleep),
                            ("focus.alive.MEETING", type("No", (), {"exists": lambda *_: False, "unlink": lambda *a, **k: None})()),
                            ("builtins.print", lambda *a, **k: None)):
            p = patch(target, new)
            p.start()
            self.addCleanup(p.stop)
        self.studio = FakeStudio(clock, lambda: sleep(.08))
        walker = Walker(self.studio)
        with patch("focus.alive.People", lambda: People(known={}, detector=walker, recognizer=Recognizer())):
            app = Alive(self.studio, watch_calls=False, **options)
        app.wake()
        app.brain.rng.seed(4)
        # Waking calls its first 10 degree pan the start, so home must match the start pose.
        np.testing.assert_allclose(self.studio.pose(), [0, 0], atol=3)
        return app, walker

    def step(self, app, seconds, each=lambda t: None):
        trace, start = [], self.now
        while self.now - start < seconds:
            each(self.now - start)
            app.tick()
            trace.append((self.now, *self.studio.pose(), app.brain.stage))
        return trace


class ReelTake(_Simulated):
    def test_the_reel(self):
        app, walker = self.app(reel=True)
        still = self.step(app, 3)
        self.assertLess(max(abs(r[1]) for r in still[10:]), 3)

        def walk(t):
            walker.at = np.array([min(-28 + 22*t, 42), -6.])
            walker.facing = t > 5.5
        trace = self.step(app, 18, walk)
        t = {}
        for when, yaw, pitch, stage in trace:
            t.setdefault(stage, when)
        self.assertEqual([s for s in sorted(t, key=t.get)][:4], ["innocent", "follow", "caught", "cut"])
        caught = [r for r in trace if r[3] == "caught"]
        hidden = [r[0] for r in caught if abs(r[1]) < 4]
        self.assertGreater(hidden[-1] - hidden[0], .9)      # innocent for a second
        self.assertLess(hidden[-1] - hidden[0], 1.7)
        self.assertGreater(caught[0][1], 30)                # was watching
        self.assertGreater(caught[-1][1], 34)               # and looks again


class ShakeTests(unittest.TestCase):
    def test_a_wave_is_noticed_a_nudge_is_not(self):
        from focus.eyes import Shake
        base, found = Room().view([0, 0]), {}
        for name, moving in (("wave", range(30)), ("nudge", range(3)), ("nothing", ())):
            shake, found[name] = Shake(), None
            for i in range(30):
                frame = base.copy()
                x = 420 + (25 * (-1)**i if i in moving else 0)
                cv2.rectangle(frame, (x, 200), (x+90, 270), (250, 250, 250), -1)
                at = shake.feed(frame, [], True)
                found[name] = at if at is not None else found[name]
        self.assertLess(np.linalg.norm(found["wave"] - [465, 235]), 50)
        self.assertIsNone(found["nudge"])
        self.assertIsNone(found["nothing"])


class InspectTake(_Simulated):
    def test_swings_over_zooms_and_comes_back(self):
        app, _ = self.app(things=True)
        app.brain.next_whim = 1e9
        for i in range(2):
            app.things.merge([seen()], [25, 5], FOCAL, i)
        thing = app.things.known[0]
        app.brain.obey("look_place", "air conditioner", self.now)
        zooms = []
        def each(t):
            zooms.append((t, self.studio.zoom, *self.studio.pose()))
        self.step(app, 7, each)                                # the simulator fails if it moves while zoomed
        close = [z for z in zooms if z[1] > 0]
        self.assertLess(close[0][0], 3)
        np.testing.assert_allclose(close[-1][2:], thing.at, atol=4.5)
        self.assertEqual(self.studio.zoom, 0)
        np.testing.assert_allclose(self.studio.pose(), [0, 0], atol=3)
        self.assertRegex(app.scene(), r"air conditioner #\d+ \(right\)")

    def test_a_dropped_zoom_out_is_asked_again(self):
        app, _ = self.app()
        app.brain.next_whim = 1e9
        app.brain.obey("zoom_in", None, self.now)
        self.step(app, 1.5)
        self.studio.deaf = 2
        app.brain.obey("left", None, self.now)                 # the simulator fails if it turns while zoomed
        far = min(r[1] for r in self.step(app, 6))             # it comes home again after the glance
        self.assertEqual(self.studio.zoom, 0)
        self.assertLess(far, -20)
        self.assertTrue(app.room.tracked)


class LostTake(_Simulated):
    def test_it_does_not_clown_while_talking_or_swing_where_it_got_lost(self):
        app, _ = self.app()
        b = app.brain
        b.chat_at, b.next_whim, b.next_catch = self.now, 0, 0
        b.tick(self.now, False)
        self.assertGreater(b.next_whim, self.now + 5)
        self.assertEqual(b.safe(np.zeros(2), 34), 1)
        b.avoid.append(38.)
        self.assertEqual(b.safe(np.zeros(2), 34), -1)
        self.assertEqual(b.safe(np.zeros(2), -34), -1)

    def test_lost_means_hold_still(self):
        app, _ = self.app()
        self.studio.raw = lambda *a, **k: (self.studio.frame_time(), DARK)[1]     # a hand over the lens
        self.step(app, 2)
        app.brain.play("dance", self.now)
        self.step(app, 3)
        mark = len(self.studio.log)
        for name in ("dance", "who-me"):
            app.brain.play(name, self.now)
            self.step(app, 4)
        self.assertNotIn("move_gimbal", [n for _, n, _ in self.studio.log[mark:]])

    def test_a_call_ends_the_close_up(self):
        app, _ = self.app()
        app.brain.obey("zoom_in", None, self.now)
        self.step(app, 1.5)
        self.assertEqual(self.studio.zoom, 100)
        self.studio.status = dict(virtual_camera_enabled=True)
        self.step(app, 1)
        self.assertEqual((app.gate, self.studio.zoom), ("meeting", 0))


class ScanTake(_Simulated):
    """The buttons and a call, before it knows the room."""

    def asleep_studio(self, **status):
        """An app that has not learned the room yet."""
        app, _ = self.app()
        app.ready, app.events = False, queue.Queue()
        self.studio.log.clear()
        self.studio.status = status
        return app

    def moves(self):
        return [a for _, n, a in self.studio.log if n == "move_gimbal"]

    def test_stop_keeps_preview_running_before_first_scan_frame(self):
        app = self.asleep_studio()
        app.brain = None
        app.events.put(("panel", ("stop", None), 0, 0))
        with patch.object(app, "tick", wraps=app.tick) as tick:
            app.run(.8)
        self.assertTrue(tick.called)
        self.assertTrue(app.brain.frozen)
        self.assertFalse(app.leaving)
        self.assertEqual(self.moves(), [])

    def test_stop_during_the_scan_stops_the_scan(self):
        app = self.asleep_studio()
        app.events.put(("panel", ("mic", "off"), 0, 0))
        see = app.see
        def press(*a):
            app.events.put(("panel", ("power", "off"), 0, 0))
            return see(*a)
        app.see = press
        with self.assertRaisesRegex(RuntimeError, "Stopped"):
            app.wake()
        self.assertLessEqual(len(self.moves()), 5)
        self.assertEqual(app.settings, {"mic": "off"})

    def downs(self):
        return sum(a["angle"] for a in self.moves() if a["direction"] == "down")

    def test_off_during_the_scan_puts_the_head_down(self):
        app = self.asleep_studio()
        app.events.put(("panel", ("power", "off"), 0, 0))
        with self.assertRaisesRegex(RuntimeError, "Stopped"):
            app.wake()
        self.assertTrue(app.leaving)
        self.assertGreater(self.downs(), 25)

    def test_off_after_stop_puts_the_head_down(self):
        app, _ = self.app()
        app.events.put(("panel", ("stop", None), self.now, 0))
        self.step(app, 1)
        self.studio.log.clear()
        app.events.put(("panel", ("power", "off"), self.now, 0))
        for _ in range(400):
            if app.stopping.is_set():
                break
            app.tick()
        self.assertTrue(app.stopping.is_set())
        app.tuck_in()
        self.assertGreater(self.downs(), 25)
        self.assertGreater(app.neck.end[1], 25)

    def test_starts_even_when_people_hide_the_room(self):
        app = self.asleep_studio()
        rng = np.random.default_rng(5)
        def busy(*a, **k):                      # plenty to see, never the same twice
            self.studio.frame_time()
            view = cv2.resize(rng.integers(0, 256, (45, 80, 3), np.uint8), (640, 360), interpolation=cv2.INTER_NEAREST)
            return dict(content=[dict(type="image", data=base64.b64encode(cv2.imencode(".jpg", view)[1].tobytes()).decode())])
        self.studio.raw = busy
        app.wake()
        self.assertTrue(app.ready)
        self.assertEqual(sum(m["direction"] == "left" and m["angle"] == 270 for m in self.moves()), 1)
        np.testing.assert_allclose(self.studio.pose(self.now + 3), [0, 0], atol=4)
        self.step(app, 5)

    def test_says_so_when_it_sees_nothing(self):
        app = self.asleep_studio()
        self.studio.raw = lambda *a, **k: (self.studio.frame_time(), DARK)[1]
        with self.assertRaisesRegex(RuntimeError, "Could not see"):
            app.wake()
        self.assertEqual(sum(m["direction"] == "left" and m["angle"] == 270 for m in self.moves()), 2)

    def test_looks_up_at_the_sky_and_comes_back(self):
        app, _ = self.app()
        app.brain.obey("up", None, self.now)
        top = min(r[2] for r in self.step(app, 5))
        self.assertLess(top, -25)
        self.step(app, 6)
        self.assertGreater(self.studio.pose()[1], -24)

    def test_the_voice_hears_about_everybody(self):
        app, _ = self.app()
        from focus.people import Person
        for i, x in enumerate((-20., 0., 20.)):
            app.people.tracks.append(Person(i, np.array([x, 0.]), self.now, np.zeros(4), self.now))
        self.assertEqual(app.scene().count("a person"), 3)

    def test_turns_to_somebody_and_counts_left_and_right(self):
        app, _ = self.app()
        from focus.people import Person
        app.people.tracks = [Person(3, np.array([-20., -5]), self.now, np.zeros(4), self.now), Person(4, np.array([25., -5]), self.now, np.zeros(4), self.now)]
        went = []
        app.gaze = lambda at, *a: went.append(tuple(np.round(at)))
        app.sharp = np.zeros((360, 640, 3), np.uint8)
        for word in ("person #3", "person right", "the person on the left", "left and down"):
            text, frame = app.carry_out("look", dict(target=word))
            self.assertEqual(frame.shape, (360, 640, 3))        # never blind
        self.assertEqual(went, [(-20, -5), (25, -5), (-20, -5), (-30, 15)])
        text, _ = app.carry_out("turn", dict(pan=40, tilt=90))
        self.assertIn("out of reach", text)
        self.assertEqual(went.pop(), (40, -45))
        chart = app.chart(np.array([-20., -5.]), app.room.focal)
        self.assertIn("person #3 at x 0.50 y 0.50", chart)      # what the map says is where the picture shows it
        self.assertIn("person #4 at pan +25 tilt +5", chart)
        self.assertIsNone(app.turn_to("picture #4"))
        self.assertIsNone(app.turn_to("left lamp"))
        text, view = app.carry_out("map", {})
        self.assertEqual(view.shape[1], 1200)
        self.assertGreater(view.mean(), 5)
        app.carry_out("see", {})
        app.carry_out("aim", dict(x=.5, y=.5))
        app.carry_out("aim", dict(x=1, y=.5))
        self.assertLess(np.abs(went[4]).max(), 2)
        self.assertGreater(went[5][0], 25)
        self.assertEqual(app.carry_out("look", dict(target="around"))[1].shape, (360, 1280, 3))
        app.history.append((self.now, "user", "关灯 走"))
        self.assertIn("Stay awake", app.carry_out("sleep", {}))
        app.history.append((self.now, "user", "去睡觉吧"))
        self.assertEqual(app.carry_out("sleep", {}), "Done.")
        self.assertIn("no single picture", app.carry_out("aim", dict(x=.1, y=.1))[0])

    def test_pictures_go_back_to_the_model_up_to_a_limit(self):
        from focus.duplex import PICTURES, Duplex
        line, sent = Duplex.__new__(Duplex), []
        line.act = lambda name, args: ("There.", np.zeros((720, 1280, 3), np.uint8))
        line.put = lambda **e: sent.append(e)
        line.lock, line.waiting, line.pictures, line.failed, line.called, line.complete = threading.Lock(), 0, 0, None, False, False
        for _ in range(PICTURES + 1):
            line.waiting += 1
            line.run(dict(name="see", arguments="{}", call_id="1"))
        outs = [e["item"]["output"] for e in sent if "item" in e]
        self.assertEqual([isinstance(o, list) for o in outs], [True] * PICTURES + [False])
        # Two calls in one turn: the next step waits for both answers and for the end of the turn.
        asks = lambda: sum(e["type"] == "response.create" for e in sent)
        line.waiting, line.called = 2, True
        line.run(dict(name="see", arguments="{}", call_id="1"))
        line.complete = True
        line.go_on()
        self.assertEqual(asks(), 0)
        line.run(dict(name="see", arguments="{}", call_id="2"))
        line.go_on()
        self.assertEqual(asks(), 1)

    def test_waking_centres_the_head_first(self):
        app, _ = self.app()
        app.brain.sleep(self.now)
        self.step(app, 12)
        self.assertGreater(self.studio.pose()[1], 20)
        self.studio.log.clear()
        app.brain.wake_up(self.now)
        self.step(app, 1.5)
        self.assertEqual([(m["direction"], m["angle"]) for m in self.moves()], [("left", 270)])
        self.step(app, 22)
        self.assertIsNone(app.homing_at)
        self.assertTrue(self.moves())                       # then it looks around
        self.assertLess(abs(self.studio.pose()[1]), 12)

    def blank_wall(self, side):
        app = self.asleep_studio()
        wall = slice(1200 + 420, None) if side > 0 else slice(None, 1200 - 420)     # from 42 degrees on
        self.studio.room.image[:, wall] = 150
        app.learn(96)
        self.assertTrue(app.ready)
        pans = [k.pose[0] * side for k in app.room.frames]
        self.assertGreater(max(pans), 24)
        self.assertLess(min(pans), -70)                 # the other side was still explored
        np.testing.assert_allclose(self.studio.pose(), [0, 0], atol=3)

    def test_a_blank_wall_on_the_left_ends_only_that_side(self):
        self.blank_wall(-1)

    def test_a_blank_wall_on_the_right_ends_only_that_side(self):
        self.blank_wall(1)

    def test_no_scan_during_a_call(self):
        app = self.asleep_studio(virtual_camera_enabled=True)
        status = app.status
        def later():
            if self.now > start + 10:
                self.studio.status = {}
            if self.now < start + 13.5:
                self.assertEqual(self.moves(), [])
            return status()
        start, app.status = self.now, later
        app.wake()
        self.assertTrue(app.ready)
        np.testing.assert_allclose(self.studio.pose(), [0, 0], atol=3)


class SwitchTake(_Simulated):
    """On and off are quick."""

    def off(self, app):
        app.events.put(("panel", ("power", "off"), self.now, 0))
        began = self.now
        app.tick()
        self.assertTrue(app.stopping.is_set())
        app.tuck_in()
        self.assertLess(self.now - began, 5)
        self.assertGreater(self.studio.pose(self.now + 2)[1], 25)

    def again(self, before):
        app = Alive(self.studio, watch_calls=False)
        app.quick, app.known, app.neck.end = True, before, before.neck.end.copy()
        app.people = before.people
        self.studio.log.clear()
        began = self.now
        app.wake()
        return app, self.now - began, [a for _, n, a in self.studio.log if n == "move_gimbal"]

    def test_off_in_the_middle_of_a_dance_then_on_again(self):
        app, _ = self.app()
        app.brain.play("dance", self.now)
        self.step(app, 1.5)
        self.off(app)
        app, took, moves = self.again(app)
        self.assertTrue(app.ready and app.room.tracked)
        self.assertLess(took, 8)
        self.assertEqual(len(moves), 1)             # only the head up
        self.step(app, 3)
        np.testing.assert_allclose(app.room.pose, self.studio.pose(), atol=3)

    def test_moved_while_off_it_starts_over(self):
        app, _ = self.app()
        self.off(app)
        app.room.frames = app.room.frames[:0]       # nothing it sees is what it knew
        app, _, moves = self.again(app)
        self.assertTrue(app.ready)
        self.assertIn(270, [m["angle"] for m in moves])

    def test_starts_without_a_scan_and_learns_the_sides_later(self):
        app, _ = self.app()
        app.quick, app.ready = True, False
        self.studio.log.clear()
        app.wake()
        self.assertEqual(sum(n == "move_gimbal" for _, n, _ in self.studio.log), 4)     # finding the middle, nothing else
        app.people.tracks.clear()
        for _ in range(4):
            app.brain.wander(self.now)
            self.step(app, 4)
        pans = [k.pose[0] for k in app.room.frames]
        self.assertLess(min(pans), -20)
        self.assertGreater(max(pans), 20)

    def test_off_while_it_finds_the_middle(self):
        app, _ = self.app()
        app.ready = False
        app.home(self.now)
        app.events.put(("panel", ("power", "off"), 0, 0))
        began = self.now
        with self.assertRaisesRegex(RuntimeError, "Stopped"):
            app.heed()
        self.assertLess(self.now - began, 5)
        self.assertGreater(self.studio.pose(self.now + 2)[1], 25)

    def test_no_button_gets_new_text_under_the_mouse(self):
        from focus.panel import PAGE
        page = PAGE.read_text()
        self.assertNotRegex(page[page.index("async function tick"):], r"\b(p|nap|power)\.textContent=")


class ButtonTake(_Simulated):
    def test_panel_dance_suspends_tracking_until_last_beat(self):
        app, _ = self.app()
        self.studio.log.clear()
        self.studio.ensure_manual = lambda: self.studio.command("set_control_mode", mode="manual")
        app.events.put(("panel", ("dance", None), self.now, 0))
        self.step(app, 20)
        commands = [(name, args) for _, name, args in self.studio.log
                    if name in ("move_gimbal", "set_ai_tracking")]
        tracking = [(i, args["enabled"]) for i, (name, args) in enumerate(commands)
                    if name == "set_ai_tracking"]
        self.assertEqual(tracking, [(0, False), (len(commands)-1, True)])
        moves = [when for when, name, _ in self.studio.log if name == "move_gimbal"]
        self.assertEqual(len(moves), 8)
        self.assertAlmostEqual(moves[-1] - moves[0], .568, places=3)

    def test_silent_and_wide_in_a_call(self):
        app, _ = self.app()
        app.mouth = type("Mouth", (), dict(silent=False, busy=False, speak=True, hush=lambda s: None,
                                           say=lambda s, *a, **k: self.fail("spoke in a call")))()
        app.brain.obey("zoom_in", None, self.now)
        self.step(app, 1.5)
        self.studio.deaf = 2
        self.studio.status = dict(virtual_camera_enabled=True)
        self.step(app, 1)
        self.assertEqual((app.gate, self.studio.zoom), ("meeting", 0))
        self.assertFalse(app.say("late remark"))
        self.assertFalse(app.think("late thought"))

    def test_a_mode_button_wakes_and_thaws(self):
        app, _ = self.app()
        for button in ("stop", "sleep"):
            app.events.put(("panel", (button, None), self.now, 0))
            self.step(app, .5)
            app.events.put(("panel", ("focus", None), self.now, 0))
            self.step(app, .5)
            self.assertEqual((app.brain.frozen, app.brain.asleep, app.brain.style), (False, False, "focus"))


class CharacterTake(_Simulated):
    def test_sounds_only_when_welcome(self):
        app, _ = self.app()
        app.mouth = type("Mouth", (), dict(silent=False, busy=False, speak=True, hush=lambda s: None, say=lambda s, *a, **k: False))()
        app.sounds, heard = Sounds("focus"), []
        app.sounds.play = lambda sound, gain, delay=0, motor=False: heard.append(gain)
        app.neck.on_move = app.hum
        app.events.put(("panel", ("nod", None), self.now, 0))
        self.step(app, 3)
        self.assertGreater(len(heard), len(CUES["yes"]))    # the notes and the motor
        app.events.put(("panel", ("character", "marin"), self.now, 0))
        self.step(app, .3)
        heard.clear()
        app.events.put(("panel", ("nod", None), self.now, 0))
        self.step(app, 3)
        self.assertEqual((heard, app.settings["character"]), ([], "marin"))
        app.sounds.character = "duck"
        self.studio.status = dict(virtual_camera_enabled=True)
        self.step(app, 1)
        heard.clear()
        app.cue("idea")
        app.hum(40, 1)
        self.assertEqual(heard, [])


class TellingApartTests(unittest.TestCase):
    def test_two_pictures(self):
        things = Things()
        halo = Thing("picture", np.array([-27., -3]), np.array([8., 10]), count=3, about="a woman with a yellow halo above lotus flowers")
        red = Thing("picture", np.array([5., -3]), np.array([8., 10]), count=3, about="a red round emblem")
        things.all = [red, halo]
        self.assertIs(things.find(f"picture #{halo.id}"), halo)
        self.assertIs(things.find("the picture of the woman"), halo)
        self.assertIs(things.find("lotus"), halo)
        self.assertIs(things.find("red emblem"), red)
        self.assertIs(things.find("picture"), red)      # nothing else to go by: the nearest
        self.assertIsNone(things.find("wall"))
        self.assertIsNone(things.find("picture #9999"))

    def test_describes_each_thing_once(self):
        things, asked = Things(), []
        things.describe = lambda crop, question: asked.append(crop.shape) or "red. "
        for _ in range(4):
            things.merge([("mug", .9, np.array([100, 100, 160, 180]))], np.zeros(2), FOCAL, 0.)
            things.study(np.zeros((1080, 1920, 3), np.uint8))
        self.assertEqual((len(asked), things.known[0].about), (1, "red"))
        self.assertGreater(asked[0][0], 240)            # cut from the sharp picture


class NeckTests(unittest.TestCase):
    """What the mirror showed: chains, creeps, dropped orders and a tilt that takes its time."""

    def setUp(self):
        self.orders = []
        studio = type("S", (), dict(call=lambda s, name, **a: self.orders.append(a)))()
        self.room = Map()
        self.room.tracked = True
        self.neck = Neck(studio, self.room)

    def test_chained_beats_overlap_and_notice_a_dropped_order(self):
        n = self.neck
        n.quick = True
        self.assertFalse(n.aim(np.array([16., 0]), 0.))
        self.assertLess(n.busy_until, .45)                      # before the head has got there
        self.room.pose = np.array([4., 0])
        self.assertFalse(n.aim(np.array([-16., 0]), n.busy_until))
        self.assertEqual((self.orders[1]["direction"], self.orders[1]["angle"]), ("left", round(32*GAIN, 1)))
        self.room.pose = np.array([16., 0])
        self.assertFalse(n.lost_order(n.began + .4))            # too early to tell
        self.assertTrue(n.aim(np.array([16., 0]), n.began + .8))    # never left, so that order was lost and it is there already
        self.assertEqual(len(self.orders), 2)

    def test_dance_crosses_the_full_horizontal_sweep_in_one_command(self):
        self.room.pose = np.array([-28., 0.])
        self.neck.quick = True
        self.neck.aim(np.array([28., 0.]), 0., dance=True, speed=81)
        self.assertEqual(self.orders[0]["angle"], round(56 * GAIN, 1))
        np.testing.assert_allclose(self.neck.end, [28., 0.])

    def test_a_diagonal_has_no_pause_in_the_middle(self):
        n = self.neck
        self.assertFalse(n.aim(np.array([20., -12]), 0.))
        self.assertLess(n.busy_until, travel_time(20, 0) + .25)     # not cut short, no pause either
        self.room.pose = np.array([18., 0])                         # nearly there
        self.assertFalse(n.aim(np.array([20., -12]), n.busy_until))
        self.assertEqual([o["direction"] for o in self.orders], ["right", "up"])
        self.assertFalse(n.early)                                   # the last one is checked against the room

    def test_one_refused_order_does_not_end_the_show(self):
        n, call = self.neck, self.neck.studio.call
        def no(name, **a):
            raise RuntimeError("Studio rejected move_gimbal")
        n.studio.call = no
        self.assertFalse(n.aim(np.array([20., 0]), 0.))
        n.studio.call = call
        self.assertFalse(n.aim(np.array([20., 0]), .3))
        self.assertFalse(n.aim(np.array([20., 0]), .6))
        self.assertEqual(len(self.orders), 1)

    def test_creeps_sideways_in_small_steps(self):
        self.neck.slow = True
        t = 0.
        while not self.neck.aim(np.array([9., 0]), t) and t < 5:
            t += .05
        self.assertGreater(len(self.orders), 4)
        self.assertLess(max(o["angle"] for o in self.orders), 2)

    def test_gives_up_on_a_dead_motor(self):
        n, dead, t = self.neck, [], 0.
        n.on_stuck = dead.append
        done = False
        while not done and t < 10:                              # tilt ordered, nothing moves
            t += .1
            n.arrived(t)
            done = n.aim(np.array([0., -9]), t)
        self.assertEqual((done, dead, len(self.orders)), (True, [1], 2))
        self.assertFalse(n.aim(np.array([20., -9]), t))         # sideways still works
        self.assertEqual(self.orders[-1]["direction"], "right")

    def test_waits_for_a_coasting_tilt(self):
        n = self.neck
        n.aim(np.array([0., 10]), 0.)
        for i in range(1, 16):                                  # slower than usual, still on its way after 1.4 s
            self.room.pose = np.array([0., min(10, .7*i)])
            n.arrived(i*.1)
            n.aim(np.array([0., 10]), i*.1)
        self.assertEqual(len(self.orders), 1)


class SoundTests(unittest.TestCase):
    def test_syllables_become_notes(self):
        t = np.arange(24000) / 24000
        low, high = (np.sin(2*np.pi*f*t) * (np.sin(2*np.pi*2.5*t) > 0) * .3 for f in (160, 360))   # two beats and a half a second
        beats = []
        for voice in (low, high):
            ear, pcm = Syllables(), (voice * 32767).astype(np.int16).tobytes()
            found = [b for i in range(0, len(pcm), 1000) for b in ear.feed(pcm[i:i+1000])]
            self.assertIn(len(found), (3, 4))
            beats.append(found[-1][1])
        self.assertLess(beats[0] + .4, beats[1])
        self.assertEqual(Syllables().feed(bytes(48000)), [])

    def test_rings_out_and_stops(self):
        self.assertTrue(set(GESTURES) <= set(MOVES) | {"inspect"} and set(GESTURES.values()) <= set(CUES))
        for who in ("focus", "duck"):
            s = Sounds(who)
            s.sound = lambda: None
            s.cue("idea")
            self.assertTrue(s.busy)
            self.assertGreater(np.abs(s.mix(48000)).max(), .05)
            s.mix(96000)
            self.assertEqual(s.ringing, [])
            s.cue("idea")
            s.stop()
            self.assertFalse(s.busy or s.mix(480).any())
            s.move(30, .6, 0)
            s.speak(bytes(960))                 # words, so no humming under them
            self.assertEqual(s.ringing, [])
        s.off = True
        s.cue("idea")
        self.assertEqual(s.ringing, [])


class LineTests(unittest.TestCase):
    def test_speaks_only_when_spoken_to(self):
        from focus.duplex import OWED, Duplex
        line = Duplex.__new__(Duplex)
        line.waiting, line.asked, line.said_at = 0, -99., 0.
        self.assertFalse(line.owed(100))
        line.asked = 100.
        self.assertTrue(line.owed(100 + OWED - 1))
        self.assertFalse(line.owed(100 + OWED + 1))
        line.said_at = 100 + OWED                       # a long answer may finish
        self.assertTrue(line.owed(100 + OWED + 1))
        self.assertFalse(line.owed(100 + OWED + 3))

    def test_asleep_hangs_up_even_without_sound(self):
        from focus.talk import Ears
        ears, closed = Ears(queue.Queue()), []
        class Line:
            duplex, active = True, 1e12
            send = finalize = keepalive = lambda self, *a, **k: None
            def close(self):
                closed.append(1)
                ears.quit.set()
        def connect(partial):
            threading.Timer(.3, ears.asleep.set).start()
            return Line()
        ears.converse = connect
        for i in range(12):
            ears.audio.put((i * .1, (np.sin(np.arange(1600) * .07) * (6000 if i > 8 else 0)).astype(np.int16).tobytes()))
        threading.Timer(5, ears.quit.set).start()
        ears.session()
        self.assertTrue(closed)
        self.assertTrue(ears.asleep.is_set())
        self.assertIsNone(ears.link)

    def test_a_new_key_opens_a_new_line(self):
        from focus import config
        from focus.talk import Ears
        ears, opened, closed = Ears(queue.Queue()), [], []
        class Line:
            duplex, active = True, 1e12
            finalize = keepalive = lambda self, *a, **k: None
            close = lambda self: closed.append(1)
            def send(self, *a, **k):
                if len(opened) == 1:
                    config.version += 1         # saved in Settings, in the middle of a talk
                else:
                    ears.quit.set()
        ears.converse = lambda partial: opened.append(1) or Line()
        for i in range(30):
            ears.audio.put((i * .1, (np.sin(np.arange(1600) * .07) * (6000 if i > 8 else 0)).astype(np.int16).tobytes()))
        threading.Timer(5, ears.quit.set).start()
        ears.session()
        self.assertEqual((len(opened), len(closed)), (2, 2))

    def test_mute_while_connecting_sends_nothing(self):
        from focus.talk import Ears
        ears = Ears(queue.Queue())
        sent = []
        class Line:
            duplex, active = True, 0
            send = lambda self, *a, **k: sent.append(a)
            close = lambda self: None
        def connect(partial):
            ears.enabled.clear()
            return Line()
        ears.converse = connect
        for i in range(30):
            ears.audio.put((i * .1, (np.sin(np.arange(1600) * .07) * (6000 if i > 8 else 0)).astype(np.int16).tobytes()))
        ears.session()
        self.assertFalse(ears.enabled.is_set())
        self.assertEqual(sent, [])


class MeetingTake(_Simulated):
    def test_a_small_nod_really_moves(self):
        app, _ = self.app()
        app.brain.next_whim = 1e9
        app.brain.play("nod", self.now)
        tilt = [r[2] for r in self.step(app, 6)]
        self.assertGreater(max(tilt), 4)
        self.assertLess(abs(tilt[-1]), 3)

    def test_meeting_hands_over_and_comes_back(self):
        app, walker = self.app()
        self.studio.status = dict(virtual_camera_enabled=True)
        self.step(app, 1)
        self.assertEqual((app.gate, self.studio.mode), ("meeting", "ai_tracking"))
        mark = len(self.studio.log)
        self.step(app, 5)
        self.assertEqual({n for _, n, _ in self.studio.log[mark:]}, {"get_device_status"})
        self.studio.status = {}
        self.step(app, 3)
        self.assertEqual(app.gate, "meeting")
        self.step(app, 3)
        self.assertEqual((app.gate, self.studio.mode), (None, "manual"))


class TakeoverTake(_Simulated):
    def test_a_hand_on_the_controls_wins(self):
        app, _ = self.app()
        self.studio.mode = "whiteboard"
        mark = len(self.studio.log)
        self.step(app, 8)
        self.assertEqual(app.gate, "taken over")
        self.assertNotIn("move_gimbal", [n for _, n, _ in self.studio.log[mark:]])


if __name__ == "__main__":
    unittest.main()
