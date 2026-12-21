"""Jarvis: finestra, tasto globale, icona e giro di una richiesta."""
import asyncio
import ctypes
import json
import os
import random
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np

from . import audio
from .brain import Brain

ROOT = Path(__file__).parent.parent
SETTINGS = ROOT / "settings.json"
DEFAULTS = {"stile": "reattore", "colore": "ciano", "tasto": "ctrl+alt+j",
            "voce": "it_IT-riccardo-x_low.onnx", "microfono": ""}
IDLE = 30
user32 = ctypes.windll.user32


def load_settings() -> dict:
    try:
        return DEFAULTS | json.loads(SETTINGS.read_text("utf-8"))
    except (OSError, ValueError):
        return dict(DEFAULTS)


# come chiede il permesso: scritto sopra l'elenco delle azioni, e a voce
ASK_TEXT = ["Mi autorizza a procedere con questo?", "Ecco cosa avrei in mente. Procedo?",
            "Prima di toccare qualcosa: le va bene?", "Con il suo permesso, farei così.",
            "Un controllo da parte sua, signore.", "Attendo il via libera per questo."]
ASK_VOICE = ["Procedo, signore?", "Mi dà il via libera?", "Dia un'occhiata allo schermo, signore. Va bene?",
             "Aspetto un suo cenno.", "Posso andare avanti?", "A lei la decisione, signore."]


def pick(options: list[str], last: list[str]) -> str:
    """A caso, mai la stessa due volte di fila."""
    choice = random.choice([o for o in options if o not in last])
    last[:] = [o for o in last if o not in options] + [choice]
    return choice


def parse_hotkey(spec: str) -> tuple[int, int]:
    mods = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}
    *names, key = spec.lower().split("+")
    code = 0x6F + int(key[1:]) if key[0] == "f" and key[1:].isdigit() else ord(key.upper())
    return sum(mods[n] for n in names) | 0x4000, code  # 0x4000: niente ripetizione


def key_action(state: str) -> str:
    """Cosa fa il tasto: mai due richieste insieme."""
    return {"ascolto": "send", "lavoro": "interrupt", "conferma": "ignore"}.get(state, "listen")


def selected_file() -> str:
    """File selezionato nella finestra di Esplora file in primo piano, se c'è."""
    hwnd = user32.GetForegroundWindow()
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, name, 64)
    if name.value != "CabinetWClass":
        return ""
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "(New-Object -ComObject Shell.Application).Windows() | "
              f"?{{$_.HWND -eq {int(hwnd)}}} | %{{$_.Document.SelectedItems()}} | %{{$_.Path}}")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                             encoding="utf-8", timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return "; ".join(out.stdout.split("\n")).strip("; ")


class Window:
    """Passaggio tra schermo intero e barra, animato con SetWindowPos."""

    def __init__(self):
        self.is_bar = False

    def hwnd(self):
        return user32.FindWindowW(None, "Jarvis")

    def rect(self, bar: bool):
        area = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # area di lavoro
        w, h = area.right - area.left, area.bottom - area.top
        if not bar:
            return area.left, area.top, w, h
        scale = user32.GetDpiForWindow(self.hwnd()) / 96
        bw, bh = min(int(900 * scale), w - 40), int(170 * scale)
        return area.left + (w - bw) // 2, area.bottom - bh - int(16 * scale), bw, bh

    def place(self, bar: bool, animate=True):
        hwnd, end = self.hwnd(), self.rect(bar)
        now = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(now))
        start = (now.left, now.top, now.right - now.left, now.bottom - now.top)
        self.is_bar = bar
        order = -1 if bar else -2  # la barra resta sopra il lavoro
        steps = 24 if animate and start != end else 1
        for i in range(1, steps + 1):
            x = i / steps
            x = 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2  # ease-in-out
            pos = [round(a + (b - a) * x) for a, b in zip(start, end)]
            user32.SetWindowPos(hwnd, wintypes.HWND(order), *pos, 0x10)  # non ruba il focus
            time.sleep(0.016)


