import json
import re
import unittest

from jarvis import i18n


class Languages(unittest.TestCase):
    def test_every_language_is_complete(self):
        english = i18n.load("en")
        for code in i18n.LANGUAGES:
            strings = i18n.load(code)
            self.assertEqual(set(strings), set(english), code)
            for key, value in strings.items():
                self.assertIs(type(value), type(english[key]), (code, key))
                self.assertEqual(sorted(re.findall(r"{\w+}", json.dumps(value))),
                                 sorted(re.findall(r"{\w+}", json.dumps(english[key]))), (code, key))

    def test_page_uses_known_keys(self):
        page = (i18n.FOLDER.parent / "ui" / "index.html").read_text("utf-8")
        used = set(re.findall(r'data-i18n="(\w+)"', page)) | set(re.findall(r"T_\.(\w+)", page))
        self.assertLessEqual(used, set(i18n.load("en")))


if __name__ == "__main__":
    unittest.main()
