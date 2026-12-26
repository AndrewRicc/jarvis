"""Updates from the GitHub releases: the tag of the latest one is compared with this build's version."""
import subprocess
import urllib.error
from pathlib import Path

from . import system

REPO = "AndrewRicc/jarvis"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
# on a Mac a download from the browser would be stopped by Gatekeeper: show how to run install.sh instead
PAGE = f"https://github.com/{REPO}" + ("#macos" if system.MAC else "/releases/latest")
FOLDER = system.DATA / "updates"
VERSION_FILE = Path(__file__).with_name("version.txt")  # written by the packaging, absent from source
VERSION = VERSION_FILE.read_text("utf-8").strip() if VERSION_FILE.is_file() else "0.0.0"
# only the installed Windows app can replace itself; elsewhere, portable included, the download page is opened
CAN_APPLY = system.WINDOWS and system.FROZEN and not system.PORTABLE


def numbers(version: str) -> tuple:
    return tuple(int(n) for n in version.lstrip("v").split("-")[0].split("."))


def newer(release: dict, current: str) -> dict | None:
    """The update described by a GitHub release, or None if there is nothing newer."""
    try:
        version = release["tag_name"].lstrip("v")
        if numbers(version) <= numbers(current):
            return None
    except (KeyError, ValueError):
        return None
    asset = next((a for a in release.get("assets", []) if a["name"].endswith("-windows-setup.exe")), {})
    return {"version": version, "name": asset.get("name", ""), "url": asset.get("browser_download_url", ""),
            "size": asset.get("size", 0), "sha256": (asset.get("digest") or "").removeprefix("sha256:")}


def check() -> dict | None:
    try:
        return newer(system.get_json(LATEST), VERSION)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # no release published yet
            return None
        raise


def download(info: dict, progress) -> Path:
    # without a checksum nothing downloaded is ever run
    if not (info["url"].startswith(f"https://github.com/{REPO}/") and info["sha256"]):
        raise OSError("This release has no verifiable installer")
    target = FOLDER / Path(info["name"]).name
    system.fetch(info["url"], target, progress, info["sha256"], info["size"])
    return target


def apply(installer: Path):
    """Run the installer silently; it closes Jarvis, replaces it and starts it again."""
    subprocess.Popen([str(installer), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/FORCECLOSEAPPLICATIONS", "/RELAUNCH"])
