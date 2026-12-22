import threading
import unittest
from unittest import mock

import numpy as np

from jarvis import i18n
from jarvis.audio import BLOCK, capture, input_devices, is_yes, listen, speakable


class Audio(unittest.TestCase):
    def setUp(self):
        i18n.use("it")

    def tearDown(self):
        i18n.use("en")

    def test_silence_sends_nothing(self):
        blocks = [np.zeros(BLOCK, dtype="float32")] * 100
        self.assertEqual(capture(blocks, threading.Event()), "")

    def test_listen_reads_the_stream(self):
        class Stream:
            def __init__(self, callback, **_):
                self.callback = callback

            def __enter__(self):
                for _ in range(100):
                    self.callback(np.zeros((BLOCK, 1), dtype="float32"))

            def __exit__(self, *_):
                pass

        with mock.patch("sounddevice.InputStream", Stream):
            self.assertEqual(listen(lambda t: None, threading.Event()), "")

    def test_input_devices(self):
        devices = [{"name": n, "max_input_channels": c} for n, c in
                   (("Driver primario", 2), ("Webcam", 1), ("Cuffie", 0))]
        apis = [{"name": "MME", "devices": [0]}, {"name": "Windows DirectSound", "devices": [0, 1, 2]}]
        self.assertEqual(input_devices(devices, apis, windows=True), {"Webcam": 1})
        self.assertEqual(input_devices(devices, apis, windows=False), {"Driver primario": 0, "Webcam": 1})

    def test_speakable(self):
        out = speakable("Fatto: `dir C:\\x` e ```py\nprint(1)\n``` in C:\\Users\\a\\b.txt **ecco**")
        self.assertNotIn("print", out)
        self.assertNotIn("Users", out)
        self.assertIn("ecco", out)
        long = speakable("Una frase di prova piuttosto lunga. " * 40)
        self.assertLess(len(long), 400)
        self.assertIn("a schermo", long)

    def test_is_yes(self):
        for yes in ("Sì.", "si", "Confermo!", "sì, confermo", "Va bene.", "Procedi"):
            self.assertTrue(is_yes(yes), yes)
        for no in ("no", "", "sì ma aspetta", "non confermo"):
            self.assertFalse(is_yes(no), no)


if __name__ == "__main__":
    unittest.main()
