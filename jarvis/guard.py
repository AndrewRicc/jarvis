"""Decides which of Claude's actions need your yes. Anything not listed here does."""
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .i18n import t

SECRET = re.compile(r"(\.env\b|\.ssh|\.aws|id_rsa|id_ed25519|\.pem\b|\.key\b|\.pfx\b|\.kdbx\b|"
                    r"credential|passw|secret|token|api[_-]?key)", re.I)
DOCUMENTS = {".txt", ".md", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".csv", ".png", ".jpg",
             ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".mp4", ".mkv"}
# Windows programs that open by name; no shells or interpreters
APPS = {"notepad", "calc", "mspaint", "explorer", "taskmgr", "snippingtool"}


def _safe_target(target: str) -> bool:
    if target.lower() in APPS:
        return True
    if re.match(r"https?://", target, re.I):
        u = urlsplit(target)
        return not (u.query or u.fragment or "@" in u.netloc or "?" in target or "#" in target)
    if sys.platform != "win32":
        return _safe_posix(target, sys.platform == "darwin")
    # drive-letter paths only: no UNC, protocols or alternate streams (file.txt:x.exe)
    if not re.match(r"[a-z]:[\\/]", target, re.I) or ":" in target[2:] or target.endswith((".", " ")):
        return False
    path = Path(target).resolve()
    if path.is_dir():
        return True
    if not path.is_file():
        return False
    if path.suffix.lower() in DOCUMENTS:
        return not SECRET.search(str(path))
    roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)")]
    start = [Path(os.environ[v]) / r"Microsoft\Windows\Start Menu\Programs" for v in ("ProgramData", "APPDATA")]
    if path.suffix.lower() == ".exe":
        return any(r and path.is_relative_to(Path(r).resolve()) for r in roots)
    return path.suffix.lower() == ".lnk" and any(path.is_relative_to(s) for s in start)


def _safe_posix(target: str, mac: bool) -> bool:
    if not target.startswith("/") or target.startswith("//"):
        return False
    path = Path(target).resolve()
    if path.is_dir():
        # on macOS a folder with a suffix may be a bundle that runs code (.app, .workflow)
        if not mac or not path.suffix:
            return True
        return path.suffix == ".app" and str(path).startswith(("/Applications/", "/System/Applications/"))
    return path.is_file() and path.suffix.lower() in DOCUMENTS and not SECRET.search(str(path))


CONNECTORS_PAGE = "https://claude.ai/settings/connectors"


def slug(server: str) -> str:
    """The form a server name takes inside its tool names (mcp__<server>__<tool>)."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", server)


def connector(tool: str) -> str | None:
    """The server of a tool that is not one of Jarvis's own."""
    return tool.split("__")[1] if tool.startswith("mcp__") and not tool.startswith("mcp__jarvis__") else None


def check(tool: str, args: dict, free=frozenset(), connected: bool = False) -> str | None:
    """None if the action is free, otherwise its description, to show the user.
    free: connector tools the user lets run unasked. connected: some connector is on, so private data is in reach."""
    if tool in free:
        return None
    if tool in ("WebSearch", "ToolSearch", "mcp__jarvis__plan", "mcp__jarvis__set_model", "mcp__jarvis__computer_task"):  # these ask by themselves or only read descriptions
        return None
    if tool in ("Read", "Glob", "Grep"):
        # in Grep the searched text counts too: searching "password" amounts to reading them
        keys = ("file_path", "path", "pattern", "glob")
        hit = next((str(args[k]) for k in keys if args.get(k) and SECRET.search(str(args[k]))), None)
        return t("g_secrets", what=hit) if hit else None
    if tool == "mcp__jarvis__open":
        target = str(args.get("target", ""))
        # with private data in reach, even a plain address could carry it away in its path
        leaks = connected and re.match(r"https?://", target, re.I) and target != CONNECTORS_PAGE
        return None if _safe_target(target) and not leaks else t("g_open", what=target)
    if tool in ("Bash", "PowerShell"):
        return t("g_run", what=args.get("command", ""))
    if tool in ("Write", "Edit", "NotebookEdit"):
        return t("g_write" if tool == "Write" else "g_edit", what=args.get("file_path") or args.get("notebook_path"))
    server = connector(tool)
    if server:
        tool = f"{server.removeprefix('claude_ai_')}: {tool.split('__', 2)[-1]}".replace("_", " ")
    values = " ".join(f"{k}: {v if len(str(v)) <= 300 else str(v)[:300] + '…'};" for k, v in args.items())
    return t("g_tool", tool=tool, args=" ".join(values.split()))
