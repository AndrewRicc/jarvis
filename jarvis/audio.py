"""Microfono, trascrizione (faster-whisper) in locale; voce in rete (Microsoft) o locale (Piper)."""
import io
import os
import queue
import re
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent.parent
HZ, BLOCK = 16000, 1600  # blocchi da 0,1 s
SILENCE, NO_SPEECH, LONGEST = 1.5, 6.0, 60.0
WAV = Path(tempfile.gettempdir()) / "jarvis-voce.wav"
LOCAL_VOICE = "it_IT-riccardo-x_low.onnx"
ONLINE_RATE = "+25%"  # al passo normale la voce in rete è lenta; alzare o abbassare a orecchio
_whisper = _voice = None
_loading = threading.Lock()


def load_whisper():
    """Sulla scheda NVIDIA se ci sono le sue librerie, altrimenti sul processore (molto più lento)."""
    from faster_whisper import WhisperModel
    model = str(ROOT / "modelli" / "whisper-small")
    dlls = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if dlls.is_dir():
        os.environ["PATH"] = os.pathsep.join([*map(str, dlls.glob("*/bin")), os.environ["PATH"]])
        try:
            gpu = WhisperModel(model, device="cuda", compute_type="int8_float16")
            list(gpu.transcribe(np.zeros(HZ, dtype="float32"), language="it")[0])  # fallisce qui se manca una DLL
            return gpu
        except Exception as e:
            print(f"Scheda video non usabile, passo al processore: {e}", file=sys.stderr)
    return WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=12)


def transcribe(audio: np.ndarray) -> str:
    global _whisper
    with _loading:  # il caricamento all'avvio e la prima richiesta possono sovrapporsi
        if _whisper is None:
            _whisper = load_whisper()
    # il filtro VAD scarta i rumori, su cui Whisper tende a inventare frasi
    segments, _ = _whisper.transcribe(audio, language="it", beam_size=1, vad_filter=True,
                                      condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).strip()


def capture(blocks, stop, on_partial=lambda t: None, partial=None) -> str:
    """Raccoglie blocchi finché c'è silenzio dopo il parlato, poi trascrive."""
    got, floor, spoke, quiet, last = [], 1.0, False, 0.0, time.monotonic()
    for block in blocks:
        got.append(block)
        level = float(np.sqrt(np.mean(block ** 2)))
        floor = min(floor, level)
        # shortcut: soglia sull'energia; se in ambienti rumorosi non si ferma, usare Silero VAD
        if level > min(max(0.01, floor * 3), 0.05):
            spoke, quiet = True, 0.0
        else:
            quiet += BLOCK / HZ
        seconds = len(got) * BLOCK / HZ
        if stop.is_set() or (spoke and quiet >= SILENCE) or (not spoke and seconds >= NO_SPEECH) or seconds >= LONGEST:
            break
        if spoke and partial and time.monotonic() - last > 1.0:
            on_partial(partial(np.concatenate(got)))
            last = time.monotonic()
    return transcribe(np.concatenate(got)) if spoke else ""


def input_devices(devices, hostapis) -> dict[str, int]:
    """Nome -> indice dei microfoni. Si usa DirectSound: nomi interi e ricampiona da solo a 16 kHz."""
    for api in hostapis:
        if api["name"] == "Windows DirectSound":
            # il primo è il "driver primario", cioè il predefinito: ha già la sua voce in elenco
            return {devices[i]["name"]: i for i in api["devices"][1:] if devices[i]["max_input_channels"] > 0}
    return {}


def microphones() -> dict[str, int]:
    import sounddevice as sd
    # shortcut: l'elenco è quello dell'avvio; un microfono collegato dopo compare riavviando Jarvis
    return input_devices(sd.query_devices(), sd.query_hostapis())


def listen(on_partial, stop, microphone: str = "") -> str:
    import sounddevice as sd
    device = microphones().get(microphone)  # None: predefinito di Windows, anche se quello scelto manca
    q = queue.Queue()
    with sd.InputStream(device=device, samplerate=HZ, channels=1, blocksize=BLOCK, dtype="float32",
                        callback=lambda data, *_: q.put(data[:, 0].copy())):
        def blocks():  # non iter(..., None): confronterebbe ogni blocco numpy con None
            while True:
                yield q.get(timeout=2)

        return capture(blocks(), stop, on_partial, transcribe)


