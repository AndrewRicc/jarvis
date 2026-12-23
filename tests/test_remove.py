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
    def notes(self, mine, other):
        """Stand-ins for the places where Windows notes programs: the real ones are never written. Returns what is left."""
        import winreg
        root, base = winreg.HKEY_CURRENT_USER, "Software\\JarvisTest-" + uuid.uuid4().hex
        lists = [base + k for k in (r"\Mui", r"\Compat", r"\UserAssist\{g}\Count", r"\FeatureUsage\AppSwitched")]

        def drop(path):
            for sub in remove._keys(winreg, root, path):
                drop(sub)
            winreg.DeleteKey(root, path)
        self.addCleanup(drop, base)
        for number, path in enumerate((mine, other)):
            for key, name in zip(lists, (path + ".FriendlyAppName", path, codecs.encode(path, "rot13"), path)):
                with winreg.CreateKey(root, key) as k:
                    winreg.SetValueEx(k, name, 0, winreg.REG_SZ, "")
            with winreg.CreateKey(root, rf"{base}\Tray\{number}") as k:
                winreg.SetValueEx(k, "ExecutablePath", 0, winreg.REG_SZ, path)
        places = patch.multiple(remove, EXPLORER=base, COMPATIBILITY=lists[1], MUI=lists[0], TRAY=base + r"\Tray")
        places.start()
        self.addCleanup(places.stop)

        def left():
            found = [k[-1] for k in remove._keys(winreg, root, base + r"\Tray")]
            for key in lists:
                with winreg.OpenKey(root, key) as k:
                    names = [winreg.EnumValue(k, i)[0] for i in range(winreg.QueryInfoKey(k)[1])]
                found += [codecs.decode(n, "rot13") if "UserAssist" in key else n for n in names]
            return found
        return left

    def test_registry_only_loses_this_copy(self):
        other = r"D:\x\Jarvis2\Jarvis.exe"
        left = self.notes(r"D:\x\Jarvis\Jarvis.exe", other)
        self.assertEqual(remove.registry(Path(r"D:\x\Jarvis")), [])
        self.assertEqual(left(), ["1", other + ".FriendlyAppName", other, other, other])

    def test_registry_is_cleared_again_after_closing(self):
        with tempfile.TemporaryDirectory() as d:
            folder, other = Path(d) / "Jarvis", str(Path(d) / "Jarvis2" / "Jarvis.exe")
            folder.mkdir()
            (folder / system.MARKER).touch()
            left = self.notes(str(folder / "Jarvis.exe").upper(), other)
            remove.delete_folder(folder, 999999).wait(60)
            self.assertFalse(folder.exists())
            self.assertEqual(left(), ["1", other + ".FriendlyAppName", other, other, other])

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

    def test_uninstalling_signs_out_before_the_rest(self):
        steps = []
        step = lambda name, result=None: lambda *a: steps.append(name) or result
        with patch.object(remove.protect, "unlock", step("unlock")), patch.object(remove, "sign_out", step("sign out")), \
                patch.object(remove, "everything", step("traces", [])), patch.object(remove, "saved_key", step("key")):
            remove.installed()
            self.assertEqual(steps, ["unlock", "sign out", "traces", "key"])
            steps.clear()
            with patch.object(remove, "sign_out", side_effect=OSError):  # it must not stop the uninstaller
                remove.installed()
            self.assertEqual(steps, ["unlock", "traces", "key"])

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
