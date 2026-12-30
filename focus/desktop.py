"""Windows desktop entry point for the Focus panel."""
import multiprocessing
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace


def main():
    import webview
    from focus.alive import Stage, run_stage
    from focus.panel import serve

    stage = Stage()
    stage.on.clear()
    url = serve(stage, port=0)
    opts = SimpleNamespace(no_panel=False, seconds=None, voice=False, speak=False,
                           mischief=.6, reel=False, reach=75)
    worker = threading.Thread(target=run_stage, args=(opts, stage))
    window = webview.create_window("Project Focus", url, width=1280, height=810,
                                   min_size=(800, 580), background_color="#102426")

    def enable_fullscreen():
        window.evaluate_js("""
            const link = document.querySelector('#face a');
            if (link) link.onclick = e => {
                e.preventDefault();
                document.querySelector('#f').requestFullscreen();
            };
        """)

    window.events.loaded += enable_fullscreen
    window.events.closed += stage.leave
    worker.start()
    try:
        webview.start(gui="edgechromium")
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
