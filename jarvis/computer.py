"""Computer control: DeskDive (https://github.com/lymvista/DeskDive), downloaded only if the user switches it on.

One pinned release, checked against the digests below, run as a local MCP server. Its own review only catches
actions whose wording sounds destructive (a click on coordinates passes), so Jarvis asks before each task.
"""
import platform
import shutil
import sys
import tarfile
import zipfile

from . import system

VERSION = "v0.4.2"
BASE = f"https://github.com/lymvista/DeskDive/releases/download/{VERSION}/"
ASSETS = {  # (platform, machine) -> (file, sha256)
    ("win32", "amd64"): ("deskdive-x86_64-pc-windows-msvc.zip",
                         "1f327ca41c5c63f5c1246e41d80a4d2813bb3d4949fbf4a8949c67f90bc01003"),
    ("linux", "x86_64"): ("deskdive-x86_64-unknown-linux-gnu.tar.gz",
                          "6c64b9d9e853a53164dc81fe7acb91f263c5de068c850fa8fd3ecc34d60ca0ec"),
    ("darwin", "arm64"): ("deskdive-aarch64-apple-darwin.tar.gz",
                          "5a51ff1c7a153ad29d7fd1d96c18d95957eb6b0d099355b874853d7cc0264089"),
    ("darwin", "x86_64"): ("deskdive-x86_64-apple-darwin.tar.gz",
                           "9656862994b1d436f0d6bd3bbc13015e988bf5081f702136807317321c7ddfb9"),
}
NAME = "deskdive.exe" if system.WINDOWS else "deskdive"
EXE = system.DATA / "deskdive" / VERSION / NAME


def asset() -> tuple[str, str] | None:
    return ASSETS.get((sys.platform, platform.machine().lower()))


def download(progress=lambda done, total: None):
    if EXE.is_file():
        return
    if not asset():
        raise OSError("Computer control is not available for this computer")
    name, sha256 = asset()
    archive, part = EXE.parent / name, EXE.parent / (NAME + ".part")
    try:
        system.fetch(BASE + name, archive, progress, sha256)
        # only the program is taken out, under a name chosen here
        if name.endswith(".zip"):
            with zipfile.ZipFile(archive) as z, z.open(NAME) as src, open(part, "wb") as out:
                shutil.copyfileobj(src, out)
        else:
            with tarfile.open(archive) as t, t.extractfile(NAME) as src, open(part, "wb") as out:
                shutil.copyfileobj(src, out)
        part.chmod(0o755)
        part.replace(EXE)
    finally:
        archive.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
