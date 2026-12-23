"""Portable only: what other programs insist on writing outside Jarvis's folder, removed at startup and on exit.

- Claude Code logs its MCP servers in %LOCALAPPDATA%\\claude-cli-nodejs, together with those of the user's own
  Claude Code: only the logs of sessions started by Jarvis are deleted.
- DeskDive keeps its state in ~/.config/deskdive: deleted only if it was not there before Jarvis used it.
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


def lines(path: Path) -> list[str]:
    return path.read_text("utf-8").split("\n")[:-1] if path.is_file() else []


def add(path: Path, line: str):
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")


def new_session() -> str | None:
    """The id for a new Claude session, noted before it starts so that its logs can be found even after a crash."""
    if not system.PORTABLE:
        return None
    session = str(uuid.uuid4())
    add(SESSIONS, session)
    return session


def deskdive_folder() -> Path:
    return Path.home() / ".config" / "deskdive"


def before_deskdive():
    if system.PORTABLE and not deskdive_folder().exists() and platform.node() not in lines(DESKDIVE):
        add(DESKDIVE, platform.node())


def _log_session(path: Path) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return json.loads(f.readline()).get("sessionId", "")
    except (OSError, ValueError, AttributeError):
        return ""


def clean():
    if not system.PORTABLE:
        return
    ours, base = set(lines(SESSIONS)), os.environ.get("LOCALAPPDATA")
    for log in list((Path(base) / "claude-cli-nodejs" / "Cache").glob("*/mcp-logs-*/*.jsonl")) if base and ours else []:
        if _log_session(log) in ours:
            try:
                log.unlink()
                log.parent.rmdir()  # only if now empty, and so its parent
                log.parent.parent.rmdir()
            except OSError:
                pass
    here, computers = platform.node(), lines(DESKDIVE)
    if here in computers:
        shutil.rmtree(deskdive_folder(), ignore_errors=True)
        if not deskdive_folder().exists():  # otherwise try again next time
            DESKDIVE.write_text("".join(c + "\n" for c in computers if c != here), "utf-8")
