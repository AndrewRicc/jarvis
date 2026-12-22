import unittest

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


if __name__ == "__main__":
    unittest.main()
