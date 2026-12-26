import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis import app, system
from jarvis.brain import Brain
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

    def test_mac_hotkey(self):
        self.assertEqual(system.mac_hotkey("ctrl+alt+j"), (0x1800, 38))
        self.assertEqual(system.mac_hotkey("cmd+shift+space"), (0x300, 49))
        self.assertEqual(system.mac_hotkey("f9"), (0, 101))
        self.assertEqual([system.MAC_KEYS[k] for k in "abqy190op"], [0, 11, 12, 16, 18, 25, 29, 31, 35])

    @unittest.skipUnless(system.WINDOWS, "Windows only")
    def test_portable_needs_the_marker_and_a_packaged_app(self):
        with tempfile.TemporaryDirectory() as d:
            exe = str(Path(d) / "Jarvis.exe")
            self.assertFalse(system.is_portable(True, exe))
            (Path(d) / system.MARKER).touch()
            self.assertTrue(system.is_portable(True, exe))
            self.assertFalse(system.is_portable(False, exe))

    def test_claude_never_uses_the_home_of_the_user(self):
        for portable in (False, True):
            with patch.object(system, "PORTABLE", portable), patch.object(system, "OWN_TEMP", True):
                env = system.claude_env()
            self.assertTrue(Path(env["CLAUDE_CONFIG_DIR"]).is_relative_to(system.DATA))
            self.assertEqual(env["DISABLE_AUTOUPDATER"], "1")
            self.assertTrue(Path(env["CLAUDE_CODE_TMPDIR"]).is_relative_to(system.DATA))
            # programs opened by an installed Jarvis use the normal temporary folder
            self.assertEqual([Path(env[n]).is_relative_to(system.DATA) for n in ("TEMP", "TMP") if n in env], [True] * 2 * portable)

    def test_every_start_of_claude_gets_that_home(self):
        home = system.claude_env()["CLAUDE_CONFIG_DIR"]
        with patch.object(app, "api_key", return_value=None), patch.dict(app.os.environ), \
                patch.object(app.subprocess, "run", side_effect=OSError) as run:
            app.os.environ.pop("ANTHROPIC_API_KEY", None)
            app.claude_connected("claude.exe")
            app.claude_login("claude.exe")
        self.assertEqual([c.kwargs["env"]["CLAUDE_CONFIG_DIR"] for c in run.call_args_list], [home, home])
        self.assertEqual(Brain(None, None).options().env["CLAUDE_CONFIG_DIR"], home)


if __name__ == "__main__":
    unittest.main()
