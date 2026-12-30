"""Whose brain and voice it uses, and the keys for them. Kept in .local on this computer, never in Git."""
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from urllib.parse import urlparse

from .faces import LOCAL

FILE = LOCAL / "config.json"
# live: one line that hears and talks. The others listen, think and speak in turn (chat.py).
PROVIDERS = {
    "openai": dict(label="OpenAI", env=("OPENAI_API_KEY", "OPENAI_API_KEY_9061"), live=True, base="https://api.openai.com/v1", model="gpt-6-luna",
                   page="https://platform.openai.com/api-keys", note="Live voice, sees, searches the web"),
    "gemini": dict(label="Gemini", env=("GEMINI_API_KEY",), live=True, base="https://generativelanguage.googleapis.com/v1beta", model="gemini-live-1",
                   page="https://aistudio.google.com/apikey", note="Live voice, sees, searches the web"),
    "minimax": dict(label="MiniMax", env=("MINIMAX_API_KEY",), base="https://api.minimax.io/v1", model="MiniMax-M3",
                    extra=dict(thinking=dict(type="disabled")),
                    page="https://platform.minimax.io", note="Takes turns, sees, MiniMax voice"),
    "kimi": dict(label="Kimi", env=("MOONSHOT_API_KEY", "KIMI_API_KEY"), base="https://api.moonshot.ai/v1", model="kimi-k3.2-flash",
                 extra=dict(reasoning_effort="low"),
                 page="https://platform.kimi.ai", note="Takes turns, sees, this computer's voice"),
    "other": dict(label="Other", env=(), base="", model="", page="", note="Any OpenAI-compatible chat service or local model"),
}
SONIOX = "SONIOX_API_KEY"
version = 0                     # goes up with every change, so open lines know they are out of date
_lock = threading.Lock()


def load():
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def store(data):
    global version
    with _lock:
        FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        draft = FILE.with_suffix(".new")
        draft.unlink(missing_ok=True)
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        draft.replace(FILE)
        version += 1


def service(name, data=None):
    """Everything needed to call one provider. What was typed in the panel wins over the environment."""
    data = load() if data is None else data
    known, mine = PROVIDERS[name], (data.get("services") or {}).get(name, {})
    env = next((os.environ[k] for k in known["env"] if os.getenv(k)), "")
    return dict(name=name, label=known["label"], live=known.get("live", False), extra=known.get("extra", {}),
                key=mine.get("key") or env, base=(mine.get("base") or known["base"]).rstrip("/"), model=mine.get("model") or known["model"])


def usable(s):
    return bool(s["base"] and s["model"] and (s["key"] or s["name"] == "other"))     # a local model may need no key


def current():
    """The chosen provider, or the first one with a key, or None."""
    data = load()
    if data.get("provider") in PROVIDERS:
        s = service(data["provider"], data)
        return s if usable(s) else None
    return next((s for s in (service(name, data) for name in PROVIDERS) if s["name"] != "other" and usable(s)), None)


def key(name):
    return service(name)["key"]


def soniox():
    return load().get("soniox") or os.getenv(SONIOX, "")


def public():
    """For the panel. It learns that a key is there, never the key."""
    data, now = load(), current()
    return dict(provider=now["name"] if now else data.get("provider"), ready=bool(now), soniox=bool(soniox()), windows=sys.platform == "win32",
                services=[dict(id=name, label=known["label"], note=known["note"], page=known["page"], live=known.get("live", False), saved=bool(s["key"]),
                               base=s["base"], model=s["model"])
                          for name, known in PROVIDERS.items() for s in [service(name, data)]])


def post(url, body, key="", timeout=30):
    """JSON in, JSON out. A refusal becomes a readable error, without the key in it."""
    request = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    if key:
        request.add_unredirected_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise Refused(error.code, error.read(2000).decode(errors="replace")) from None


class Refused(RuntimeError):
    def __init__(self, code, body):
        try:
            detail = json.loads(body)
            detail = detail[0] if isinstance(detail, list) else detail
            detail = detail.get("error", detail)
            detail = detail.get("message", detail) if isinstance(detail, dict) else detail
        except (ValueError, AttributeError, IndexError):
            detail = ""
        self.code = code
        super().__init__(f"{code} {str(detail)[:140]}".strip())


def check(s):
    """One tiny request, so a wrong key or an empty account shows here and not in the middle of a talk."""
    if s["name"] == "openai":
        post(s["base"] + "/models", None, s["key"], 12)
    elif s["name"] == "gemini":
        request = urllib.request.Request(s["base"] + "/models?pageSize=1", headers={"x-goog-api-key": s["key"]})
        try:
            urllib.request.urlopen(request, timeout=12).close()
        except urllib.error.HTTPError as error:
            raise Refused(error.code, error.read(2000).decode(errors="replace")) from None
    else:
        nod = dict(type="function", function=dict(name="nod", description="Nod", parameters=dict(type="object", properties={})))
        post(s["base"] + "/chat/completions", dict(model=s["model"], messages=[dict(role="user", content="Say hi")], tools=[nod],
                                                   max_completion_tokens=200, **s["extra"]), s["key"], 25)     # without tools it could not move


def save(form):
    """From the panel. Returns what to tell the person. Raises ValueError when nothing was saved."""
    name = form.get("provider")
    fields = {k: form.get(k) or "" for k in ("key", "base", "model", "soniox")}
    if name not in PROVIDERS or any(not isinstance(v, str) or len(v) > 400 or not v.isprintable() or not v.isascii() for v in fields.values()):
        raise ValueError("Something in the form is not right.")
    fields = {k: v.strip() for k, v in fields.items()}
    data = load()
    old = service(name, data)
    mine = dict((data.get("services") or {}).get(name, {}))
    if fields["base"]:
        url = urlparse(fields["base"])
        if not url.hostname or url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}):
            raise ValueError("The address must start with https://, or http://localhost for a model on this computer.")
        if name in {"openai", "gemini"} and fields["base"].rstrip("/") != old["base"]:
            raise ValueError("Use Other for a different address.")
        if fields["base"].rstrip("/") != old["base"] and not fields["key"] and old["key"]:
            raise ValueError("Paste the key again for a new address.")     # a saved key only goes where it was meant to
    mine |= {k: fields[k] for k in ("key", "base", "model") if fields[k]}
    mine = {k: v for k, v in mine.items() if k == "key" or v.rstrip("/") != PROVIDERS[name][k]}
    data = data | dict(provider=name, services=(data.get("services") or {}) | {name: mine})
    if fields["soniox"]:
        data["soniox"] = fields["soniox"]
    s = service(name, data)
    if not usable(s):
        raise ValueError("A key is missing." if not s["key"] and name != "other" else "Address and model are missing.")
    told = f"{s['label']} is ready."
    try:
        check(s)
    except Refused as error:
        raise ValueError(f"{s['label']} said no: {error}") from None
    except Exception as error:
        told = f"Saved, but {s['label']} could not be reached ({type(error).__name__})."
    store(data)
    return told
