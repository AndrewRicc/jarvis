import unittest
from unittest import mock

from jarvis import audio
from jarvis.app import Jarvis, key_action, parse_hotkey


class App(unittest.TestCase):
    def test_key_never_starts_two_requests(self):
        self.assertEqual([key_action(s) for s in ("pronto", "parlo", "ascolto", "lavoro", "conferma")],
                         ["listen", "listen", "send", "interrupt", "ignore"])

    def test_old_speech_does_not_reset_a_new_request(self):
        j = Jarvis()
        j.js = lambda *a: None
        j.state = "parlo"

        def interrupted():  # mentre parlava è partita una nuova richiesta
            j.state = "ascolto"
            return True

        with mock.patch.object(audio.player, "busy", interrupted):
            j.follow_speech()
        self.assertEqual(j.state, "ascolto")

    def test_hotkey(self):
        self.assertEqual(parse_hotkey("ctrl+alt+j"), (0x4003, ord("J")))
        self.assertEqual(parse_hotkey("f9"), (0x4000, 0x78))


if __name__ == "__main__":
    unittest.main()
