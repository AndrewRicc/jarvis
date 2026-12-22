import os
import sys
import tempfile
import unittest
from pathlib import Path

from jarvis.guard import _safe_posix, check

WINDOWS = sys.platform == "win32"
PF = os.environ.get("ProgramFiles", "")


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for n in ("note.txt", "setup.exe", "script.ps1", "doc.PDF"):
            (self.dir / n).write_text("x")

    def tearDown(self):
        self.tmp.cleanup()

    def free(self, tool, **args):
        self.assertIsNone(check(tool, args), (tool, args))

    def asks(self, tool, **args):
        self.assertIsInstance(check(tool, args), str, (tool, args))

    def target(self, target):
        return "mcp__jarvis__open", {"target": str(target)}

    def test_free(self):
        self.free("Read", file_path=str(self.dir / "note.txt"))
        self.free("Glob", pattern="**/*.py")
        self.free("Grep", pattern="def main", path=str(self.dir))
        self.free("WebSearch", query="weather Rome")
        self.free("mcp__jarvis__set_model", model="opus")
        self.free("ToolSearch", query="select:mcp__jarvis__open")
        for t in (self.dir, self.dir / "note.txt", self.dir / "doc.PDF",
                  "https://example.com/page", *(("notepad", "calc") if WINDOWS else ())):
            self.assertIsNone(check(*self.target(t)), t)

    def test_changes_and_commands(self):
        self.asks("Write", file_path="a.txt", content="x")
        self.asks("Edit", file_path="a.txt", old_string="a", new_string="b")
        self.asks("Bash", command="ls")
        self.asks("PowerShell", command="Get-ChildItem")
        self.asks("WebFetch", url="https://example.com")
        self.asks("NewTool")
        self.assertIn("rm -rf x", check("Bash", {"command": "rm -rf x"}))

    def test_secrets(self):
        for p in (r"C:\x\.env", r"C:\x\.ssh\id_rsa", r"C:\x\.aws\credentials",
                  r"C:\x\server.PEM", r"C:\x\password.txt", r"C:\x\.claude\.credentials.json"):
            self.asks("Read", file_path=p)
        self.asks("Grep", pattern="api_key", path=str(self.dir))
        self.asks("Grep", pattern="x", glob="*.env")

    @unittest.skipUnless(WINDOWS, "Windows paths")
    def test_risky_targets(self):
        for t in (self.dir / "setup.exe", self.dir / "script.ps1", self.dir / "missing.txt",
                  "https://example.com/?q=secret", "https://u:p@example.com", "https://example.com/#x",
                  "file:///C:/Windows", "ms-settings:privacy", r"\\server\share",
                  str(self.dir / "note.txt") + ":x.exe", str(self.dir / "setup.exe") + ".",
                  PF + r"\..\Users\x\evil.exe", "cmd", "powershell", "notepad x.txt", ""):
            self.assertIsInstance(check(*self.target(t)), str, t)

    @unittest.skipIf(WINDOWS, "POSIX paths")
    def test_posix_targets(self):
        for n in ("Evil.app", "plain"):
            (self.dir / n).mkdir()
        self.assertTrue(_safe_posix(str(self.dir / "plain"), mac=True))
        self.assertTrue(_safe_posix(str(self.dir / "note.txt"), mac=False))
        self.assertFalse(_safe_posix(str(self.dir / "Evil.app"), mac=True))
        for t in (self.dir / "script.ps1", self.dir / "missing.txt", "//server/share", "relative.txt"):
            self.assertFalse(_safe_posix(str(t), mac=False), t)


if __name__ == "__main__":
    unittest.main()
