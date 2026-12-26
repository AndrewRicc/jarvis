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
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)
NO_WINDOW = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
ROOT = Path(__file__).parent.parent
MARKER = "portable.txt"  # next to Jarvis.exe: everything stays in that folder


def is_portable(frozen: bool, exe: str) -> bool:
    return WINDOWS and frozen and (Path(exe).parent / MARKER).is_file()


PORTABLE = is_portable(FROZEN, sys.executable)


def data_dir() -> Path:
    """Where settings, models and voices live: the repo from source, the user's folder when packaged,
    the program's own folder when portable."""
    if not FROZEN:
        return ROOT
    if PORTABLE:
        folder = Path(sys.executable).parent / "data"
        folder.mkdir(exist_ok=True)
        return folder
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
OWN_TEMP = WINDOWS and FROZEN
if OWN_TEMP:
    (DATA / "temp").mkdir(exist_ok=True)
    # only for Python: changing TEMP itself would pass it on to every program Jarvis opens
    tempfile.tempdir = str(DATA / "temp")


def claude_env() -> dict[str, str]:
    """Keeps chats, sign-in, plugins and temporary files in Jarvis's folder, whichever Claude Code runs.
    The user's own one is only borrowed as a program: nothing in ~/.claude is read or changed, nor is it updated."""
    env = {"CLAUDE_CONFIG_DIR": str(DATA / "claude-home"), "DISABLE_AUTOUPDATER": "1"}
    if OWN_TEMP:
        env["CLAUDE_CODE_TMPDIR"] = str(DATA / "temp")
    if PORTABLE:  # also for the programs that Claude opens
        env["TEMP"] = env["TMP"] = str(DATA / "temp")
    return env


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


def open_url(url: str):
    import certifi
    context = ssl.create_default_context(cafile=certifi.where())  # packaged Linux and macOS have no usable store
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Jarvis"}), timeout=60, context=context)


def get_json(url: str):
    with open_url(url) as response:
        return json.load(response)


def fetch(url: str, dest: Path, progress=lambda done, total: None, sha256: str = "", total: int = 0):
    """Download a file, reporting progress; it appears at dest only if complete and matching its checksum."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    digest, done, last = hashlib.sha256(), 0, 0.0
    try:
        with open_url(url) as response, open(part, "wb") as f:
            total = total or int(response.headers.get("Content-Length") or 0)
            while chunk := response.read(1 << 18):
                digest.update(chunk)
                f.write(chunk)
                done += len(chunk)
                if time.monotonic() - last > 0.2:
                    progress(done, total)
                    last = time.monotonic()
        if sha256 and digest.hexdigest() != sha256:
            raise OSError(f"The downloaded {dest.name} is corrupted")
        progress(done, total or done)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)


def download_cli(progress=lambda done, total: None):
    """Private copy of the unmodified Claude Code, taken from Anthropic's SDK package on PyPI."""
    import claude_agent_sdk
    index = f"https://pypi.org/pypi/claude-agent-sdk/{claude_agent_sdk.__version__}/json"
    wheel = pick_wheel(get_json(index)["urls"], sys.platform, platform.machine())
    archive, part = PRIVATE_CLI.parent / "download.whl", PRIVATE_CLI.parent / "download.part"
    try:
        fetch(wheel["url"], archive, progress, wheel["digests"]["sha256"], wheel.get("size", 0))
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


def is_running() -> bool:
    """Whether a Jarvis holds the single instance (Windows)."""
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    handle = kernel32.OpenMutexW(0x100000, False, "JarvisAI")
    if handle:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
    return bool(handle)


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


# macOS virtual key codes. ponytail: they are positions on a US keyboard, so on AZERTY and the like some letters differ
MAC_KEYS = dict(zip("asdfghzxcvbqweryt123465=97-80]ou[ip", (*range(10), *range(11, 36)))) | {
    "l": 37, "j": 38, "k": 40, "n": 45, "m": 46, "space": 49,
    **{f"f{i + 1}": code for i, code in enumerate((122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111))}}


def mac_hotkey(spec: str) -> tuple[int, int]:
    """Carbon modifiers and virtual key code."""
    mods = {"win": 0x100, "cmd": 0x100, "shift": 0x200, "alt": 0x800, "ctrl": 0x1000}
    *names, key = spec.lower().split("+")
    return sum(mods[n] for n in names), MAC_KEYS[key]


_mac_refs = []  # the system keeps calling the handler: it must not be garbage collected


def _register_mac_hotkey(mods: int, code: int, pressed, failed):
    """Carbon hot keys need no Accessibility or Input Monitoring permission. Runs on the main thread."""
    carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")

    class EventType(ctypes.Structure):
        _fields_ = [("cls", ctypes.c_uint32), ("kind", ctypes.c_uint32)]

    class HotKeyID(ctypes.Structure):
        _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]

    handler_type = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
    carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, handler_type, ctypes.c_ulong,
                                           ctypes.POINTER(EventType), ctypes.c_void_p, ctypes.c_void_p]
    carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, HotKeyID, ctypes.c_void_p,
                                           ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]

    def handle(*_):
        # off the main thread: the window waits for it
        threading.Thread(target=pressed, daemon=True).start()
        return 0

    handler, target, ref = handler_type(handle), carbon.GetApplicationEventTarget(), ctypes.c_void_p()
    kind = EventType(int.from_bytes(b"keyb", "big"), 5)  # hot key pressed
    if carbon.InstallEventHandler(target, handler, 1, ctypes.byref(kind), None, None) or carbon.RegisterEventHotKey(
            code, mods, HotKeyID(int.from_bytes(b"JRVS", "big"), 1), target, 0, ctypes.byref(ref)):
        return threading.Thread(target=failed, daemon=True).start()
    _mac_refs.extend((handler, ref))


def run_hotkey(spec: str, pressed, failed):
    """Listen for the global hotkey. Blocks, except on macOS where the window's event loop delivers it."""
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
        elif MAC:
            from PyObjCTools import AppHelper
            AppHelper.callAfter(_register_mac_hotkey, *mac_hotkey(spec), pressed, failed)
        else:
            # shortcut: pynput does not see keys on pure Wayland
            from pynput import keyboard
            with keyboard.GlobalHotKeys({pynput_hotkey(spec): pressed}) as listener:
                listener.join()
    except Exception as e:
        print(f"Hotkey unavailable: {e}", file=sys.stderr)
        failed()
