"""Windows: keeps the credentials in Jarvis's folder unreadable to others.

The Claude sign-in while Jarvis is closed and, if portable, the API key (otherwise in the Credential Manager) are
encrypted with DPAPI: only this Windows account can decrypt them, so on another computer you sign in again. Claude Code
needs its sign-in in clear while it runs: the folders holding it and the chats are then open to this Windows account
only, if the drive allows it.
"""
import ctypes
import os
import subprocess
import sys
from pathlib import Path

from . import system

KEY_FILE = system.DATA / "api_key.bin"
CLAUDE_HOME = system.DATA / "claude-home"
SIGN_IN = CLAUDE_HOME / ".credentials.json"  # written by Claude Code
LOCKED = CLAUDE_HOME / ".credentials.locked"


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(name: str, data: bytes) -> bytes:
    call = getattr(ctypes.WinDLL("crypt32", use_last_error=True), name)
    call.argtypes = [ctypes.POINTER(_Blob), *[ctypes.c_void_p] * 4, ctypes.c_uint32, ctypes.POINTER(_Blob)]
    free = ctypes.windll.kernel32.LocalFree
    free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
    buffer, out = ctypes.create_string_buffer(data, len(data)), _Blob()
    source = _Blob(len(data), ctypes.addressof(buffer))
    if not call(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):  # 1: never show a window
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        free(out.data)


def encrypt(data: bytes) -> bytes:
    return _dpapi("CryptProtectData", data)


def decrypt(data: bytes) -> bytes:
    """Raises OSError if another account or computer encrypted it."""
    return _dpapi("CryptUnprotectData", data)


def _write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    try:
        part.write_bytes(data)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def read_key() -> str | None:
    try:
        return decrypt(KEY_FILE.read_bytes()).decode("utf-8") or None
    except (OSError, ValueError):  # none saved, or saved on another computer
        return None


def store_key(key: str):
    _write(KEY_FILE, encrypt(key.encode("utf-8"))) if key else KEY_FILE.unlink(missing_ok=True)


def unlock():
    """Before Claude Code starts. A sign-in left in clear by a crash is newer than the locked one."""
    if SIGN_IN.is_file():
        LOCKED.unlink(missing_ok=True)
    elif LOCKED.is_file():
        try:
            _write(SIGN_IN, decrypt(LOCKED.read_bytes()))
        except OSError as e:  # kept: it still works on the computer it comes from
            print(f"The saved sign-in belongs to another computer or account: {e}", file=sys.stderr)
        else:
            LOCKED.unlink()


def lock():
    """After Claude Code ended."""
    if SIGN_IN.is_file():
        data = SIGN_IN.read_bytes()
        _write(LOCKED, encrypt(data))
        if decrypt(LOCKED.read_bytes()) == data:
            SIGN_IN.unlink()


def _internal_drive(path: Path) -> bool:
    """False for USB, SD and network drives, and when in doubt: their permissions could lock you out elsewhere."""
    drive = path.resolve().drive
    if len(drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") != 3:
        return False
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                     ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                         ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateFileW(rf"\\.\{drive}", 0, 3, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return False
    try:
        query, answer, size = (ctypes.c_uint32 * 3)(), (ctypes.c_uint32 * 256)(), ctypes.c_uint32()
        ok = kernel32.DeviceIoControl(handle, 0x2D1400, query, 12, answer, 1024, ctypes.byref(size), None)
        # BusType, in STORAGE_DEVICE_DESCRIPTOR: ATA, RAID, SAS, SATA, NVMe
        return bool(ok) and size.value >= 32 and answer[7] in (3, 8, 10, 11, 17)
    finally:
        kernel32.CloseHandle(handle)


def restrict(*folders: Path) -> bool:
    """Leave the folders to this account, the system and the administrators."""
    if not _internal_drive(system.DATA):
        return False
    tools = Path(os.environ["SystemRoot"]) / "System32"
    try:
        who = subprocess.run([str(tools / "whoami.exe"), "/user", "/fo", "csv", "/nh"], capture_output=True,
                             text=True, errors="replace", timeout=20, check=True, creationflags=system.NO_WINDOW)
        sid = who.stdout.strip().rsplit(",", 1)[-1].strip('"')
        if not sid.startswith("S-1-"):
            raise ValueError("unknown account")
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
            subprocess.run([str(tools / "icacls.exe"), str(folder), "/inheritance:r", "/grant:r",
                            *(f"*{s}:(OI)(CI)F" for s in (sid, "S-1-5-18", "S-1-5-32-544"))],
                           capture_output=True, timeout=60, check=True, creationflags=system.NO_WINDOW)
        return True
    except (OSError, ValueError, subprocess.SubprocessError) as e:  # e.g. exFAT has no permissions
        print(f"Folder permissions not set: {e}", file=sys.stderr)
        return False


def open_up():
    restrict(CLAUDE_HOME, *([system.DATA / "temp"] if system.PORTABLE else []))
    unlock()