class Jarvis:
    def __init__(self):
        self.settings = load_settings()
        self.state = "pronto"
        self.win = Window()
        self.view = None  # finestra pywebview
        self.loop = asyncio.new_event_loop()
        self.brain = Brain(self.confirm, self.on_event)
        self.stop = threading.Event()
        self.answer: bool | None = None
        self.dropped: list[str] = []
        self.active = time.monotonic()
        self.hidden = False
        self.in_settings = False
        self.turn_id = 0  # un giro superato da uno nuovo non deve più toccare lo stato
        self.asked: list[str] = []
        self.asking = asyncio.Lock()

    # ---- interfaccia
    def js(self, fn, *args):
        self.view.evaluate_js(f"ui.{fn}({','.join(json.dumps(a) for a in args)})")

    def set_state(self, state):
        self.state = state
        self.active = time.monotonic()
        self.js("state", state)

    def show(self, bar: bool):
        if self.hidden:
            self.view.show()
            self.hidden = False
        if bar != self.win.is_bar:
            self.js("bar", bar)
            self.win.place(bar)

    def hide(self):
        self.view.hide()
        self.hidden = True

    def speak(self, text):
        if audio.say(text, self.settings["voce"]):
            self.set_state("parlo")
            self.follow_speech()

    def follow_speech(self):
        self.js("speech", "playing")
        while self.state == "parlo" and audio.player.busy():
            time.sleep(0.1)
        self.js("speech", "ended")
        if self.state == "parlo":
            self.set_state("pronto")

    def replay(self):
        audio.player.play()
        self.follow_speech()

    def toggle_speech(self):
        """Il pulsante della voce: pausa, ripresa, riascolto."""
        if self.state == "parlo" and audio.player.paused:
            audio.player.resume()
            self.js("speech", "playing")
        elif self.state == "parlo":
            audio.player.pause()
            self.js("speech", "paused")
        elif self.state == "pronto" and audio.player.data is not None:
            self.set_state("parlo")
            threading.Thread(target=self.replay, daemon=True).start()

    # ---- giro di una richiesta
    def on_key(self):
        action = key_action(self.state)
        if action == "send":
            self.stop.set()
        elif action == "interrupt":
            asyncio.run_coroutine_threadsafe(self.brain.interrupt(), self.loop)
        elif action == "listen":
            audio.hush()
            chosen = selected_file()
            self.state = "ascolto"  # subito, così un secondo tasto non apre un altro giro
            threading.Thread(target=self.turn, args=(chosen,), daemon=True).start()

    def turn(self, chosen):
        self.turn_id += 1
        mine = self.turn_id
        try:
            self.stop.clear()
            self.show(self.win.is_bar and not self.hidden)
            self.js("heard", "")
            self.js("reply", "")
            self.set_state("ascolto")
            text = audio.listen(lambda t: self.js("heard", t), self.stop, self.settings["microfono"])
            if self.state != "ascolto":
                return
            if not text:
                self.js("reply", "Non ho sentito nulla, signore.")
                return
            self.js("heard", text)
            self.js("log", "Richiesta: " + text)
            self.js("history", "me", text)
            files = "; ".join(filter(None, [chosen, *self.dropped]))
            self.dropped = []
            if files:
                text += f"\n[File selezionato: {files}]"
            self.set_state("lavoro")
            reply = asyncio.run_coroutine_threadsafe(self.brain.ask(text), self.loop).result()
            self.js("reply", reply)
            self.js("history", "jarvis", reply)
            self.speak(reply)
        except Exception as e:  # microfono assente, voce mancante...
            self.show(False)
            self.js("reply", f"Qualcosa non va, signore: {e}. Controlli il microfono e riprovi.")
        finally:
            if mine == self.turn_id and self.state in ("ascolto", "lavoro"):
                self.set_state("pronto")

    def on_event(self, kind, name):
        if kind == "tool" and name not in ("WebSearch", "mcp__jarvis__piano"):
            self.js("log", "Uso: " + name.split("__")[-1])
            threading.Thread(target=self.show, args=(True,), daemon=True).start()

    async def confirm(self, question: str) -> bool:
        async with self.asking:  # due azioni insieme: una domanda alla volta
            return await asyncio.to_thread(self._confirm, question)

    def _confirm(self, question):
        self.answer = None
        self.stop.clear()
        actions = question.split("\n")
        self.show(len(actions) == 1)  # un elenco vuole lo schermo intero: va letto tutto
        self.js("ask", pick(ASK_TEXT, self.asked) + "\n\n" + "\n".join("• " + a for a in actions))
        self.set_state("conferma")  # i pulsanti valgono anche mentre Jarvis parla
        time.sleep(audio.say(pick(ASK_VOICE, self.asked), self.settings["voce"]) + 0.2)
        limit = threading.Timer(30, self.stop.set)
        limit.start()
        try:
            while self.answer is None and not self.stop.is_set():
                heard = audio.listen(lambda t: self.js("heard", t), self.stop, self.settings["microfono"])
                if heard and self.answer is None:
                    self.answer = audio.is_yes(heard)
        finally:
            limit.cancel()
            self.js("answered")
            self.set_state("lavoro")
        return self.answer is True

    # ---- avvio
    def start(self):
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.win.place(False, animate=False)
        dwm = ctypes.c_int(2)  # angoli arrotondati
        ctypes.windll.dwmapi.DwmSetWindowAttribute(self.win.hwnd(), 33, ctypes.byref(dwm), 4)
        self.js("look", self.settings["stile"], self.settings["colore"])
        from webview.dom import DOMEventHandler
        body = self.view.dom.document.events
        body.dragover += DOMEventHandler(lambda e: None, prevent_default=True)
        body.drop += DOMEventHandler(self.on_drop, prevent_default=True)
        warm_up = lambda: audio.transcribe(np.zeros(audio.HZ, dtype="float32"))
        for target in (warm_up, self.hotkey, self.tray, self.monitor):
            threading.Thread(target=target, daemon=True).start()
        greeting = "Buonasera, signore. Sono operativo." if time.localtime().tm_hour >= 17 else "Buongiorno, signore. Sono operativo."
        self.js("reply", greeting)
        self.js("history", "jarvis", greeting)
        self.speak(greeting)

    def on_drop(self, event):
        for f in event["dataTransfer"]["files"]:
            if f.get("pywebviewFullPath"):
                self.dropped.append(f["pywebviewFullPath"])
        self.js("heard", "Pronto ad analizzare: " + ", ".join(Path(p).name for p in self.dropped))

    def hotkey(self):
        mods, code = parse_hotkey(self.settings["tasto"])
        if not user32.RegisterHotKey(None, 1, mods, code):
            self.js("reply", f"Il tasto {self.settings['tasto']} è già usato da un altro programma. Lo cambi in settings.json.")
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x312:
                self.on_key()

    def tray(self):
        import pystray
        from PIL import Image, ImageDraw
        icon = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(icon)
        draw.ellipse((4, 4, 60, 60), outline=(79, 216, 255), width=6)
        draw.ellipse((22, 22, 42, 42), fill=(79, 216, 255))
        pystray.Icon("jarvis", icon, "Jarvis", pystray.Menu(
            pystray.MenuItem("Apri", lambda: self.show(False), default=True),
            pystray.MenuItem("Esci", lambda i: (i.stop(), self.view.destroy())),
        )).run()

    def monitor(self):
        import psutil
        while True:
            time.sleep(1)
            if not self.hidden and self.settings["stile"] == "plancia":
                self.js("system", round(psutil.cpu_percent()), round(psutil.virtual_memory().percent),
                        round(psutil.disk_usage("C:\\").percent))
            if not self.hidden and not self.in_settings and self.state == "pronto" and time.monotonic() - self.active > IDLE:
                self.hide()


