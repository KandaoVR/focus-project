"""Project Focus rehearsal controls."""
import argparse
import time

from .act import Rig, perform
from .faces import Faces, PROFILE, setup
from .live import Follow
from .studio import MEETING, Studio
from .voice import listen, speak


def meeting():
    MEETING.parent.mkdir(mode=0o700, exist_ok=True)
    MEETING.touch()
    print("Meeting mode on. Run resume after your call.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="preview", choices=[
        "preview", "models", "follow", "peek", "enroll", "forget", "meeting", "resume"])
    parser.add_argument("--voice", action="store_true", help="one 3-second Soniox cue")
    parser.add_argument("--speak", action="store_true", help="one generated excuse via macOS say")
    parser.add_argument("--owner", action="store_true", help="require local owner match")
    parser.add_argument("--playful", action="store_true", help="vary the peek")
    parser.add_argument("--left", action="store_true", help="mirror the peek")
    args = parser.parse_args()
    cmd = args.command
    if cmd == "meeting":
        return meeting()
    if cmd == "resume":
        MEETING.unlink(missing_ok=True)
        print("Meeting mode off. Idle.")
        return
    if cmd == "models":
        return setup()
    if cmd == "forget":
        PROFILE.unlink(missing_ok=True)
        return
    side = -1 if args.left else 1
    if cmd == "preview":
        return perform(None, side, args.playful)
    if MEETING.exists():
        print("Meeting mode · idle")
        return
    if args.owner and not PROFILE.is_file():
        parser.error("Run enroll before --owner")
    with Studio() as studio, studio.take():
        if cmd == "enroll":
            return Faces().enroll(studio)
        if args.voice:
            cue = listen(studio.guard)
            if cue == "meeting":
                return meeting()
            if cue != "peek":
                print("No cue recognized")
                return
        if args.owner:
            side = Faces().owner_side(studio)
            if side is None:
                print("No single owner match")
                return
        if cmd == "follow":
            Follow(studio).rehearse()
        else:
            time.sleep(.5)
            rig = Rig(studio)
            rig.scan()
            perform(rig, side, args.playful)
        if args.speak:
            speak(studio.guard)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted")
    except (TimeoutError, RuntimeError) as error:
        raise SystemExit(str(error))
