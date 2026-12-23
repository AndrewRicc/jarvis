"""What other programs write outside Jarvis's folder on Windows, noted so that it can be told from the user's own.

The portable version removes it at startup and on exit, the installed one when it is uninstalled.

- Claude Code logs its MCP servers in %LOCALAPPDATA%\\claude-cli-nodejs, together with those of the user's own
  Claude Code: only the logs of sessions started by Jarvis are deleted.
- DeskDive keeps its state in ~/.config/deskdive: deleted only if it was not there before Jarvis used it.
- Claude Code keeps the chats: in the folder if portable, otherwise in ~/.claude. Deleted only when removing Jarvis.
The first two cannot be moved without changing LOCALAPPDATA or USERPROFILE, which the programs they open need as they are.
"""
import json
import os
import platform
import shutil
import uuid
from pathlib import Path

from . import system

SESSIONS = system.DATA / "sessions.txt"  # kept: the folder may have been used on more than one computer
DESKDIVE = system.DATA / "deskdive-computers.txt"  # computers where the DeskDive folder is Jarvis's


ON = system.WINDOWS and system.FROZEN


def lines(path: Path) -> list[str]:
    return path.read_text("utf-8").split("\n")[:-1] if path.is_file() else []


def add(path: Path, line: str):
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")


def new_session() -> str | None:
    """The id for a new Claude session, noted before it starts so that its logs can be found even after a crash."""
    if not ON:
        return None
    session = str(uuid.uuid4())
    add(SESSIONS, session)
    return session


def deskdive_folder() -> Path:
    return Path.home() / ".config" / "deskdive"


def before_deskdive():
    if ON and not deskdive_folder().exists() and platform.node() not in lines(DESKDIVE):
        add(DESKDIVE, platform.node())


def _log_session(path: Path) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return json.loads(f.readline()).get("sessionId", "")
    except (OSError, ValueError, AttributeError):
        return ""


def _delete_chats(folder: Path, sessions: set[str]) -> list[str]:
    """Transcripts and whatever else Claude Code names after the session (file history, tasks...)."""
    left = []
    for session in sessions:
        for path in [*folder.glob(f"projects/*/{session}*"), *folder.glob(f"*/{session}*")]:
            shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
            if path.exists():
                left.append(str(path))
    return left


def clean(chats: Path | None = None) -> list[str]:
    """chats: when removing Jarvis, the Claude Code folder to delete its chats from. Returns what is left."""
    if not ON:
        return []
    ours, base, left = {s for s in lines(SESSIONS) if len(s) == 36}, os.environ.get("LOCALAPPDATA"), []
    for log in list((Path(base) / "claude-cli-nodejs" / "Cache").glob("*/mcp-logs-*/*.jsonl")) if base and ours else []:
        if _log_session(log) in ours:
            try:
                log.unlink()
            except OSError:
                left.append(str(log))
                continue
            try:
                log.parent.rmdir()  # only if now empty, and so its parent
                log.parent.parent.rmdir()
            except OSError:
                pass
    if chats:
        left += _delete_chats(chats, ours)
    here, computers, folder = platform.node(), lines(DESKDIVE), deskdive_folder()
    if here in computers:
        if system.PORTABLE:
            shutil.rmtree(folder, ignore_errors=True)
        else:  # noted long ago: the user may have installed DeskDive since, so keep what it was set up with
            for name in ("run", "telemetry"):
                shutil.rmtree(folder / name, ignore_errors=True)
            try:
                folder.rmdir()
            except OSError:
                pass
        if system.PORTABLE and folder.exists():
            left.append(str(folder))  # try again next time
        else:
            DESKDIVE.write_text("".join(c + "\n" for c in computers if c != here), "utf-8")
    return left
