"""Jarvis: window, global hotkey, tray icon and the request cycle."""
import asyncio
import ctypes
import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

from . import audio, computer, i18n, protect, remove, system, traces, update
from .brain import MODEL_NAME, Brain
from .guard import CONNECTORS_PAGE
from .system import DATA, FROZEN, MAC, WINDOWS

SETTINGS = DATA / "settings.json"
DEFAULTS = {"language": "en", "style": "reactor", "color": "cyan", "hotkey": "ctrl+alt+j",
            "voice": "", "microphone": "", "setup_done": False,
            "claude": "", "close": "tray",
            "autohide": 0, "model": "", "updates": "manual",
            "connectors": [], "connectors_read": [], "computer": False}  # autohide: idle seconds, 0 = never
UPDATE_EVERY = 6 * 3600
KEYCHAIN = ("jarvis", "anthropic_api_key")


def load_settings() -> dict:
    try:
        return DEFAULTS | json.loads(SETTINGS.read_text("utf-8"))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def api_key() -> str | None:
    if system.PORTABLE:
        return protect.read_key()
    try:
        import keyring
        return keyring.get_password(*KEYCHAIN)
    except Exception as e:  # no keychain on this system
        print(f"Keychain unavailable: {e}", file=sys.stderr)
        return None


def store_api_key(key: str):
    """Save the key, or forget it if empty."""
    if system.PORTABLE:
        return protect.store_key(key)
    import keyring
    if key:
        keyring.set_password(*KEYCHAIN, key)
    else:
        keyring.delete_password(*KEYCHAIN)


def claude_connected(cli: str) -> bool:
    return bool(cli and (api_key() or os.environ.get("ANTHROPIC_API_KEY"))) or signed_in(cli)


def signed_in(cli: str) -> bool:
    if not cli:
        return False
    try:
        out = subprocess.run([cli, "auth", "status"], capture_output=True, encoding="utf-8",
                             timeout=30, creationflags=system.NO_WINDOW, env=os.environ | system.claude_env())
        return json.loads(out.stdout).get("loggedIn") is True
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def claude_login(cli: str):
    """Run the sign-in of the unmodified Claude Code: Jarvis never sees passwords or tokens."""
    # on Windows its own console shows, so a code can be pasted if the browser asks for it
    # shortcut: elsewhere it runs without a terminal; if the browser callback fails, use an API key
    flags = subprocess.CREATE_NEW_CONSOLE if WINDOWS else 0
    try:
        subprocess.run([cli, "auth", "login"], timeout=300, creationflags=flags, env=os.environ | system.claude_env())
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"Sign-in failed: {e}", file=sys.stderr)


def pick(options: list[str], last: list[str]) -> str:
    """Random, never the same one twice in a row."""
    choice = random.choice([o for o in options if o not in last])
    last[:] = [o for o in last if o not in options] + [choice]
    return choice


def key_action(state: str) -> str:
    """What the hotkey does: never two requests at once."""
    return {"listening": "send", "working": "interrupt", "confirming": "ignore"}.get(state, "listen")


BAR, TALL = 170, 380  # heights of the small window: at rest, and while asking for consent


