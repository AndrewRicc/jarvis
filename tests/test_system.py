import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from jarvis import app, system
from jarvis.system import pick_wheel

FILES = [{"filename": f"claude_agent_sdk-1-py3-none-{tag}"} for tag in
         ("macosx_11_0_arm64.whl", "macosx_11_0_x86_64.whl", "manylinux_2_17_aarch64.whl",
          "manylinux_2_17_x86_64.whl", "win_amd64.whl", "win_arm64.whl")] + [{"filename": "claude_agent_sdk-1.tar.gz"}]


class System(unittest.TestCase):
    def test_wheel_matches_the_computer(self):
        for system, machine, end in (("win32", "AMD64", "win_amd64.whl"), ("win32", "ARM64", "win_arm64.whl"),
                                     ("linux", "x86_64", "_x86_64.whl"), ("darwin", "arm64", "macosx_11_0_arm64.whl")):
            name = pick_wheel(FILES, system, machine)["filename"]
            self.assertTrue(name.endswith(end), name)
        self.assertIn("manylinux", pick_wheel(FILES, "linux", "x86_64")["filename"])

    @unittest.skipUnless(system.WINDOWS, "Windows only")
    def test_portable_needs_the_marker_and_a_packaged_app(self):
        with tempfile.TemporaryDirectory() as d:
            exe = str(Path(d) / "Jarvis.exe")
            self.assertFalse(system.is_portable(True, exe))
            (Path(d) / system.MARKER).touch()
            self.assertTrue(system.is_portable(True, exe))
            self.assertFalse(system.is_portable(False, exe))

    def test_portable_claude_stays_in_the_folder(self):
        self.assertEqual(system.claude_env(), {})
        with patch.object(system, "PORTABLE", True), patch.object(system, "own_home", True):
            env = system.claude_env()
            for name in ("CLAUDE_CONFIG_DIR", "TEMP", "TMP"):
                self.assertTrue(Path(env[name]).is_relative_to(system.DATA), name)

    def test_installed_private_claude_has_its_own_home(self):
        with patch.object(system, "own_home", True):
            env = system.claude_env()
        self.assertTrue(Path(env["CLAUDE_CONFIG_DIR"]).is_relative_to(system.DATA))
        self.assertNotIn("TEMP", env)

    def test_choosing_claude_decides_where_it_keeps_its_data(self):
        saved = {}
        jarvis = SimpleNamespace(cli=lambda: "private.exe", save=saved.update, loop=None,
                                 brain=SimpleNamespace(reset=lambda: None))
        with patch.object(system, "own_home", False), patch.object(system, "user_cli", return_value="system.exe"), \
                patch.object(app.asyncio, "run_coroutine_threadsafe"):
            for choice, portable, own in (("private", False, True), ("system", False, False), ("system", True, True)):
                with patch.object(system, "PORTABLE", portable):
                    self.assertEqual(app.Api(jarvis).set_claude(choice), "")
                self.assertEqual((saved["claude"], system.own_home), (choice, own))


if __name__ == "__main__":
    unittest.main()
