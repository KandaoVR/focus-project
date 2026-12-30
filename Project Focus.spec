# Run package.bat to prepare the environment and models before building.
from pathlib import Path

root = Path(SPECPATH)
assets = [(str(root / "focus" / filename), "focus") for filename in
          ("panel.html", "face.html", "face.js", "gimbal.js")]
models = [(str(root / ".local" / filename), "models") for filename in
          ("face_detection_yunet_2023mar.onnx", "face_recognition_sface_2021dec.onnx", "yoloe-11s-seg-pf.pt")]
analysis = Analysis([str(root / "focus" / "desktop.py")], pathex=[str(root)],
                    datas=assets + models, hiddenimports=["webview.platforms.edgechromium",
                                                         "webview.platforms.winforms"])
exe = EXE(PYZ(analysis.pure), analysis.scripts, analysis.binaries, analysis.datas, [],
          name="Project Focus", console=False, upx=False)