class Window:
    """Switch between full screen and bar, animated with SetWindowPos."""

    def __init__(self, view):
        self.is_bar = False
        self.tall = False  # the bar grows while it asks for consent
        self.view = view  # function returning the pywebview window
        self.moved = {}  # where the user left the window, per mode: left and bottom edge

    def hwnd(self):
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = ctypes.c_void_p
        return user32.FindWindowW(None, "Jarvis")

    def rect(self, bar: bool, tall: bool = False):
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        area = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # work area
        w, h = area.right - area.left, area.bottom - area.top
        if not bar:
            return area.left, area.top, w, h
        scale = user32.GetDpiForWindow(self.hwnd()) / 96
        bw, bh = min(int(900 * scale), w - 40), min(int((TALL if tall else BAR) * scale), h - 32)
        return area.left + (w - bw) // 2, area.bottom - bh - int(16 * scale), bw, bh

    def place(self, bar: bool, animate=True, tall=False):
        if not WINDOWS:
            return self.place_portable(bar, tall)
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hwnd, end = self.hwnd(), self.rect(bar, tall)
        now = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(now))
        start = (now.left, now.top, now.right - now.left, now.bottom - now.top)
        # the bottom edge stays where it is, so the bar grows upwards
        left, bottom = start[0], start[1] + start[3]
        if bar != self.is_bar:
            self.moved[self.is_bar] = (left, bottom)
            left, bottom = self.moved.get(bar, (end[0], end[1] + end[3]))
        end = (left, max(0, bottom - end[3]), *end[2:])
        self.is_bar, self.tall = bar, tall
        order = -1 if bar else -2  # the bar stays on top of your work
        steps = 24 if animate and start != end else 1
        for i in range(1, steps + 1):
            x = i / steps
            x = 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2  # ease-in-out
            pos = [round(a + (b - a) * x) for a, b in zip(start, end)]
            user32.SetWindowPos(hwnd, wintypes.HWND(order), *pos, 0x10)  # does not steal focus
            time.sleep(0.016)


    def place_portable(self, bar: bool, tall=False):
        import webview
        screen, view = webview.screens[0], self.view()
        self.is_bar, self.tall = bar, tall
        width, height = (min(900, screen.width - 40), TALL if tall else BAR) if bar else (screen.width, screen.height)
        view.resize(width, height)
        view.move((screen.width - width) // 2, screen.height - height - 60 if bar else 0)
        view.on_top = bar


class Jarvis:
    def __init__(self):
        self.settings = load_settings()
        i18n.use(self.settings["language"])
        self.in_setup = not self.settings["setup_done"]
        self.services = False
        self.state = "idle"
        self.win = Window(lambda: self.view)
        self.view = None  # pywebview window
        self.loop = asyncio.new_event_loop()
        self.brain = Brain(self.confirm, self.on_event, api_key, self.cli, lambda: self.settings["model"],
                           lambda: (self.settings["connectors"], self.settings["connectors_read"]),
                           lambda: computer.EXE if self.settings["computer"] and computer.EXE.is_file() else None)
        self.icon = None
        self.update = {"state": "current", "version": "", "done": 0, "total": 0}
        self.release = None  # the newer release found
        self.installer = None  # downloaded and verified
        self.updating = threading.Lock()
        self.quitting = False
        self.stop = threading.Event()
        self.answer: bool | None = None
        self.dropped: list[str] = []
        self.active = time.monotonic()
        self.hidden = False
        self.in_settings = False
        self.connected = True  # until a check says otherwise
        self.opened = False  # this request put something on screen: stay a bar, out of its way
        self.turn_id = 0  # a turn superseded by a newer one must not touch the state
        self.asked: list[str] = []
        self.asking = asyncio.Lock()

    # ---- interface
    def js(self, fn, *args):
        self.view.evaluate_js(f"ui.{fn}({','.join(json.dumps(a) for a in args)})")

    def set_state(self, state):
        self.state = state
        self.active = time.monotonic()
        self.js("state", state)

    def voice(self) -> str:
        return self.settings["voice"] or audio.VOICES[i18n.lang][0]

    def cli(self) -> str:
        return system.claude_cli(self.settings["claude"])

    def close(self):
        """The window's close button, and Alt+F4."""
        if self.in_setup or self.settings["close"] == "quit":
            self.quit()
        else:
            self.hide()

    def quit(self):
        self.quitting = True
        if self.icon:
            self.icon.stop()
        self.view.destroy()

    def on_closing(self):
        if self.quitting or self.in_setup or self.settings["close"] == "quit":
            self.quitting = True
            if self.icon:
                self.icon.stop()
            return True
        threading.Thread(target=self.hide, daemon=True).start()  # calling back here would deadlock the window
        return False

    def save(self, **values):
        self.settings.update(values)
        SETTINGS.write_text(json.dumps(self.settings, indent=2, ensure_ascii=False), "utf-8")

    def show(self, bar: bool, tall=False):
        if self.hidden:
            self.view.show() if WINDOWS else self.view.restore()
            self.hidden = False
        self.touch_time()  # otherwise the idle timer hides it again at once
        tall = bar and (tall or self.state == "confirming")  # a tool event must not shrink an open question
        if bar != self.win.is_bar or tall != self.win.tall:
            if bar != self.win.is_bar:
                self.js("bar", bar)
            self.win.place(bar, tall=tall)

    def set_connected(self, connected: bool) -> bool:
        """The page offers to connect Claude while it is not."""
        self.connected = connected
        self.js("connected", connected)
        return connected

    def check_claude(self) -> bool:
        return self.set_connected(claude_connected(self.cli()))

    def touch_time(self):
        self.active = time.monotonic()

    def hide(self):
        self.view.hide() if WINDOWS else self.view.minimize()  # no tray outside Windows
        self.hidden = True

    def speak(self, text):
        if audio.say(text, self.voice()):
            self.set_state("speaking")
            self.follow_speech()

    def follow_speech(self):
        self.js("speech", "playing")
        while self.state == "speaking" and audio.player.busy():
            time.sleep(0.1)
        self.js("speech", "ended")
        if self.state == "speaking":
            self.set_state("idle")

    def replay(self):
        audio.player.play()
        self.follow_speech()

    def toggle_speech(self):
        """The voice button: pause, resume, replay."""
        if self.state == "speaking" and audio.player.paused:
            audio.player.resume()
            self.js("speech", "playing")
        elif self.state == "speaking":
            audio.player.pause()
            self.js("speech", "paused")
        elif self.state == "idle" and audio.player.data is not None:
            self.set_state("speaking")
            threading.Thread(target=self.replay, daemon=True).start()

    # ---- request cycle
    def on_key(self):
        if self.in_setup:
            return
        action = key_action(self.state)
        if action == "send":
            self.stop.set()
        elif action == "interrupt":
            asyncio.run_coroutine_threadsafe(self.brain.interrupt(), self.loop)
        elif action == "listen":
            audio.hush()
            chosen = system.selected_file()
            self.state = "listening"  # set right away, so a second keypress cannot start another turn
            threading.Thread(target=self.turn, args=(chosen,), daemon=True).start()

    def turn(self, chosen):
        self.turn_id += 1
        mine = self.turn_id
        try:
            self.stop.clear()
            self.opened = False
            self.show(self.win.is_bar and not self.hidden)
            self.js("heard", "")
            self.js("reply", "")
            self.set_state("listening")
            text = audio.listen(lambda t: self.js("heard", t), self.stop, self.settings["microphone"])
            if self.state != "listening":
                return
            if not text:
                self.js("reply", i18n.t("heard_nothing"))
                return
            self.js("heard", text)
            self.js("log", i18n.t("request_log", text=text))
            self.js("history", "me", text)
            files = "; ".join(filter(None, [chosen, *self.dropped]))
            self.dropped = []
            if files:
                text += f"\n[Selected file: {files}]"
            self.set_state("working")
            reply = asyncio.run_coroutine_threadsafe(self.brain.ask(text), self.loop).result()
            self.js("reply", reply)
            self.js("history", "jarvis", reply)
            if reply == i18n.t("err_login"):
                self.set_connected(False)
            elif not self.connected:
                threading.Thread(target=self.check_claude, daemon=True).start()
            self.speak(reply)
        except Exception as e:  # no microphone, missing voice...
            self.show(False)
            self.js("reply", i18n.t("error", e=e))
        finally:
            if mine == self.turn_id and self.state in ("listening", "working"):
                self.set_state("idle")
            # only Jarvis makes itself a bar, so it is Jarvis that goes back to full screen
            if mine == self.turn_id and self.state == "idle" and not (self.opened or self.hidden):
                self.show(False)

    def on_event(self, kind, name):
        if kind == "computer" or name == "mcp__jarvis__open":
            self.opened = True
        if kind == "computer":  # keep it in sight while the computer is being driven
            self.js("reply", i18n.t("computer_running", key=self.settings["hotkey"]))
            threading.Thread(target=self.show, args=(True,), daemon=True).start()
        if kind == "tool" and name not in ("WebSearch", "mcp__jarvis__plan"):
            self.js("log", i18n.t("using_log", name=name.split("__")[-1]))
            threading.Thread(target=self.show, args=(True,), daemon=True).start()

    async def confirm(self, question: str, summary: str = "") -> bool:
        async with self.asking:  # two actions at once: one question at a time
            return await asyncio.to_thread(self._confirm, question, summary)

    def _confirm(self, question, summary=""):
        self.answer = None
        self.stop.clear()
        actions = question.split("\n")
        self.show(True, tall=True)  # never full screen: long requests scroll
        intro = [summary] if summary else []
        self.js("ask", "\n\n".join(intro + [pick(i18n.t("ask_text"), self.asked), "\n".join("• " + a for a in actions)]))
        self.set_state("confirming")  # buttons work even while Jarvis is talking
        spoken = " ".join(intro + [pick(i18n.t("ask_voice"), self.asked)])
        time.sleep(audio.say(spoken, self.voice()) + 0.2)
        limit = threading.Timer(30, self.stop.set)
        limit.start()
        try:
            while self.answer is None and not self.stop.is_set():
                heard = audio.listen(lambda t: self.js("heard", t), self.stop, self.settings["microphone"])
                if heard and self.answer is None:
                    self.answer = audio.is_yes(heard)
        finally:
            limit.cancel()
            self.js("answered")
            self.set_state("working")
            self.show(True)
        return self.answer is True

    # ---- startup
    def start(self):
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        threading.Thread(target=system.wait_for_show, args=(lambda: self.show(False),), daemon=True).start()
        self.win.place(False, animate=False)
        if WINDOWS:
            corners = ctypes.c_int(2)  # rounded corners
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.win.hwnd(), 33, ctypes.byref(corners), 4)
        self.refresh()
        from webview.dom import DOMEventHandler
        body = self.view.dom.document.events
        body.dragover += DOMEventHandler(lambda e: None, prevent_default=True)
        body.drop += DOMEventHandler(self.on_drop, prevent_default=True)
        if self.in_setup:
            self.run_setup()
        else:
            self.start_services()
            self.greet()

    def refresh(self):
        """Send texts and look to the page."""
        self.js("strings", i18n.strings | {"hotkey": self.settings["hotkey"]}, i18n.lang)
        self.js("look", self.settings["style"], self.settings["color"])
        self.js("window", self.settings["close"], self.settings["autohide"])
        self.js("model", self.settings["model"])
        self.js("removable", system.PORTABLE)
        self.js("updatePrefs", self.settings["updates"], update.VERSION, update.CAN_APPLY)
        self.push_update()

    def run_setup(self):
        self.in_setup = True
        self.js("setup", {code: i18n.load(code)["language_name"] for code in i18n.LANGUAGES})

    def start_services(self):
        if self.services:
            return
        self.services = True
        warm_up = lambda: audio.transcribe(np.zeros(audio.HZ, dtype="float32"))
        targets = [warm_up, self.hotkey, self.monitor, self.watch_updates, self.check_claude]
        if WINDOWS:
            targets.append(self.tray)
        for target in targets:
            threading.Thread(target=target, daemon=True).start()

    def greet(self):
        greeting = i18n.t("hello_evening" if time.localtime().tm_hour >= 17 else "hello_day")
        self.js("reply", greeting)
        self.js("history", "jarvis", greeting)
        self.speak(greeting)

    def on_drop(self, event):
        for f in event["dataTransfer"]["files"]:
            if f.get("pywebviewFullPath"):
                self.dropped.append(f["pywebviewFullPath"])
        self.js("heard", i18n.t("ready_analyze", names=", ".join(Path(p).name for p in self.dropped)))

    def hotkey(self):
        key = self.settings["hotkey"]
        system.run_hotkey(key, self.on_key, lambda: self.js("reply", i18n.t("hotkey_taken", key=key)))

    def tray(self):
        import pystray
        from PIL import Image, ImageDraw
        icon = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(icon)
        draw.ellipse((4, 4, 60, 60), outline=(79, 216, 255), width=6)
        draw.ellipse((22, 22, 42, 42), fill=(79, 216, 255))
        self.icon = pystray.Icon("jarvis", icon, "Jarvis", pystray.Menu(
            pystray.MenuItem(lambda i: i18n.t("menu_open"), lambda: self.show(False), default=True),
            pystray.MenuItem(lambda i: i18n.t("menu_quit"), lambda: self.quit()),
        ))
        self.icon.run()

    # ---- updates
    def push_update(self, **changes):
        self.update.update(changes)
        self.js("update", self.update)

    def watch_updates(self):
        while True:
            self.check_update()
            time.sleep(UPDATE_EVERY)

    def check_update(self):
        if self.installer or not self.updating.acquire(blocking=False):
            return
        try:
            self.push_update(state="checking")
            self.release = update.check()
            self.push_update(state="available" if self.release else "current",
                             version=self.release["version"] if self.release else "")
        except Exception as e:
            print(f"Update check failed: {e}", file=sys.stderr)
            self.push_update(state="error")
        finally:
            self.updating.release()
        if self.release and update.CAN_APPLY and self.settings["updates"] == "auto":
            self.download_update()

    def download_update(self):
        if self.installer or not self.release or not self.updating.acquire(blocking=False):
            return
        try:
            self.push_update(state="downloading", done=0, total=self.release["size"])
            self.installer = update.download(self.release, lambda done, total: self.push_update(done=done, total=total))
            self.push_update(state="ready")
        except Exception as e:
            print(f"Update download failed: {e}", file=sys.stderr)
            self.push_update(state="error")
        finally:
            self.updating.release()

    def apply_update(self):
        if self.installer and self.state not in ("working", "confirming"):
            update.apply(self.installer)
            self.quit()

    def idle_too_long(self) -> bool:
        after = self.settings["autohide"]
        busy = self.hidden or self.in_settings or self.in_setup or self.state != "idle"
        return bool(after) and not busy and time.monotonic() - self.active > after

    def monitor(self):
        import psutil
        while True:
            time.sleep(1)
            if not self.hidden and self.settings["style"] == "console":
                self.js("system", round(psutil.cpu_percent()), round(psutil.virtual_memory().percent),
                        round(psutil.disk_usage(Path.home().anchor).percent))
            if self.idle_too_long():
                self.hide()


