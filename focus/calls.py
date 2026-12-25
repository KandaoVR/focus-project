"""Is another app listening to a microphone? That is what a call looks like on macOS 14.2+.

CoreAudio reports which process has audio input open. No audio is read and no
permission is needed. A false positive only makes Focus behave, so the test is broad.
"""
import ctypes as C
import ctypes.util
import os

IGNORE = ("com.kandao.", "com.obsproject.", "com.tencent.inputmethod.")
APPLE_CALLS = ("com.apple.FaceTime", "com.apple.avconferenced", "com.apple.WebKit", "com.apple.Safari")


def is_call(bundle, pid, me=None):
    if pid == (os.getpid() if me is None else me) or not bundle:
        return False
    if bundle.startswith("com.apple."):
        return bundle.startswith(APPLE_CALLS)
    return not bundle.startswith(IGNORE)


class _Address(C.Structure):
    _fields_ = [("selector", C.c_uint32), ("scope", C.c_uint32), ("element", C.c_uint32)]


class Calls:
    def __init__(self):
        self.audio = C.CDLL(ctypes.util.find_library("CoreAudio"))
        self.cf = C.CDLL(ctypes.util.find_library("CoreFoundation"))
        self.cf.CFStringGetCString.argtypes = [C.c_void_p, C.c_char_p, C.c_long, C.c_uint32]
        self.cf.CFRelease.argtypes = [C.c_void_p]

    def get(self, obj, selector, size=None):
        a = _Address(int.from_bytes(selector, "big"), int.from_bytes(b"glob", "big"), 0)
        n = C.c_uint32(size or 0)
        if size is None and self.audio.AudioObjectGetPropertyDataSize(
                C.c_uint32(obj), C.byref(a), 0, None, C.byref(n)):
            return b""
        buffer = C.create_string_buffer(max(n.value, 1))
        failed = self.audio.AudioObjectGetPropertyData(
            C.c_uint32(obj), C.byref(a), 0, None, C.byref(n), buffer)
        return b"" if failed else buffer.raw[:n.value]

    def listening(self):
        """(bundle id, pid) of every process with an open microphone."""
        ids = self.get(1, b"prs#")
        found = []
        for i in range(0, len(ids), 4):
            obj = int.from_bytes(ids[i:i+4], "little")
            if not any(self.get(obj, b"piri", 4)):
                continue
            pid = int.from_bytes(self.get(obj, b"ppid", 4), "little")
            ref = int.from_bytes(self.get(obj, b"pbid", 8), "little")
            text = C.create_string_buffer(256)
            if ref:
                self.cf.CFStringGetCString(ref, text, 256, 0x08000100)
                self.cf.CFRelease(ref)
            found.append((text.value.decode(errors="replace"), pid))
        return found

    def active(self):
        return next((b for b, pid in self.listening() if is_call(b, pid)), None)


if __name__ == "__main__":
    calls = Calls()
    print("listening:", calls.listening())
    print("call:", calls.active())
