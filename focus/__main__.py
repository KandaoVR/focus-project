"""Project Focus rehearsal controls."""
import argparse
from contextlib import nullcontext
import time

from .act import Rig, perform
from .actions import ACTIONS, choose, describe
from .caught import Caught
from .director import direct, remember
from .faces import Faces, PROFILE, setup
from .live import Follow
from .studio import MEETING, Studio, check
from .voice import listen, speak, spoken_cue


def meeting():
    MEETING.parent.mkdir(mode=0o700, exist_ok=True)
    MEETING.touch()
    print("Meeting mode on. Run resume after your call.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="preview", choices=[
        "preview", "actions", "trick", "models", "follow", "caught", "status", "peek", "enroll", "forget", "meeting", "resume"])
    parser.add_argument("--cue", action="store_true", help="play a local spoken head-turn cue for caught")
    parser.add_argument("--voice", action="store_true", help="one 3-second Soniox cue")
    parser.add_argument("--speak", action="store_true", help="one generated excuse via macOS say")
    parser.add_argument("--owner", action="store_true", help="require local owner match")
    variation = parser.add_mutually_exclusive_group()
    variation.add_argument("--agent", choices=("local", "pi"), help="plan a reaction in advance")
    variation.add_argument("--action", choices=ACTIONS, help="choose a named reaction")
    variation.add_argument("--playful", action="store_true", help="vary the peek or pick a mischievous reaction")
    parser.add_argument("--left", action="store_true", help="mirror the peek")
    args = parser.parse_args()
    cmd = args.command
    if args.agent and cmd not in {"caught", "trick", "preview"}:
        parser.error("--agent requires caught, trick or preview")
    if args.action and cmd not in {"caught", "trick", "preview"}:
        parser.error("--action requires caught, trick or preview")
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
    if cmd == "actions":
        for name in ACTIONS:
            describe(name, side)
        return
    if args.agent and MEETING.exists():
        print("Meeting mode · idle")
        return
    if cmd == "preview" and args.agent:
        return describe(direct(args.agent, "caught"), side)
    if cmd == "preview" and args.action:
        return describe(args.action, side)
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
    if args.agent:
        # Leave Studio in its original mode throughout any network wait.
        with Studio() as probe:
            check(probe.call("get_device_status"))
        reaction = direct(args.agent, cmd)
        print(f"{args.agent} selected {reaction}", flush=True)
    else:
        reaction = choose(args.action, args.playful) if cmd in {"caught", "trick"} else None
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
        if owner and cmd not in {"caught", "trick"}:
            side = owner.owner_side(studio)
            if side is None:
                print("No single owner match")
                return
        if cmd in {"caught", "trick"}:
            actor = Caught(studio)
            with spoken_cue(studio.guard) if args.cue else nullcontext():
                actor.rehearse(side, owner, reaction, immediate=cmd == "trick")
            if args.agent:
                remember(reaction)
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