class Api:
    """What the page can call. The _ attributes are not exposed."""

    def __init__(self, jarvis):
        self._j = jarvis
        self._downloading = threading.Lock()  # one at a time: a second click waits, then finds it done

    def answer(self, yes):
        # a "yes" while the mouse is being driven could be Claude clicking it
        if self._j.state == "confirming" and not (yes is True and self._j.brain.acting):
            self._j.answer = yes is True
            self._j.stop.set()

    def escape(self):
        j = self._j
        if j.state == "confirming":
            self.answer(False)
        elif j.state == "listening":
            j.state = "idle"
            j.stop.set()
        elif j.state == "working":  # keep the state: nothing else starts until Claude stops
            asyncio.run_coroutine_threadsafe(j.brain.interrupt(), j.loop)
        elif not j.in_setup:
            audio.hush()
            j.state = "idle"
            j.hide()

    def touch(self):
        self._j.active = time.monotonic()

    def reset(self):
        asyncio.run_coroutine_threadsafe(self._j.brain.reset(), self._j.loop)
        self._j.js("clear")
        self._j.js("reply", "")

    def speech(self):
        self._j.toggle_speech()

    def mic(self):
        self._j.on_key()  # the button does what the hotkey does

    def panel(self, is_open):
        self._j.in_settings = is_open is True
        self.touch()

    def mics(self):
        names = list(audio.microphones())
        chosen = self._j.settings["microphone"]
        return {"names": names, "chosen": chosen if chosen in names else ""}

    def set_mic(self, name):
        self._j.save(microphone=str(name))

    def save(self, style, color):
        self._j.save(style=str(style), color=str(color))

    def languages(self):
        return {code: i18n.load(code)["language_name"] for code in i18n.LANGUAGES}

    def set_language(self, code):
        j = self._j
        audio.hush()
        i18n.use(str(code))
        j.save(language=i18n.lang, voice="")
        j.refresh()
        asyncio.run_coroutine_threadsafe(j.brain.reset(), j.loop)  # new prompt in the new language

    def voices(self):
        return {"online": audio.online_voices(i18n.lang), "local": audio.VOICES[i18n.lang][1],
                "chosen": self._j.voice()}

    def set_voice(self, name):
        self._j.save(voice=str(name))
        self._say(i18n.t("hello_day"))

    def say(self, key):
        """Speak one of the setup lines."""
        if key.startswith("w_"):
            self._say(i18n.t(key, key=self._j.settings["hotkey"]) if key == "w_done" else i18n.t(key))

    def _say(self, text):
        threading.Thread(target=self._j.speak, args=(text,), daemon=True).start()

    def close(self):
        self._j.close()

    def set_close(self, behavior):
        self._j.save(close="quit" if behavior == "quit" else "tray")

    def set_autohide(self, seconds):
        self._j.save(autohide=max(0, int(seconds)))
        self.touch()

    def set_model(self, model):
        """Used from the next new conversation; the running one keeps its model. Returns an error or an empty string."""
        model = str(model).strip().lower()
        if model in ("", "default"):
            self._j.save(model="")
            return ""
        if not MODEL_NAME.fullmatch(model):
            return i18n.t("model_unknown")
        try:
            asyncio.run_coroutine_threadsafe(self._j.brain.try_model(model), self._j.loop).result(60)
        except Exception as e:
            return str(e)[:200]
        self._j.save(model=model)
        return ""

    def models(self):
        try:
            found = asyncio.run_coroutine_threadsafe(self._j.brain.models(), self._j.loop).result(60)
        except Exception as e:
            print(f"Model list unavailable: {e}", file=sys.stderr)
            found = []
        return {"models": [m for m in found if m[0] != "default"], "chosen": self._j.settings["model"]}

    def check_update(self):
        self._j.check_update()

    def download_update(self):
        if update.CAN_APPLY:
            self._j.download_update()
        else:
            system.open_path(update.PAGE)

    def apply_update(self):
        self._j.apply_update()

    def set_updates(self, mode):
        self._j.save(updates="manual" if mode == "manual" else "auto")
        if mode != "manual" and self._j.release and update.CAN_APPLY:
            threading.Thread(target=self._j.download_update, daemon=True).start()

    def claude_info(self):
        """program: the one in use, private, system or none. picked: the user chose it and it is there."""
        user, cli, choice = system.user_cli(), self._j.cli(), self._j.settings["claude"]
        own = system.claude_cli("private") not in ("", user)
        program = "" if not cli else "system" if cli == user else "private"
        return {"system": user, "own": own, "program": program, "picked": bool(program) and program == (choice or "private")}

    def connectors(self):
        j = self._j
        try:
            found = asyncio.run_coroutine_threadsafe(j.brain.connectors(), j.loop).result(60)
        except Exception as e:
            print(f"Connector list unavailable: {e}", file=sys.stderr)
            return {"items": [], "error": True}
        return {"error": False, "items": [
            {"name": name, "label": name.removeprefix("claude.ai "), "status": status,
             "on": name in j.settings["connectors"], "read": name in j.settings["connectors_read"]}
            for name, status in found]}

    def computer_info(self):
        return {"available": computer.asset() is not None, "on": self._j.settings["computer"]}

    def set_computer(self, on):
        """Returns an error message, or an empty string."""
        j = self._j
        if j.brain.granted:  # Claude must not change its own permissions while driving the screen
            return ""
        if on:
            try:
                with self._downloading:
                    computer.download(self._progress("DeskDive"))
            except Exception as e:
                return str(e)[:200]
        j.save(computer=bool(on))
        j.brain.stale = True
        return ""

    def set_connector(self, name, on, read):
        j = self._j
        if j.brain.granted:
            return
        for key, wanted in (("connectors", on), ("connectors_read", on and read)):
            names = [n for n in j.settings[key] if n != name]
            j.save(**{key: names + [str(name)] if wanted else names})
        j.brain.stale = True  # applies from the next request; switching off is enforced at once

    def open_connectors(self):
        system.open_path(CONNECTORS_PAGE)

    def _progress(self, label):
        return lambda done, total: self._j.js("progress", label, done, total)

    def set_claude(self, choice):
        """Which program to run: the Claude Code of this computer, or a private copy. Chats and sign-in are Jarvis's own
        with either. Returns an error message, or an empty string."""
        choice = "system" if choice == "system" else "private"
        if self._j.brain.granted:  # Claude must not change its own account or program while driving the screen
            return ""
        with self._downloading:
            try:
                if choice == "private" and system.claude_cli("private") in ("", system.user_cli()):
                    system.download_cli(self._progress("Claude Code"))
            except Exception as e:
                return str(e)[:200]
            self._j.save(claude=choice)  # before the next one looks at what is there
        asyncio.run_coroutine_threadsafe(self._j.brain.reset(), self._j.loop)
        return ""

    def claude_status(self):
        return self._j.check_claude()

    def claude_login(self):
        j = self._j
        if not j.brain.granted:
            claude_login(j.cli())
            if signed_in(j.cli()):
                try:
                    store_api_key("")  # a stored key would take precedence over the sign-in
                except Exception:
                    pass
                asyncio.run_coroutine_threadsafe(j.brain.reset(), j.loop)
        return j.check_claude()

    def set_api_key(self, key):
        key = str(key).strip()
        if not key.startswith("sk-ant-") or self._j.brain.granted:
            return False
        try:
            store_api_key(key)
        except Exception as e:
            print(f"Keychain unavailable: {e}", file=sys.stderr)
            return False
        asyncio.run_coroutine_threadsafe(self._j.brain.reset(), self._j.loop)
        return self._j.check_claude()

    def prepare(self):
        """Download what the first request needs. Returns an error message, or an empty string."""
        try:
            with self._downloading:
                if not self._j.cli():
                    system.download_cli(self._progress("Claude Code"))
                audio.ensure_model(self._progress(i18n.t("p_model")))
                if self._j.voice().endswith(".onnx"):
                    self._j.js("progress", i18n.t("p_voice"), 0, 0)  # size unknown
                    audio.ensure_voice(self._j.voice())
            return ""
        except Exception as e:
            return str(e)[:200]

    def run_setup(self):
        self._j.run_setup()

    def remove(self):
        if system.PORTABLE and not self._j.brain.granted and remove.confirm():
            remove.start()
            self._j.quit()

    def finish_setup(self):
        j = self._j
        j.save(setup_done=True)
        j.in_setup = False
        j.touch_time()
        j.start_services()
        j.greet()


