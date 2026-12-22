import hashlib
import tempfile
import unittest
from pathlib import Path

from jarvis import system, update


def release(tag):
    return {"tag_name": tag, "assets": [{"name": "Jarvis-9-windows-setup.exe", "size": 3, "digest": "sha256:abc",
                                         "browser_download_url": f"https://github.com/{update.REPO}/x.exe"}]}


class Update(unittest.TestCase):
    def test_only_a_higher_tag_is_an_update(self):
        self.assertEqual(update.newer(release("v1.10.0"), "1.9.3")["sha256"], "abc")
        for tag in ("v1.9.3", "v1.2.0", "nightly"):
            self.assertIsNone(update.newer(release(tag), "1.9.3"), tag)

    def test_nothing_unverified_is_downloaded(self):
        info = update.newer(release("v2.0.0"), "1.0.0")
        for bad in ({"sha256": ""}, {"url": "https://example.com/x.exe"}):
            with self.assertRaises(OSError):
                update.download(info | bad, lambda *a: None)

    def test_fetch_checks_the_file_and_reports_progress(self):
        with tempfile.TemporaryDirectory() as d:
            source, target, seen = Path(d) / "a", Path(d) / "b", []
            source.write_bytes(b"abc")
            system.fetch(source.as_uri(), target, lambda done, total: seen.append((done, total)),
                         hashlib.sha256(b"abc").hexdigest())
            self.assertEqual((target.read_bytes(), seen[-1]), (b"abc", (3, 3)))
            with self.assertRaises(OSError):
                system.fetch(source.as_uri(), Path(d) / "c", sha256="0" * 64)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