def speakable(text: str) -> str:
    text = re.sub(r"```.*?(```|$)", " ", text, flags=re.S)
    text = re.sub(r"https?://\S+|[A-Za-z]:\\[^\s`\"]+|`[^`]*[\\/][^`]*`", " ", text)
    text = " ".join(re.sub(r"[*_#`|>]", "", text).split())
    if len(text) <= 350:
        return text
    cut = max(text.rfind(c, 0, 350) for c in ".!?")
    return text[:cut + 1 if cut > 80 else 350] + " Il resto è a schermo, signore."


def is_yes(text: str) -> bool:
    words = re.sub(r"[^\w ]", " ", text.lower()).split()
    return " ".join(words) in {"sì", "si", "confermo", "sì confermo", "si confermo", "procedi", "sì procedi",
                               "si procedi", "va bene", "certo", "d accordo"}


def online_wav(text: str, voice: str):
    """Voce Microsoft in rete (es. it-IT-DiegoNeural): il testo letto viene inviato a Microsoft."""
    import av
    import edge_tts
    data = io.BytesIO()
    for chunk in edge_tts.Communicate(text, voice, rate=ONLINE_RATE, connect_timeout=5, receive_timeout=15).stream_sync():
        if chunk["type"] == "audio":
            data.write(chunk["data"])
    data.seek(0)
    # winsound legge solo WAV: l'MP3 ricevuto va convertito
    with av.open(data) as mp3, wave.open(str(WAV), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(24000)
        resampler = av.AudioResampler(format="s16", layout="mono", rate=24000)
        for frame in mp3.decode(audio=0):
            for out in resampler.resample(frame):
                f.writeframes(out.to_ndarray().tobytes())


def piper_wav(text: str, voice: str):
    global _voice
    if _voice is None:
        from piper import PiperVoice
        _voice = PiperVoice.load(ROOT / "voci" / voice)
    with wave.open(str(WAV), "wb") as f:
        _voice.synthesize_wav(text, f)


class Player:
    """Riproduzione che si può mettere in pausa, riprendere e riascoltare."""

    def __init__(self):
        self.data, self.rate, self.pos, self.stream, self.paused = None, 0, 0, None, False
        self.lock = threading.RLock()

    def load(self, path):
        with self.lock, wave.open(str(path), "rb") as f:
            self.stop()
            self.rate = f.getframerate()
            self.data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).reshape(-1, f.getnchannels())
            self.pos = 0

    def _feed(self, out, frames, *_):
        import sounddevice as sd
        chunk = self.data[self.pos:self.pos + frames]
        out[:len(chunk)] = chunk
        out[len(chunk):] = 0
        self.pos += len(chunk)
        if self.pos >= len(self.data):
            raise sd.CallbackStop

    def resume(self):
        import sounddevice as sd
        with self.lock:
            if self.data is None:
                return
            self.stop()
            self.stream = sd.OutputStream(samplerate=self.rate, channels=self.data.shape[1], dtype="int16",
                                          callback=self._feed)
            self.stream.start()

    def play(self):
        with self.lock:
            self.pos = 0
            self.resume()

    def pause(self):
        with self.lock:
            if self.busy():
                self.stop()
                self.paused = True

    def stop(self):
        with self.lock:
            self.paused = False
            stream, self.stream = self.stream, None
            if stream:
                stream.close()

    def busy(self) -> bool:
        with self.lock:
            return self.paused or bool(self.stream and self.stream.active)


player = Player()


def say(text: str, voice: str = LOCAL_VOICE) -> float:
    """Avvia la lettura e restituisce quanti secondi dura."""
    text = speakable(text)
    if not text:
        return 0.0
    hush()
    if voice.endswith(".onnx"):
        piper_wav(text, voice)
    else:
        try:
            online_wav(text, voice)
        except Exception as e:  # senza rete si ripiega sulla voce locale
            print(f"Voce in rete non disponibile, uso quella locale: {e}", file=sys.stderr)
            piper_wav(text, LOCAL_VOICE)
    player.load(WAV)
    player.play()
    return len(player.data) / player.rate


def hush():
    player.stop()