def main():
    if sys.stderr is None:  # windowed build: keep a log, some libraries need a stream
        sys.stdout = sys.stderr = open(DATA / "jarvis.log", "w", encoding="utf-8", buffering=1)
    if WINDOWS and FROZEN and "--remove-traces" in sys.argv:
        return remove.installed()
    if system.PORTABLE and "--remove" in sys.argv:
        i18n.use(load_settings()["language"])
        return remove.portable("--confirmed" in sys.argv)
    if not system.single_instance():
        return
    system.hide_child_consoles()
    if WINDOWS:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    if WINDOWS:
        protect.open_up()
        traces.clean()  # left by a session that did not close normally
    os.chdir(Path.home())
    import webview
    jarvis = Jarvis()
    jarvis.view = webview.create_window(
        "Jarvis", str(Path(__file__).parent / "ui" / "index.html"), js_api=Api(jarvis),
        frameless=True, easy_drag=False, resizable=not WINDOWS, min_size=(200, 100), background_color="#050a10")
    jarvis.view.events.closing += jarvis.on_closing
    webview.start(jarvis.start, gui="qt" if not (WINDOWS or MAC) else None,
                  storage_path=str(DATA / "webview") if FROZEN else None)
    if WINDOWS:
        try:  # Claude Code holds its logs open until it ends
            asyncio.run_coroutine_threadsafe(jarvis.brain.disconnect(), jarvis.loop).result(10)
        except Exception as e:
            print(f"Claude Code did not close: {e}", file=sys.stderr)
        try:
            protect.lock()
        except OSError as e:
            print(f"The sign-in could not be encrypted: {e}", file=sys.stderr)
        traces.clean()


if __name__ == "__main__":
    main()
