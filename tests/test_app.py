import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from jarvis import audio, computer, i18n, system
from jarvis.app import DEFAULTS, Api, Jarvis, key_action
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

    def test_updates_are_only_announced_at_first(self):
        self.assertEqual(DEFAULTS["updates"], "manual")

    def test_a_second_click_does_not_download_twice(self):
        j, started = Jarvis(), []
        j.js, j.save, j.brain = lambda *a: None, lambda **values: j.settings.update(values), mock.Mock(granted=False)
        api = Api(j)
        with tempfile.TemporaryDirectory() as d:
            claude = Path(d) / "claude.exe"

            def download(progress):
                started.append(1)
                time.sleep(0.2)
                claude.touch()

            with mock.patch.object(system, "download_cli", download), mock.patch.object(system, "user_cli", lambda: ""), \
                    mock.patch.object(system, "claude_cli", lambda choice="": str(claude) if claude.is_file() else ""), \
                    mock.patch("jarvis.app.asyncio.run_coroutine_threadsafe"):
                clicks = [threading.Thread(target=api.set_claude, args=("private",)) for _ in range(2)]
                for c in clicks:
                    c.start()
                for c in clicks:
                    c.join()
        self.assertEqual(started, [1])

    def test_the_page_offers_to_connect_claude_only_while_needed(self):
        j, sent = Jarvis(), []
        j.js, j.speak, j.view = lambda *a: sent.append(a), lambda text: None, mock.Mock()
        j.win.place = lambda *a, **k: None

        def ask(reply):
            def run(coroutine, loop):
                coroutine.close()
                return mock.Mock(result=lambda: reply)
            with mock.patch.object(audio, "listen", return_value="hi"), \
                    mock.patch("asyncio.run_coroutine_threadsafe", run), \
                    mock.patch("jarvis.app.claude_connected", return_value=True):
                j.turn(None)
                time.sleep(0.1)
            return [a[1] for a in sent if a[0] == "connected"]

        self.assertEqual(ask("Good evening."), [])
        self.assertEqual(ask(i18n.t("err_login")), [False])
        self.assertEqual(ask("Good evening."), [False, True])

    def test_an_abandoned_sign_in_keeps_the_key(self):
        j = Jarvis()
        j.js, j.brain = lambda *a: None, mock.Mock(granted=False)
        for done, kept in ((False, True), (True, False)):
            with mock.patch("jarvis.app.claude_login"), mock.patch("jarvis.app.signed_in", return_value=done), \
                    mock.patch("jarvis.app.api_key", return_value="sk-ant-x"), \
                    mock.patch("jarvis.app.asyncio.run_coroutine_threadsafe"), \
                    mock.patch("jarvis.app.store_api_key") as store:
                Api(j).claude_login()
            self.assertEqual(store.called, not kept)

    def test_claude_cannot_change_account_while_driving_the_screen(self):
        j = Jarvis()
        j.js, j.brain, j.save = lambda *a: None, mock.Mock(granted=True), mock.Mock()
        with mock.patch("jarvis.app.claude_login") as login, mock.patch("jarvis.app.store_api_key") as store, \
                mock.patch("jarvis.app.claude_connected", return_value=True):
            api = Api(j)
            api.claude_login(), api.set_api_key("sk-ant-x"), api.set_claude("system")
        self.assertFalse(login.called or store.called or j.save.called)

    def test_which_claude_code_is_in_use(self):
        j = Jarvis()
        own, user = "own", "user"
        for choice, has_own, has_user, program, picked in (
                ("", False, True, "system", False),  # first run: ask
                ("", True, True, "private", True), ("private", True, False, "private", True),
                ("private", False, True, "system", False), ("system", True, True, "system", True),
                ("system", True, False, "private", False), ("", False, False, "", False)):
            j.settings["claude"] = choice
            mine, theirs = own if has_own else "", user if has_user else ""
            with mock.patch.object(system, "user_cli", lambda: theirs), mock.patch.object(
                    system, "claude_cli", lambda c="": (theirs or mine) if c == "system" else (mine or theirs)):
                info = Api(j).claude_info()
            self.assertEqual((info["program"], info["picked"], info["own"]), (program, picked, has_own), (choice, has_own, has_user))

    def test_computer_control_downloads_one_at_a_time(self):
        j, running, most = Jarvis(), [], []
        j.js, j.save, j.brain = lambda *a: None, lambda **values: None, mock.Mock(granted=False)

        def download(progress):
            running.append(1)
            most.append(len(running))
            time.sleep(0.1)
            running.pop()

        with mock.patch.object(computer, "download", download):
            api = Api(j)
            clicks = [threading.Thread(target=api.set_computer, args=(True,)) for _ in range(3)]
            for c in clicks:
                c.start()
            for c in clicks:
                c.join()
        self.assertEqual(most, [1, 1, 1])

    def test_full_screen_returns_after_a_request_unless_something_was_opened(self):
        for tool, stays_bar in (("Read", False), ("mcp__jarvis__open", True)):
            j = Jarvis()
            j.js, j.speak, j.view = lambda *a: None, lambda text: None, mock.Mock()
            j.win.place = lambda bar, animate=True, tall=False: setattr(j.win, "is_bar", bar)

            def work(coroutine, loop):
                coroutine.close()
                j.win.is_bar = True  # a tool shrank the window
                with mock.patch("threading.Thread"):
                    j.on_event("tool", tool)
                return mock.Mock(result=lambda: "done")

            with mock.patch.object(audio, "listen", return_value="hi"), \
                    mock.patch("asyncio.run_coroutine_threadsafe", work):
                j.turn(None)
            self.assertEqual(j.win.is_bar, stays_bar, tool)

    def test_hotkey(self):
        self.assertEqual(parse_hotkey("ctrl+alt+j"), (0x4003, ord("J")))
        self.assertEqual(parse_hotkey("f9"), (0x4000, 0x78))
        self.assertEqual(pynput_hotkey("ctrl+alt+j"), "<ctrl>+<alt>+j")
        self.assertEqual(pynput_hotkey("win+f9"), "<cmd>+<f9>")


if __name__ == "__main__":
    unittest.main()
