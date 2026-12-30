"""Project Focus in its own window, the same on Mac and Windows."""
import multiprocessing
import os
import signal
import sys
import threading
from pathlib import Path
from types import SimpleNamespace


def main():
    from focus.alive import Stage, run_stage
    from focus.panel import only

    stage = Stage()
    stage.on.clear()                # the camera waits for Turn on
    url = stage.url = only(stage)
    if not url:
        return
    print("Panel ·", url, flush=True)
    # voice and speak follow the key in Settings
    opts = SimpleNamespace(no_panel=False, seconds=None, voice=None, speak=None, mischief=.6, reel=False, reach=75)
    signal.signal(signal.SIGTERM, stage.leave)
    signal.signal(signal.SIGINT, stage.leave)
    try:
        import webview
    except ImportError:             # without the window extra, the browser does
        import webbrowser
        webbrowser.open(url)
        return run_stage(opts, stage)

    worker = threading.Thread(target=run_stage, args=(opts, stage))
    height = max(580, min(870, webview.screens[0].height - 90))     # all buttons without scrolling, if the screen has room
    window = webview.create_window("Project Focus", url, width=1280, height=height,
                                   min_size=(800, 580), background_color="#102426")

    def enable_fullscreen():
        window.evaluate_js("""
            const link = document.querySelector('#face a');
            if (link) link.onclick = e => {
                e.preventDefault();
                document.querySelector('#f').requestFullscreen();
            };
        """)

    def show():
        window.restore()
        window.show()

    def follow():
        worker.join()               # Ctrl-C ends the show, so the window goes too
        if webview.windows:
            window.destroy()

    if sys.platform == "win32":     # elsewhere the link opens the face in the browser
        window.events.loaded += enable_fullscreen
    window.events.closed += stage.leave
    stage.show = show
    if sys.platform == "darwin":
        from webview.platforms.cocoa import BrowserView
        # A click on a window in the background would only bring it forward, and Turn on would seem dead.
        BrowserView.WebKitHost.acceptsFirstMouse_ = lambda self, event: True
    worker.start()
    threading.Thread(target=follow, daemon=True).start()
    try:
        webview.start(gui="edgechromium" if sys.platform == "win32" else None)
    finally:
        stage.leave()
        worker.join()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if getattr(sys, "frozen", False):
        # Models and feedback must survive the one-file bundle's extraction directory.
        app_dir = Path(sys.executable).parent
        data_dir = Path(os.environ["LOCALAPPDATA"]) / "Project Focus"
        data_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("FOCUS_DATA_DIR", str(data_dir))
        os.environ.setdefault("FOCUS_SERVER", str(app_dir / "FocusStudio" / "focusstudio-mcp-server.exe"))
        sys.stdout = sys.stderr = open(data_dir / "desktop.log", "w", encoding="utf-8", buffering=1)
        from shutil import copyfile
        for model in (Path(sys._MEIPASS) / "models").iterdir():
            dest = Path(os.environ["FOCUS_DATA_DIR"]) / model.name
            if not dest.exists():
                copyfile(model, dest)
    main()
