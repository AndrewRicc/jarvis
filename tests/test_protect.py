import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis import app, protect, system


@unittest.skipUnless(system.WINDOWS, "Windows only")
class Protect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (patch.object(system, "PORTABLE", True), patch.object(system, "DATA", self.root),
                  patch.object(protect, "KEY_FILE", self.root / "api_key.bin"),
                  patch.object(protect, "SIGN_IN", self.root / "plain"),
                  patch.object(protect, "LOCKED", self.root / "locked")):
            p.start()
            self.addCleanup(p.stop)

    def test_key_is_not_saved_in_clear(self):
        self.assertIsNone(app.api_key())
        app.store_api_key("sk-ant-x")
        self.assertEqual(app.api_key(), "sk-ant-x")
        self.assertNotIn(b"sk-ant", protect.KEY_FILE.read_bytes())
        app.store_api_key("")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_sign_in_is_encrypted_while_closed(self):
        protect.lock()  # nothing to do before the first sign-in
        protect.SIGN_IN.write_bytes(b"token")
        protect.lock()
        self.assertFalse(protect.SIGN_IN.exists())
        self.assertNotIn(b"token", protect.LOCKED.read_bytes())
        protect.unlock()
        self.assertEqual((protect.SIGN_IN.read_bytes(), protect.LOCKED.exists()), (b"token", False))

    def test_after_a_crash_the_newer_sign_in_wins(self):
        protect.SIGN_IN.write_bytes(b"old")
        protect.lock()
        protect.SIGN_IN.write_bytes(b"new")
        protect.unlock()
        self.assertEqual((protect.SIGN_IN.read_bytes(), protect.LOCKED.exists()), (b"new", False))

    def test_a_sign_in_of_another_computer_is_kept(self):
        protect.LOCKED.write_bytes(b"not for this account")
        protect.KEY_FILE.write_bytes(b"not for this account")
        protect.unlock()
        self.assertEqual((protect.SIGN_IN.exists(), protect.LOCKED.exists()), (False, True))
        self.assertIsNone(protect.read_key())

    def test_a_failed_encryption_does_not_lose_the_sign_in(self):
        protect.SIGN_IN.write_bytes(b"token")
        with patch.object(protect, "encrypt", side_effect=OSError), self.assertRaises(OSError):
            protect.lock()
        self.assertEqual(protect.SIGN_IN.read_bytes(), b"token")

    def test_folder_is_closed_to_other_accounts(self):
        folder = self.root / "chats"
        folder.mkdir()
        (folder / "old").touch()
        if not protect.restrict(folder):
            self.skipTest("this drive has no permissions, or is external")
        (folder / "new").write_text("x")
        for path in (folder, folder / "old", folder / "new"):
            acl = subprocess.run(["icacls", str(path)], capture_output=True, text=True, errors="replace").stdout
            self.assertEqual(acl.count(":("), 3, acl)

    def test_external_drives_are_left_alone(self):
        with patch.object(protect, "_internal_drive", return_value=False), patch.object(subprocess, "run") as run:
            self.assertFalse(protect.restrict(self.root / "x"))
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
