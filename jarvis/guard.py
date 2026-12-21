"""Decide quali azioni di Claude richiedono il tuo sì. Tutto ciò che non è elencato qui lo richiede."""
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

SECRET = re.compile(r"(\.env\b|\.ssh|\.aws|id_rsa|id_ed25519|\.pem\b|\.key\b|\.pfx\b|\.kdbx\b|"
                    r"credential|passw|secret|token|api[_-]?key)", re.I)
DOCUMENTS = {".txt", ".md", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".csv", ".png", ".jpg",
             ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".mp4", ".mkv"}
# programmi di Windows che si aprono per nome; niente shell né interpreti
APPS = {"notepad", "calc", "mspaint", "explorer", "taskmgr", "snippingtool"}


def _safe_target(target: str) -> bool:
    if target.lower() in APPS:
        return True
    if re.match(r"https?://", target, re.I):
        u = urlsplit(target)
        return not (u.query or u.fragment or "@" in u.netloc or "?" in target or "#" in target)
    # solo percorsi con lettera di unità: niente UNC, protocolli o flussi alternativi (file.txt:x.exe)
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


def check(tool: str, args: dict) -> str | None:
    """None se l'azione è libera, altrimenti la sua descrizione, da sottoporre all'utente."""
    if tool in ("WebSearch", "ToolSearch", "mcp__jarvis__piano"):  # ToolSearch carica solo descrizioni; il piano chiede da sé
        return None
    if tool in ("Read", "Glob", "Grep"):
        # in Grep anche il testo cercato conta: cercare "password" equivale a leggerle
        keys = ("file_path", "path", "pattern", "glob")
        hit = next((str(args[k]) for k in keys if args.get(k) and SECRET.search(str(args[k]))), None)
        return f"leggere dati riservati: {hit}" if hit else None
    if tool == "mcp__jarvis__apri":
        target = str(args.get("target", ""))
        return None if _safe_target(target) else f"aprire: {target}"
    if tool in ("Bash", "PowerShell"):
        return f"eseguire il comando: {args.get('command', '')}"
    if tool in ("Write", "Edit", "NotebookEdit"):
        verb = "scrivere" if tool == "Write" else "modificare"
        return f"{verb} il file {args.get('file_path') or args.get('notebook_path')}"
    return f"usare lo strumento {tool} con: {args}"
