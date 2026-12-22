import unittest
from unittest import mock

from jarvis import audio
from jarvis.app import Jarvis, key_action
from jarvis.system import parse_hotkey, pynput_hotkey


class App(unittest.TestCase):
    def test_key_never_starts_two_requests(self):
        self.assertEqual([key_action(s) for s in ("idle", "speaking", "listening", "working", "confirming")],
                         ["listen", "listen", "send", "interrupt", "ignore"])

    def test_old_speech_does_not_reset_a_new_request(self):
        j = Jarvis()
        j.js = lambda *a: None
        j.state = "speaking"

        def interrupted():  # a new request started while it was talking
            j.state = "listening"
            return True

        with mock.patch.object(audio.player, "busy", interrupted):
            j.follow_speech()
        self.assertEqual(j.state, "listening")

    def test_reopening_restarts_the_idle_timer(self):
        j = Jarvis()
        j.view, j.in_setup, j.hidden = mock.Mock(), False, True
        j.settings["autohide"], j.active = 30, 0  # idle for ages
        j.show(False)
        self.assertFalse(j.idle_too_long())
        j.active -= 31
        self.assertTrue(j.idle_too_long())
        j.settings["autohide"] = 0  # never
        self.assertFalse(j.idle_too_long())

    def test_hotkey(self):
        self.assertEqual(parse_hotkey("ctrl+alt+j"), (0x4003, ord("J")))
        self.assertEqual(parse_hotkey("f9"), (0x4000, 0x78))
        self.assertEqual(pynput_hotkey("ctrl+alt+j"), "<ctrl>+<alt>+j")
        self.assertEqual(pynput_hotkey("win+f9"), "<cmd>+<f9>")


if __name__ == "__main__":
    unittest.main()
