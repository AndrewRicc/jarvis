import os
import tempfile
import unittest
from pathlib import Path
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
        with patch.object(system, "PORTABLE", True):
            env = system.claude_env()
            for name in ("CLAUDE_CONFIG_DIR", "TEMP", "TMP"):
                self.assertTrue(Path(env[name]).is_relative_to(system.DATA), name)
            self.assertEqual(system.user_cli(), "")

    def test_portable_key_is_a_file(self):
        with tempfile.TemporaryDirectory() as d, patch.object(system, "PORTABLE", True), \
                patch.object(app, "KEY_FILE", Path(d) / "api_key.txt"):
            self.assertIsNone(app.api_key())
            app.store_api_key("sk-ant-x")
            self.assertEqual(app.api_key(), "sk-ant-x")
            app.store_api_key("")
            self.assertEqual(os.listdir(d), [])


if __name__ == "__main__":
    unittest.main()
