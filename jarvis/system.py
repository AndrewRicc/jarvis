"""Everything that differs between Windows, macOS and Linux."""
import ctypes
import hashlib
import json
import os
import platform
import shutil
import ssl
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)
NO_WINDOW = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
ROOT = Path(__file__).parent.parent


def data_dir() -> Path:
    """Where settings, models and voices live: the repo from source, the user's folder when packaged."""
    if not FROZEN:
        return ROOT
    if WINDOWS:
        base = Path(os.environ["APPDATA"])
    elif MAC:
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    (base / "Jarvis").mkdir(parents=True, exist_ok=True)
    return base / "Jarvis"


DATA = data_dir()
if FROZEN:
    os.environ["HF_HOME"] = str(DATA / "huggingface")  # must be set before huggingface_hub is imported


CLI_NAME = "claude.exe" if WINDOWS else "claude"
PRIVATE_CLI = DATA / "claude" / CLI_NAME


def user_cli() -> str:
    """Claude Code already installed on this computer, or an empty string."""
    folders = [Path(d) for d in os.environ.get("PATH", "").split(os.pathsep) if d and Path(d).is_absolute()]
    folders += [Path.home() / ".local" / "bin"] + ([] if WINDOWS else [Path("/usr/local/bin")])
    for folder in folders:
        # npm on Windows leaves a .cmd shim, which the SDK refuses: use the binary behind it
        npm = [folder / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / CLI_NAME] if WINDOWS else []
        for path in [folder / CLI_NAME, *npm]:
            if path.is_file():
                return str(path)
    return ""


def claude_cli(choice: str = "") -> str:
    """The Claude Code to run: the chosen one if present, otherwise any; empty if there is none."""
    import claude_agent_sdk
    bundled = Path(claude_agent_sdk.__file__).parent / "_bundled" / CLI_NAME  # only when run from source
    own = next((str(p) for p in (PRIVATE_CLI, bundled) if p.is_file()), "")
    return (user_cli() or own) if choice == "system" else (own or user_cli())


def pick_wheel(files: list[dict], system: str, machine: str) -> dict:
    arm = machine.lower() in ("arm64", "aarch64")
    osname = {"win32": "win", "darwin": "macosx"}.get(system, "manylinux")
    arch = ("arm64" if system in ("win32", "darwin") else "aarch64") if arm else (
        "amd64" if system == "win32" else "x86_64")
    return next(f for f in files if f["filename"].endswith(".whl") and osname in f["filename"] and arch in f["filename"])


def download_cli():
    """Private copy of the unmodified Claude Code, taken from Anthropic's SDK package on PyPI."""
    import certifi
    import claude_agent_sdk
    context = ssl.create_default_context(cafile=certifi.where())  # packaged Linux and macOS have no usable store
    open_url = lambda url: urllib.request.urlopen(url, timeout=60, context=context)
    with open_url(f"https://pypi.org/pypi/claude-agent-sdk/{claude_agent_sdk.__version__}/json") as response:
        wheel = pick_wheel(json.load(response)["urls"], sys.platform, platform.machine())
    PRIVATE_CLI.parent.mkdir(parents=True, exist_ok=True)
    archive, part = PRIVATE_CLI.parent / "download.whl", PRIVATE_CLI.parent / "download.part"
    try:
        digest = hashlib.sha256()
        with open_url(wheel["url"]) as response, open(archive, "wb") as f:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != wheel["digests"]["sha256"]:
            raise OSError("The downloaded Claude Code is corrupted")
        with zipfile.ZipFile(archive) as z, z.open(f"claude_agent_sdk/_bundled/{CLI_NAME}") as src, open(part, "wb") as out:
            shutil.copyfileobj(src, out)
        part.chmod(0o755)
        part.replace(PRIVATE_CLI)
    finally:
        archive.unlink(missing_ok=True)
        part.unlink(missing_ok=True)


def hide_child_consoles():
    """A windowed app on Windows gets a visible console for every child process: suppress it."""
    if not WINDOWS:
        return
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        # ignored by Windows when CREATE_NEW_CONSOLE is asked for, as the sign-in does
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | NO_WINDOW
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = init


def open_path(target: str):
    if WINDOWS:
        os.startfile(target)
    else:
        subprocess.run(["open" if MAC else "xdg-open", target], check=True, timeout=20)


def single_instance() -> bool:
    """False if Jarvis is already running."""
    if WINDOWS:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW(None, False, "JarvisAI")
        if kernel32.GetLastError() != 183:
            return True
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # let the running one come to the front
        kernel32.SetEvent(_show_event())
        return False
    import fcntl
    single_instance.lock = open(DATA / ".lock", "w")  # held open for the life of the process
    try:
        fcntl.flock(single_instance.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _show_event():
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateEventW.restype = ctypes.c_void_p
    return ctypes.c_void_p(kernel32.CreateEventW(None, False, False, "JarvisAIShow"))


def wait_for_show(show):
    """Call show() each time Jarvis is launched again. Blocks. Elsewhere the minimized window is in the dock."""
    if WINDOWS:
        event = _show_event()
        while ctypes.windll.kernel32.WaitForSingleObject(event, -1) == 0:
            show()


def selected_file() -> str:
    """File selected in the foreground file manager, if any. On Linux use drag and drop."""
    if WINDOWS:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if name.value != "CabinetWClass":
            return ""
        script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                  "(New-Object -ComObject Shell.Application).Windows() | "
                  f"?{{$_.HWND -eq {int(hwnd)}}} | %{{$_.Document.SelectedItems()}} | %{{$_.Path}}")
        command = ["powershell", "-NoProfile", "-Command", script]
    elif MAC:
        command = ["osascript", "-e", 'if application "Finder" is frontmost then\n'
                   'set out to ""\ntell application "Finder"\nrepeat with f in (get selection)\n'
                   'set out to out & POSIX path of (f as alias) & linefeed\nend repeat\nend tell\nreturn out\nend if']
    else:
        return ""
    try:
        out = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=5, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return "; ".join(out.stdout.split("\n")).strip("; ")


def parse_hotkey(spec: str) -> tuple[int, int]:
    """Windows modifiers and virtual key code."""
    mods = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}
    *names, key = spec.lower().split("+")
    code = 0x6F + int(key[1:]) if key[0] == "f" and key[1:].isdigit() else ord(key.upper())
    return sum(mods[n] for n in names) | 0x4000, code  # 0x4000: no auto-repeat


def pynput_hotkey(spec: str) -> str:
    names = {"win": "cmd"}
    return "+".join(k if len(k) == 1 else f"<{names.get(k, k)}>" for k in spec.lower().split("+"))


def run_hotkey(spec: str, pressed, failed):
    """Listen for the global hotkey. Blocks."""
    try:
        if WINDOWS:
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            if not user32.RegisterHotKey(None, 1, *parse_hotkey(spec)):
                return failed()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x312:
                    pressed()
        else:
            # shortcut: pynput needs Accessibility permission on macOS and does not see keys on pure Wayland
            from pynput import keyboard
            with keyboard.GlobalHotKeys({pynput_hotkey(spec): pressed}) as listener:
                listener.join()
    except Exception as e:
        print(f"Hotkey unavailable: {e}", file=sys.stderr)
        failed()
