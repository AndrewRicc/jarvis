"""Portable Windows zip: python packaging/portable.py 1.0.0, after PyInstaller."""
import sys
import zipfile
from pathlib import Path

root = Path(__file__).parent.parent
source = root / "dist" / "Jarvis"
NOTE = """This file makes Jarvis portable: settings, chats, models and sign-in stay in the "data" folder. Do not delete it.
"data" holds your chats, in clear, and your Claude credentials, encrypted while Jarvis is closed: do not share it.
On another computer or Windows account you will have to sign in again.

To remove Jarvis: quit it (tray icon > quit), then delete this folder. On exit it also deletes what had to be written
elsewhere: its logs in %LOCALAPPDATA%\\claude-cli-nodejs and, if you used computer control, %USERPROFILE%\\.config\\deskdive.
If it crashed, open it and quit it once more first. Windows keeps its own records of programs that ran (registry, Prefetch).
"""

if __name__ == "__main__":
    if not (source / "Jarvis.exe").is_file():
        sys.exit("dist/Jarvis is missing: run PyInstaller first")
    target = root / "dist" / f"Jarvis-{sys.argv[1]}-windows-portable.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(source.rglob("*")):
            inside = path.relative_to(source)
            if path.is_file() and inside.parts[0] != "data":  # never anyone's data
                z.write(path, Path("Jarvis") / inside)
        z.writestr("Jarvis/portable.txt", NOTE)
    print(target)
