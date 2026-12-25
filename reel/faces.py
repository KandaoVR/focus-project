"""Draw the app's own face, frame by frame, as a texture. Needs Google Chrome.   python faces.py OUT_DIR"""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import subprocess
import sys
import tempfile

from beats import FACE, FRAMES

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
page = """<!doctype html><canvas id=c style="width:640px;height:460px"></canvas><script type=module>
let tick; window.requestAnimationFrame = f => { tick = f }
let seed = 5; Math.random = () => (seed = seed * 16807 % 2147483647) / 2147483647
const {Face} = await import('/face.js'), beats = BEATS, c = document.getElementById('c'), f = new Face(c)
f.set('asleep'); f.now = {...f.goal}; f.blink = 0
for (let n = 1; n <= FRAMES; n++) {
  const [, feel, x, y] = beats.filter(b => b[0] <= n).at(-1)
  f.set(feel); f.look = [x, y]; f.talk = false
  for (let i = 0; i < 2; i++) f.step(1 / 48)
  const flat = document.createElement('canvas'); flat.width = c.width; flat.height = c.height
  const g = flat.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height); g.drawImage(c, 0, 0)
  await fetch('/' + n, {method: 'POST', body: await new Promise(r => flat.toBlob(r))})
}
await fetch('/done', {method: 'POST'})
</script>""".replace("BEATS", json.dumps(FACE)).replace("FRAMES", str(FRAMES))
done = False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        js = self.path == "/face.js"
        body = (Path(__file__).parents[1] / "focus/face.js").read_bytes() if js else page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript" if js else "text/html")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global done
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/done":
            done = True
        else:
            (out / f"face_{int(self.path[1:]):04d}.png").write_bytes(body)
        self.send_response(200)
        self.end_headers()


server = HTTPServer(("127.0.0.1", 0), Handler)
server.timeout = 20
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
    chrome = subprocess.Popen([CHROME, "--headless=new", f"--user-data-dir={profile}", "--force-device-scale-factor=1",
                               f"http://127.0.0.1:{server.server_port}/"], stderr=subprocess.DEVNULL)
    while not done:
        server.handle_request()
    chrome.terminate()
    chrome.wait()
print(len(list(out.glob("face_*.png"))), "faces")
