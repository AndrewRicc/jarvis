import threading
import unittest
from unittest import mock

import numpy as np
import sounddevice as sd

from jarvis import audio, i18n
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
        self.assertEqual(long, ("Una frase di prova piuttosto lunga. " * 40).strip())  # read in full

    def test_long_reply_is_read_piece_by_piece(self):
        text = "Una frase di prova piuttosto lunga. " * 40
        parts = audio.pieces(text.strip())
        self.assertEqual(" ".join(parts), text.strip())
        self.assertLess(len(parts[0]), 200)
        self.assertTrue(all(len(p) < 400 for p in parts))

        def fake(part, voice):
            return np.ones((100, 1), dtype=np.int16), 24000

        with mock.patch.object(audio, "synthesize", fake), mock.patch.object(audio.Player, "play"):
            audio.say(text, "x")
            for t in threading.enumerate():
                if t is not threading.current_thread():
                    t.join(2)
        self.assertEqual((len(audio.player.data), audio.player.pending), (100 * len(parts), False))

    def test_player_waits_for_the_next_piece(self):
        player, out = audio.Player(), np.ones((8, 1), dtype=np.int16)
        loaded = player.load(np.ones((4, 1), dtype=np.int16), 24000, pending=True)
        player._feed(out, 8)  # ran out: silence, and playback goes on
        self.assertEqual(out[4:].max(), 0)
        self.assertTrue(player.append(loaded, np.ones((4, 1), dtype=np.int16), 24000, False))
        with self.assertRaises(sd.CallbackStop):
            player._feed(out, 8)
        self.assertFalse(player.append(loaded - 1, None, 0, False))

    def test_is_yes(self):
        for yes in ("Sì.", "si", "Confermo!", "sì, confermo", "Va bene.", "Procedi"):
            self.assertTrue(is_yes(yes), yes)
        for no in ("no", "", "sì ma aspetta", "non confermo"):
            self.assertFalse(is_yes(no), no)


if __name__ == "__main__":
    unittest.main()
