# PyInstaller: run from the repo root with `pyinstaller packaging/jarvis.spec`
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
icon = Image.new("RGBA", (512, 512))
draw = ImageDraw.Draw(icon)
draw.ellipse((32, 32, 480, 480), outline=(79, 216, 255), width=48)
draw.ellipse((176, 176, 336, 336), fill=(79, 216, 255))
(root / "build").mkdir(exist_ok=True)
suffix = {"win32": "ico", "darwin": "icns"}.get(sys.platform, "png")
icon_path = str(root / "build" / f"jarvis.{suffix}")
icon.save(icon_path)

datas = [(str(root / "jarvis" / "ui"), "jarvis/ui"), (str(root / "jarvis" / "locales"), "jarvis/locales"),
         (str(root / "jarvis" / "prompt.md"), "jarvis")]
binaries, hidden = [], []
# the version the update check compares with the latest tag
(root / "build" / "version.txt").write_text(os.environ.get("VERSION") or "0.0.0", "utf-8")
datas.append((str(root / "build" / "version.txt"), "jarvis"))
# these ship data files or native libraries that PyInstaller does not find by itself
for package in ("claude_agent_sdk", "faster_whisper", "piper", "keyring", "pynput"):
    d, b, h = collect_all(package)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h

# Claude Code (300 MB) is not shipped: setup uses the user's own or downloads it
binaries = [x for x in binaries if "_bundled" not in x[0]]
datas = [x for x in datas if "_bundled" not in x[0]]

a = Analysis([str(root / "packaging" / "launch.py")], pathex=[str(root)], datas=datas, binaries=binaries,
             hiddenimports=hidden)
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Jarvis", console=False, icon=icon_path)
folder = COLLECT(exe, a.binaries, a.datas, name="Jarvis")
if sys.platform == "darwin":
    BUNDLE(folder, name="Jarvis.app", icon=icon_path, bundle_identifier="io.github.andrewricc.jarvis",
           info_plist={"CFBundleShortVersionString": os.environ.get("VERSION") or "0.0.0",
                       "NSMicrophoneUsageDescription": "Jarvis listens when you press the hotkey.",
                       "NSAppleEventsUsageDescription": "Jarvis reads the file selected in Finder."})
