import os
import tempfile
import unittest
from pathlib import Path

from jarvis.guard import check

PF = os.environ["ProgramFiles"]


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for n in ("nota.txt", "installa.exe", "script.ps1", "doc.PDF"):
            (self.dir / n).write_text("x")

    def tearDown(self):
        self.tmp.cleanup()

    def free(self, tool, **args):
        self.assertIsNone(check(tool, args), (tool, args))

    def asks(self, tool, **args):
        self.assertIsInstance(check(tool, args), str, (tool, args))

    def apri(self, target):
        return "mcp__jarvis__apri", {"target": str(target)}

    def test_free(self):
        self.free("Read", file_path=str(self.dir / "nota.txt"))
        self.free("Glob", pattern="**/*.py")
        self.free("Grep", pattern="def main", path=str(self.dir))
        self.free("WebSearch", query="meteo Roma")
        self.free("ToolSearch", query="select:mcp__jarvis__apri")
        for t in (self.dir, self.dir / "nota.txt", self.dir / "doc.PDF",
                  "https://example.com/pagina", "notepad", "calc"):
            self.assertIsNone(check(*self.apri(t)), t)

    def test_changes_and_commands(self):
        self.asks("Write", file_path="a.txt", content="x")
        self.asks("Edit", file_path="a.txt", old_string="a", new_string="b")
        self.asks("Bash", command="ls")
        self.asks("PowerShell", command="Get-ChildItem")
        self.asks("WebFetch", url="https://example.com")
        self.asks("StrumentoNuovo")
        self.assertIn("rm -rf x", check("Bash", {"command": "rm -rf x"}))

    def test_secrets(self):
        for p in (r"C:\x\.env", r"C:\x\.ssh\id_rsa", r"C:\x\.aws\credentials",
                  r"C:\x\server.PEM", r"C:\x\password.txt", r"C:\x\.claude\.credentials.json"):
            self.asks("Read", file_path=p)
        self.asks("Grep", pattern="api_key", path=str(self.dir))
        self.asks("Grep", pattern="x", glob="*.env")

    def test_risky_targets(self):
        for t in (self.dir / "installa.exe", self.dir / "script.ps1", self.dir / "manca.txt",
                  "https://example.com/?q=segreto", "https://u:p@example.com", "https://example.com/#x",
                  "file:///C:/Windows", "ms-settings:privacy", r"\\server\condivisa",
                  str(self.dir / "nota.txt") + ":x.exe", str(self.dir / "installa.exe") + ".",
                  PF + r"\..\Users\x\evil.exe", "cmd", "powershell", "notepad x.txt", ""):
            self.assertIsInstance(check(*self.apri(t)), str, t)


if __name__ == "__main__":
    unittest.main()
