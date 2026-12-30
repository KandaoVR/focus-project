"""Keys, the panel's settings, and a conversation with a pretend MiniMax, Kimi and Gemini."""
import base64
import json
import os
import queue
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from focus import config
from focus.brain import MOVES
from focus.chat import Chat, functions, spoken
from focus.gemini import Gemini, declared
from focus.sounds import Sounds
from focus.talk import Clips, Mouth, listener

TONE = (np.sin(np.arange(4800) * .1) * 9000).astype(np.int16).tobytes()


class Service(BaseHTTPRequestHandler):
    """Speaks just enough of the documented chat, speech and transcription APIs."""

    asked, replies, refuse = [], [], None

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.do_POST()

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path.endswith("/speech_to_text"):
            assert b"RIFF" in body and b"asr-1.0" in body
            out = dict(text="what am I holding")
        else:
            data = json.loads(body or b"{}")
            Service.asked.append((self.path, self.headers.get("Authorization"), data))
            if self.path.endswith("/t2a_v2"):
                out = dict(data=dict(audio=TONE.hex(), status=2), base_resp=dict(status_code=0))
            else:
                out = dict(choices=[dict(message=Service.replies.pop(0) if Service.replies else dict(role="assistant", content="Hi."))])
        code = Service.refuse[0] if Service.refuse else 200
        out = json.dumps(Service.refuse[1] if Service.refuse else out).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class _Own(unittest.TestCase):
    """Never the real keys, never the real file."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "deep" / "config.json"
        for p in (patch.object(config, "FILE", self.file), patch.dict(os.environ)):
            p.start()
            self.addCleanup(p.stop)
        for known in config.PROVIDERS.values():
            for name in known["env"]:
                os.environ.pop(name, None)
        os.environ.pop(config.SONIOX, None)
        Service.asked, Service.replies, Service.refuse = [], [], None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://localhost:{self.server.server_port}/v1"

    def until(self, true, seconds=6):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not true():
            time.sleep(.02)
        self.assertTrue(true())


class KeyTests(_Own):
    def test_saved_privately_and_never_shown(self):
        self.assertIsNone(config.current())
        before = config.version
        self.assertIn("ready", config.save(dict(provider="kimi", key="secret-1", base=self.base, soniox="secret-2")))
        self.assertGreater(config.version, before)
        if sys.platform != "win32":
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        s = config.current()
        self.assertEqual((s["name"], s["key"], s["model"], config.soniox()), ("kimi", "secret-1", "kimi-k3.2-flash", "secret-2"))
        self.assertNotIn("secret", json.dumps(config.public()))
        config.save(dict(provider="kimi", model="another"))         # an empty key field keeps the key
        self.assertEqual((config.key("kimi"), config.current()["model"]), ("secret-1", "another"))

    def test_environment_and_choice(self):
        os.environ.update(OPENAI_API_KEY="a", GEMINI_API_KEY="b")
        self.assertEqual(config.current()["name"], "openai")
        config.store(dict(provider="gemini"))
        self.assertEqual((config.current()["name"], config.key("gemini")), ("gemini", "b"))

    def test_refusals_save_nothing(self):
        Service.refuse = 402, dict(error=dict(message="insufficient balance (1008)"))
        for form, words in ((dict(provider="minimax", key="k", base=self.base), "insufficient balance"), (dict(provider="kimi"), "missing"),
                            (dict(provider="nobody", key="k"), "not right"), (dict(provider="other", base="http://example.com/v1", model="m"), "https"),
                            (dict(provider="openai", key="k", base="https://example.com"), "Other"), (dict(provider="kimi", key="k\nX: y"), "not right")):
            with self.assertRaisesRegex(ValueError, words):
                config.save(form)
        self.assertFalse(self.file.exists())

    def test_a_saved_key_does_not_travel_to_a_new_address(self):
        config.store(dict(provider="kimi", services=dict(kimi=dict(key="k"))))
        with self.assertRaisesRegex(ValueError, "Paste the key again"):
            config.save(dict(provider="kimi", base=self.base))
        self.assertEqual(Service.asked, [])

    def test_panel(self):
        from focus.panel import serve
        stage = SimpleNamespace(app=None, on=threading.Event(), state=dict)
        url = serve(stage, port=0)
        def ask(data=None, **headers):
            request = urllib.request.Request(url + "/config", data and json.dumps(data).encode(), headers)
            try:
                with urllib.request.urlopen(request) as r:
                    return r.status, json.load(r)
            except urllib.error.HTTPError as error:
                return error.code, json.load(error)
        self.assertFalse(ask()[1]["ready"])
        self.assertEqual(ask(dict(provider="other", key="topsecret", base=self.base, model="m"), Origin="http://evil.example")[0], 403)
        self.assertEqual(ask(dict(provider="other", model="m"))[0], 400)
        self.assertEqual(ask(dict(provider="other", key="topsecret", base=self.base, model="m"))[0], 200)
        code, seen = ask()
        self.assertTrue(seen["ready"])
        self.assertNotIn("topsecret", json.dumps(seen))


class OneCopyTests(_Own):
    def test_a_second_start_shows_the_first(self):
        from focus.panel import only
        port = self.server.server_port          # held by some other program, so the first copy takes a later one
        shown = []
        first, second = (SimpleNamespace(app=None, on=threading.Event(), show=lambda: shown.append(1),
                                         state=lambda: dict(boot="1", power="off")) for _ in range(2))
        url = only(first, port)
        self.assertNotEqual(url, f"http://localhost:{port}")
        with patch("builtins.print"):
            self.assertIsNone(only(second, port))
        self.assertEqual(shown, [1])


class TurnTests(_Own):
    def line(self, kind=Chat, act=lambda name, args: ("There.", np.zeros((720, 1280, 3), np.uint8)), listen=None):
        self.events, self.out = queue.Queue(), []
        self.mouth = Mouth(queue.Queue(), [])
        self.mouth.voiced = lambda data: self.out.append(data) or data
        speaker = SimpleNamespace(start=lambda: None, write=lambda data: None, stop=lambda: None, close=lambda: None)
        p = patch("focus.duplex.speaker", return_value=speaker)
        p.start()
        self.addCleanup(p.stop)
        line = kind(self.events, lambda text: None, self.mouth, act, "[Facts]", MOVES, [("user", "hello"), ("assistant", "hi")], "Notes. [Facts]", listen)
        self.addCleanup(line.close)
        return line

    def seen(self):
        found = {}
        while not self.events.empty():
            kind, value, *_ = self.events.get()
            found.setdefault(kind, []).append(value)
        return found

    def test_minimax_hears_looks_and_answers(self):
        config.store(dict(provider="minimax", services=dict(minimax=dict(key="k", base=self.base))))
        call = dict(role="assistant", content="", reasoning_content="hm", tool_calls=[dict(id="1", type="function", function=dict(name="see", arguments="{}"))])
        Service.replies = [call, dict(role="assistant", content="<think>red?</think>A **red** ball.")]
        line = self.line(listen=listener)
        for _ in range(12):
            line.send(bytes(3200))
        line.finalize(10., 11.)
        self.until(lambda: self.out and not line.said)
        got = self.seen()
        self.assertEqual((got["chat"], got["said"]), (["what am I holding"], ["A red ball."]))
        self.assertEqual(b"".join(self.out), TONE)
        first, second, voice = Service.asked
        self.assertEqual(first[1], "Bearer k")
        self.assertEqual(first[2]["thinking"], dict(type="disabled"))
        self.assertEqual([m["content"] for m in first[2]["messages"][1:]], ["hello", "hi", "what am I holding"])
        self.assertIn(call, second[2]["messages"])                  # its own thoughts go back unchanged
        *_, tool, look = second[2]["messages"]
        self.assertEqual((tool["role"], tool["tool_call_id"], look["role"]), ("tool", "1", "user"))
        self.assertTrue(look["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,/9j/"))
        self.assertEqual(voice[2]["audio_setting"], dict(sample_rate=24000, format="pcm", channel=1))

    def test_stays_quiet_when_it_was_not_meant_or_hushed(self):
        config.store(dict(provider="kimi", services=dict(kimi=dict(key="k", base=self.base))))
        with patch("focus.chat.from_computer", return_value=TONE) as voice:
            line = self.line()
            Service.replies = [dict(role="assistant", content="SILENT.")]
            line.jobs.put(("heard", "talking to somebody else", 0, 1))
            self.until(lambda: Service.asked and not line.waiting and line.jobs.empty())
            voice.assert_not_called()
            line.remark("you got curious")
            self.until(lambda: self.out)
            self.assertEqual(Service.asked[-1][2]["messages"][-1]["content"], "[you got curious]")
            self.assertEqual(Service.asked[-1][2]["reasoning_effort"], "low")
            self.assertNotIn("temperature", Service.asked[-1][2])    # Kimi refuses any but its own
            voice.reset_mock()
            with patch("focus.chat.complete", side_effect=lambda *a, **k: self.mouth.hush() or dict(content="Too late.")):
                line.remark("hush")
                self.until(lambda: not self.mouth.generation == 0 and not line.waiting)
            voice.assert_not_called()

    def test_an_empty_account_is_said_and_the_line_lives(self):
        config.store(dict(provider="kimi", services=dict(kimi=dict(key="k", base=self.base))))
        line = self.line()
        Service.refuse = 402, dict(error=dict(message="insufficient balance"))
        line.remark("hello")
        self.until(lambda: not self.events.empty())
        self.assertIn("Kimi: 402 insufficient balance", self.seen()["error"][0])
        self.assertIsNone(line.failed)

    def test_the_mouth_uses_the_same_line(self):
        config.store(dict(provider="kimi", services=dict(kimi=dict(key="k", base=self.base))))
        noted = []
        self.mouth = Mouth(queue.Queue(), [])
        self.mouth.open_line = lambda: SimpleNamespace(remark=noted.append, pump=lambda: None, close=lambda: None, failed=None)
        self.mouth.start()
        self.mouth.say("say hi")
        self.until(lambda: noted)
        self.mouth.quit.set()
        self.assertEqual(noted, ["say hi"])

    def test_clips_cut_out_the_utterance(self):
        got, events = [], queue.Queue()
        clips = Clips(events, None, lambda pcm: got.append(len(pcm)) or "words")
        for _ in range(50):
            clips.send(bytes(3200))
        clips.finalize(3., 4.)
        self.assertEqual(events.get(timeout=2), ("heard", "words", 3., 4.))
        self.assertEqual(got, [11 * 3200])
        clips.close()
        with self.assertRaisesRegex(ConnectionError, "Soniox"):
            listener(events, None)

    def test_small_things(self):
        self.assertEqual([spoken(t) for t in ("SILENT", "[silent]", "<think>x", None, "Hi *you*")], ["", "", "", "", "Hi you"])
        self.assertEqual(Sounds().character, "marin")
        self.assertNotIn("web_search", [f["function"]["name"] for f in functions(MOVES)])
        self.assertTrue(all("properties" not in d or d["properties"] for d in declared(MOVES)[0]["functionDeclarations"]))

    def test_gemini(self):
        from websockets.sync.server import serve
        got, picture_first = [], []
        def talk(ws):
            got.append(json.loads(ws.recv()))
            ws.send(json.dumps(dict(setupComplete={})).encode())            # it answers in binary frames
            self.assertIn("audio", json.loads(ws.recv())["realtimeInput"])
            ws.send(json.dumps(dict(serverContent=dict(inputTranscription=dict(text="what is this")))))
            ws.send(json.dumps(dict(toolCall=dict(functionCalls=[dict(id="7", name="see", args={})]))))
            for message in ws:
                m = json.loads(message)
                if "toolResponse" in m or "video" in m.get("realtimeInput", {}):
                    picture_first.append(m)
                if "toolResponse" in m:
                    ws.send(json.dumps(dict(serverContent=dict(outputTranscription=dict(text="A lamp."), modelTurn=dict(
                        parts=[dict(inlineData=dict(mimeType="audio/pcm;rate=24000", data=base64.b64encode(TONE).decode()))])))))
        server = serve(talk, "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        config.store(dict(provider="gemini", services=dict(gemini=dict(key="k"))))
        with patch("focus.gemini.LIVE", f"ws://127.0.0.1:{server.socket.getsockname()[1]}/?key="):
            line = self.line(Gemini)
            line.send(bytes(3200))
            self.until(lambda: self.out and not line.said)
        seen = self.seen()
        self.assertEqual((seen["chat"], seen["said"]), (["what is this"], ["A lamp."]))
        self.assertEqual(got[0]["setup"]["model"], "models/gemini-live-1")
        self.assertIn("video", picture_first[0]["realtimeInput"])
        self.assertEqual(picture_first[1]["toolResponse"]["functionResponses"][0]["id"], "7")


if __name__ == "__main__":
    unittest.main()