class Api:
    """Ciò che la pagina può chiamare. L'attributo con _ non è esposto."""

    def __init__(self, jarvis):
        self._j = jarvis

    def answer(self, yes):
        if self._j.state == "conferma":
            self._j.answer = yes is True
            self._j.stop.set()

    def escape(self):
        j = self._j
        if j.state == "conferma":
            self.answer(False)
        elif j.state == "ascolto":
            j.state = "pronto"
            j.stop.set()
        elif j.state == "lavoro":  # lo stato resta: finché Claude non si ferma non parte altro
            asyncio.run_coroutine_threadsafe(j.brain.interrupt(), j.loop)
        else:
            audio.hush()
            j.state = "pronto"
            j.hide()

    def touch(self):
        self._j.active = time.monotonic()

    def reset(self):
        asyncio.run_coroutine_threadsafe(self._j.brain.reset(), self._j.loop)
        self._j.js("clear")
        self._j.js("reply", "Nuova conversazione, signore.")

    def speech(self):
        self._j.toggle_speech()

    def mic(self):
        self._j.on_key()  # il pulsante fa ciò che fa il tasto

    def panel(self, is_open):
        self._j.in_settings = is_open is True
        self.touch()

    def mics(self):
        names = list(audio.microphones())
        chosen = self._j.settings["microfono"]
        return {"names": names, "chosen": chosen if chosen in names else ""}

    def set_mic(self, name):
        self._save(microfono=str(name))

    def save(self, stile, colore):
        self._save(stile=str(stile), colore=str(colore))

    def _save(self, **values):
        self._j.settings.update(values)
        SETTINGS.write_text(json.dumps(self._j.settings, indent=2), "utf-8")


def main():
    # una sola istanza
    ctypes.windll.kernel32.CreateMutexW(None, False, "JarvisAI")
    if ctypes.windll.kernel32.GetLastError() == 183:
        return
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    os.chdir(ROOT)
    import webview
    jarvis = Jarvis()
    jarvis.view = webview.create_window(
        "Jarvis", str(Path(__file__).parent / "ui" / "index.html"), js_api=Api(jarvis),
        frameless=True, easy_drag=False, min_size=(200, 100), background_color="#050a10")
    webview.start(jarvis.start)


if __name__ == "__main__":
    main()
