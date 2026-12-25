"""Project Focus rehearsal controls."""
import argparse
from contextlib import nullcontext
import time

from .act import Rig, perform
from .caught import Caught
from .faces import Faces, PROFILE, setup
from .live import Follow
from .studio import MEETING, Studio
from .voice import listen, speak, spoken_cue


def meeting():
    MEETING.parent.mkdir(mode=0o700, exist_ok=True)
    MEETING.touch()
    print("Meeting mode on. Run resume after your call.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="preview", choices=[
        "preview", "models", "follow", "caught", "status", "peek", "enroll", "forget", "meeting", "resume"])
    parser.add_argument("--cue", action="store_true", help="play a local spoken head-turn cue for caught")
    parser.add_argument("--voice", action="store_true", help="one 3-second Soniox cue")
    parser.add_argument("--speak", action="store_true", help="one generated excuse via macOS say")
    parser.add_argument("--owner", action="store_true", help="require local owner match")
    parser.add_argument("--playful", action="store_true", help="vary the peek")
    parser.add_argument("--left", action="store_true", help="mirror the peek")
    args = parser.parse_args()
    cmd = args.command
    if args.cue and cmd != "caught":
        parser.error("--cue requires caught")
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
    if cmd == "status":
        with Studio() as studio:
            status = studio.call("get_device_status")
            print(studio.info["serverInfo"])
            for key in ("device_connected", "current_mode", "privacy_mode_active",
                        "preview_enabled", "is_recording", "virtual_camera_enabled"):
                print(key, status.get(key))
            print("meeting_lock", MEETING.exists())
        return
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
        owner = Faces() if args.owner else None
        if owner and cmd != "caught":
            side = owner.owner_side(studio)
            if side is None:
                print("No single owner match")
                return
        if cmd == "caught":
            actor = Caught(studio)
            with spoken_cue(studio.guard) if args.cue else nullcontext():
                actor.rehearse(side, owner)
        elif cmd == "follow":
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
