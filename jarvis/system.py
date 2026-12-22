"""Everything that differs between Windows, macOS and Linux."""
import ctypes
import os
import subprocess
import sys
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


def claude_cli() -> str:
    """The unmodified Claude Code binary shipped inside the Agent SDK."""
    import claude_agent_sdk
    return str(Path(claude_agent_sdk.__file__).parent / "_bundled" / ("claude.exe" if WINDOWS else "claude"))


def open_path(target: str):
    if WINDOWS:
        os.startfile(target)
    else:
        subprocess.run(["open" if MAC else "xdg-open", target], check=True, timeout=20)


def single_instance() -> bool:
    """False if Jarvis is already running."""
    if WINDOWS:
        ctypes.windll.kernel32.CreateMutexW(None, False, "JarvisAI")
        return ctypes.windll.kernel32.GetLastError() != 183
    import fcntl
    single_instance.lock = open(DATA / ".lock", "w")  # held open for the life of the process
    try:
        fcntl.flock(single_instance.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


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
