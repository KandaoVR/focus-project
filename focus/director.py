"""Pick a rehearsed reaction before taking control of the camera."""
import json
import os
from pathlib import Path
import subprocess
import time

from . import config
from .actions import ACTIONS, DEFAULT

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / ".local" / "gestures.json"
ARC = (DEFAULT, "busy", "who-me", "dare", "classic")


def history():
    try:
        if time.time() - HISTORY.stat().st_mtime > 1200:
            return []
        names = json.loads(HISTORY.read_text())
        if isinstance(names, list):
            return [n for n in names[-3:] if isinstance(n, str) and n in ACTIONS]
    except (OSError, ValueError):
        pass
    return []


def remember(action):
    if action not in ACTIONS:
        raise ValueError("Unknown gesture")
    HISTORY.parent.mkdir(mode=0o700, exist_ok=True)
    HISTORY.write_text(json.dumps([*history()[-2:], action]))


def direct(mode, event):
    recent = history()
    if mode == "local":
        index = ARC.index(recent[-1]) + 1 if recent and recent[-1] in ARC else 0
        return ARC[index % len(ARC)]
    if mode != "pi" or event not in {"caught", "trick"}:
        raise ValueError("Unknown director or event")
    key = config.key("openai")
    if not key:
        raise RuntimeError("Pi requires an OpenAI key. Export OPENAI_API_KEY or add it in Settings.")
    allowed = [name for name in ACTIONS if name not in recent[-2:]]
    payload = dict(event=event, recent=recent, allowed=allowed)
    try:
        result = subprocess.run(
            ["node", str(ROOT / "agent" / "choose.mjs")],
            input=json.dumps(payload), text=True, capture_output=True, timeout=10,
            env={"PATH": os.environ["PATH"], "OPENAI_API_KEY": key},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Pi unavailable or timed out. Try --agent local.") from exc
    action = result.stdout.strip()
    if result.returncode or action not in allowed:
        raise RuntimeError("Pi returned no valid choice. Check npm ci in agent/ or use --agent local.")
    return action
