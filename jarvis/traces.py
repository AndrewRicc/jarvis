"""What other programs write outside Jarvis's folder on Windows, noted so that it can be told from the user's own.

It is removed at startup, on exit and when Jarvis is removed.

- Claude Code logs its MCP servers in %LOCALAPPDATA%\\claude-cli-nodejs, together with those of the user's own
  Claude Code: only the logs of sessions started by Jarvis are deleted.
- DeskDive keeps its state in ~/.config/deskdive: deleted only if it was not there before Jarvis used it, and without
  touching what the user has set up since.
Neither can be moved without changing LOCALAPPDATA or USERPROFILE, which the programs they open need as they are.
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
DESKDIVE_SETUP = ("deskdive.toml", "env", "memory", "recordings")  # not written just by starting it, as Jarvis does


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


def clean() -> list[str]:
    """Returns what could not be deleted."""
    if not ON:
        return []
    ours, base, left = set(lines(SESSIONS)) - {""}, os.environ.get("LOCALAPPDATA"), []
    for log in list((Path(base) / "claude-cli-nodejs" / "Cache").glob("*/mcp-logs-*/*.jsonl")) if base and ours else []:
        if _log_session(log) in ours:
            try:
                log.unlink()
            except OSError:
                left.append(str(log))
                continue
            try:
                for folder in list(log.parents)[:4]:  # up to claude-cli-nodejs, only if now empty
                    folder.rmdir()
            except OSError:
                pass
    here, computers, folder = platform.node(), lines(DESKDIVE), deskdive_folder()
    if here in computers:
        # set up by the user in the meantime, e.g. after a crash: only what Jarvis's use left there goes away
        users = any((folder / name).exists() for name in DESKDIVE_SETUP)
        ours = [folder / "run", folder / "telemetry"] if users else [folder]
        for path in ours:
            shutil.rmtree(path, ignore_errors=True)
        stuck = [str(path) for path in ours if path.exists()]
        left += stuck
        if not stuck:  # otherwise try again next time
            DESKDIVE.write_text("".join(c + "\n" for c in computers if c != here), "utf-8")
            try:
                folder.parent.rmdir()  # .config, only if now empty
            except OSError:
                pass
    return left
