"""Portable Windows zip: python packaging/portable.py 1.0.0, after PyInstaller."""
import sys
import zipfile
from pathlib import Path

root = Path(__file__).parent.parent
source = root / "dist" / "Jarvis"
NOTE = """This file makes Jarvis portable: settings, chats, models and sign-in stay in the "data" folder. Do not delete it.
"data" holds your chats, in clear, and your Claude credentials, encrypted while Jarvis is closed: do not share it.
On another computer or Windows account you will have to sign in again.

To remove Jarvis: open "Remove Jarvis.cmd", or use the button in Settings > Conversation. It deletes this folder and what
Jarvis left elsewhere on this computer. Files of yours in this folder are kept.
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
        z.writestr("Jarvis/Remove Jarvis.cmd", '@start "" "%~dp0Jarvis.exe" --remove\r\n')
    print(target)
