import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis import system, traces


class Traces(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (patch.object(system, "PORTABLE", True), patch.object(traces, "ON", True),
                  patch.object(traces, "SESSIONS", self.root / "s.txt"),
                  patch.object(traces, "DESKDIVE", self.root / "d.txt"),
                  patch.object(Path, "home", return_value=self.root / "home"),
                  patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local")})):
            p.start()
            self.addCleanup(p.stop)

    def log(self, server, session):
        path = self.root / "local" / "claude-cli-nodejs" / "Cache" / "home" / f"mcp-logs-{server}" / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"debug": "x", "sessionId": session}) + "\n", "utf-8")
        return path

    def test_only_logs_of_jarvis_sessions_are_removed(self):
        mine = traces.new_session()
        shared, own, users = self.log("gmail", mine), self.log("drive", mine), self.log("gmail", "someone-else")
        broken = users.with_name("broken.jsonl")
        broken.write_text("not json", "utf-8")
        traces.clean()
        self.assertEqual([p.exists() for p in (shared, own.parent, users, broken)], [False, False, True, True])

    def test_deskdive_folder_of_the_user_is_kept(self):
        traces.deskdive_folder().mkdir(parents=True)
        traces.before_deskdive()
        traces.clean()
        self.assertTrue(traces.deskdive_folder().exists())

    def test_deskdive_folder_made_by_jarvis_is_removed_once(self):
        traces.before_deskdive()
        traces.deskdive_folder().mkdir(parents=True)
        traces.before_deskdive()  # a second session, or one after a crash
        traces.clean()
        self.assertFalse(traces.deskdive_folder().exists())
        traces.deskdive_folder().mkdir(parents=True)  # the user installs DeskDive later
        traces.clean()
        self.assertTrue(traces.deskdive_folder().exists())

    def test_removal_deletes_only_the_chats_of_jarvis(self):
        mine, home = traces.new_session(), self.root / "claude"
        for name in (mine, "someone-else"):
            for path in (home / "projects" / "p" / f"{name}.jsonl", home / "file-history" / name / "x"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        self.assertEqual(traces.clean(), [])
        self.assertTrue((home / "projects" / "p" / f"{mine}.jsonl").exists())  # not at every exit
        traces.add(traces.SESSIONS, "")  # a damaged list must not match everything
        self.assertEqual(traces.clean(home), [])
        self.assertEqual(sorted(p.name for p in home.glob("*/*")), ["p", "someone-else"])
        self.assertEqual(os.listdir(home / "projects" / "p"), ["someone-else.jsonl"])

    def test_uninstalling_keeps_a_deskdive_set_up_later(self):
        with patch.object(system, "PORTABLE", False):
            traces.before_deskdive()
            (traces.deskdive_folder() / "telemetry").mkdir(parents=True)
            (traces.deskdive_folder() / "config.toml").touch()
            traces.clean()
        self.assertEqual(os.listdir(traces.deskdive_folder()), ["config.toml"])

    def test_nothing_happens_from_source(self):
        with patch.object(traces, "ON", False):
            self.assertIsNone(traces.new_session())
            traces.before_deskdive()
            traces.clean()
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
