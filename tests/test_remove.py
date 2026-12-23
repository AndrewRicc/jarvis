import codecs
import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from jarvis import remove, system


@unittest.skipUnless(system.WINDOWS, "Windows only")
class Remove(unittest.TestCase):
    def test_registry_only_loses_this_copy(self):
        import winreg
        root = winreg.HKEY_CURRENT_USER
        base = "Software\\JarvisTest-" + uuid.uuid4().hex  # a stand-in: the real places are never written
        mine, other = r"D:\x\Jarvis\Jarvis.exe", r"D:\x\Jarvis2\Jarvis.exe"
        count, tray = base + r"\UserAssist\{g}\Count", base + r"\Tray"

        def drop(path):
            for sub in remove._keys(winreg, root, path):
                drop(sub)
            winreg.DeleteKey(root, path)
        self.addCleanup(drop, base)
        for path in (mine, other):
            for key, name in ((base + r"\Mui", path + ".FriendlyAppName"), (base + r"\Compat", path),
                              (count, codecs.encode(path, "rot13")), (base + r"\FeatureUsage\AppSwitched", path)):
                with winreg.CreateKey(root, key) as k:
                    winreg.SetValueEx(k, name, 0, winreg.REG_SZ, "")
            with winreg.CreateKey(root, tray + "\\" + path[5:12].strip("\\")) as k:
                winreg.SetValueEx(k, "ExecutablePath", 0, winreg.REG_SZ, path)
        with patch.multiple(remove, EXPLORER=base, COMPATIBILITY=base + r"\Compat", MUI=base + r"\Mui", TRAY=tray):
            self.assertEqual(remove.registry(Path(r"D:\x\Jarvis")), [])
        for key in (base + r"\Mui", base + r"\Compat", count, base + r"\FeatureUsage\AppSwitched"):
            with winreg.OpenKey(root, key) as k:
                self.assertEqual(winreg.QueryInfoKey(k)[1], 1, key)
                self.assertIn("2", winreg.EnumValue(k, 0)[0])
        self.assertEqual(len(remove._keys(winreg, root, tray)), 1)

    def test_folder_keeps_what_is_not_jarvis(self):
        with tempfile.TemporaryDirectory() as d:
            gone, kept = Path(d) / "a & b %TEMP% 'x'", Path(d) / "kept"
            for folder in (gone, kept):
                (folder / "data" / "sub").mkdir(parents=True)
                for name in (system.MARKER, "Jarvis.exe", "data/sub/x"):
                    (folder / name).touch()
            (kept / "mine.txt").touch()
            jobs = [remove.delete_folder(folder, 999999) for folder in (gone, kept)]
            for job in jobs:
                job.wait(60)
            self.assertFalse(gone.exists())
            self.assertEqual(os.listdir(kept), ["mine.txt"])

    def test_both_copies_of_the_key_are_deleted(self):
        from keyring.backends import Windows
        store = {}

        class Fake(Windows.WinVaultKeyring):  # the real vault is never touched
            def _read_credential(self, target):
                return store.get(target)

            def _set_password(self, target, username, password):
                store[target] = Windows.DecodingCredential(UserName=username, CredentialBlob=password.encode("utf-16"))

            def _delete_password(self, target):
                store.pop(target, None)
        with patch("keyring.core._keyring_backend", Fake()):
            for key in ("first", "second"):
                Fake().set_password("jarvis", "anthropic_api_key", key)
            self.assertEqual(len(store), 2)
            remove.saved_key()
            remove.saved_key()  # nothing saved: no error
        self.assertEqual(store, {})

    def test_a_folder_without_the_marker_is_never_deleted(self):
        with tempfile.TemporaryDirectory() as d, patch.object(subprocess, "Popen") as popen:
            with self.assertRaises(OSError):
                remove.delete_folder(Path(d), 0)
            popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
