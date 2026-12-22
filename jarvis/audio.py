"""Microphone and local transcription (faster-whisper); online (Microsoft) or local (Piper) voice."""
import asyncio
import io
import os
import queue
import re
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

from . import i18n
from .system import DATA, WINDOWS, fetch, get_json

HZ, BLOCK = 16000, 1600  # 0.1 s blocks
SILENCE, NO_SPEECH, LONGEST = 1.5, 6.0, 60.0
MODEL = DATA / "models" / "whisper-small"
REPO = "Systran/faster-whisper-small"
MODEL_FILES = ("config.json", "tokenizer.json", "vocabulary.txt", "model.bin")
# language -> (default online voice, local Piper voice)
VOICES = {"en": ("en-GB-RyanNeural", "en_GB-alan-low.onnx"), "it": ("it-IT-DiegoNeural", "it_IT-riccardo-x_low.onnx"),
          "es": ("es-ES-AlvaroNeural", "es_ES-carlfm-x_low.onnx"), "fr": ("fr-FR-HenriNeural", "fr_FR-siwis-low.onnx"),
          "de": ("de-DE-ConradNeural", "de_DE-thorsten-low.onnx"), "pt": ("pt-BR-AntonioNeural", "pt_BR-faber-medium.onnx")}
ONLINE_RATE = "+25%"  # the online voice is slow at normal pace; tune by ear
_whisper = None
_piper: tuple = ("", None)
_loading = threading.Lock()
_saying = threading.Lock()
_ticket = 0


def ensure_model(progress=lambda done, total: None):
    """Download the speech model the first time."""
    if (MODEL / "model.bin").is_file():
        return
    listed = get_json(f"https://huggingface.co/api/models/{REPO}/tree/main")
    # model.bin goes last: its presence marks a complete download
    files = sorted((f for f in listed if f["path"] in MODEL_FILES), key=lambda f: f["path"] == "model.bin")
    total, done = sum(f["size"] for f in files), 0
    for f in files:
        fetch(f"https://huggingface.co/{REPO}/resolve/main/{f['path']}", MODEL / f["path"],
              lambda part, _: progress(done + part, total), f.get("lfs", {}).get("oid", ""))
        done += f["size"]


def ensure_voice(voice: str):
    """Download a local Piper voice if it is missing."""
    path = DATA / "voices" / voice
    if not path.is_file():
        from piper.download_voices import download_voice
        path.parent.mkdir(parents=True, exist_ok=True)
        download_voice(voice.removesuffix(".onnx"), path.parent)
    return path


def load_whisper():
    """On the NVIDIA GPU if its libraries are present, otherwise on the CPU (much slower)."""
    from faster_whisper import WhisperModel
    ensure_model()
    model = str(MODEL)
    dlls = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if dlls.is_dir():
        os.environ["PATH"] = os.pathsep.join([*map(str, dlls.glob("*/bin")), os.environ["PATH"]])
        try:
            gpu = WhisperModel(model, device="cuda", compute_type="int8_float16")
            list(gpu.transcribe(np.zeros(HZ, dtype="float32"), language="en")[0])  # fails here if a DLL is missing
            return gpu
        except Exception as e:
            print(f"GPU not usable, falling back to CPU: {e}", file=sys.stderr)
    return WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=min(12, os.cpu_count() or 4))


def transcribe(audio: np.ndarray) -> str:
    global _whisper
    with _loading:  # startup loading and the first request can overlap
        if _whisper is None:
            _whisper = load_whisper()
    # the VAD filter drops noise, on which Whisper tends to make up sentences
    segments, _ = _whisper.transcribe(audio, language=i18n.lang, beam_size=1, vad_filter=True,
                                      condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).strip()


def capture(blocks, stop, on_partial=lambda t: None, partial=None) -> str:
    """Collect blocks until silence follows speech, then transcribe."""
    got, floor, spoke, quiet, last = [], 1.0, False, 0.0, time.monotonic()
    for block in blocks:
        got.append(block)
        level = float(np.sqrt(np.mean(block ** 2)))
        floor = min(floor, level)
        # shortcut: energy threshold; if it never stops in noisy rooms, use Silero VAD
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


def input_devices(devices, hostapis, windows: bool = WINDOWS) -> dict[str, int]:
    """Microphone name -> index. On Windows, DirectSound gives full names and resamples to 16 kHz by itself."""
    if not windows:
        return {d["name"]: i for i, d in enumerate(devices) if d["max_input_channels"] > 0}
    for api in hostapis:
        if api["name"] == "Windows DirectSound":
            # the first is the "primary driver", i.e. the default: the list already has an entry for it
            return {devices[i]["name"]: i for i in api["devices"][1:] if devices[i]["max_input_channels"] > 0}
    return {}


def microphones() -> dict[str, int]:
    import sounddevice as sd
    # shortcut: the list is read at startup; a mic plugged in later shows up after restarting Jarvis
    return input_devices(sd.query_devices(), sd.query_hostapis())


def listen(on_partial, stop, microphone: str = "") -> str:
    import sounddevice as sd
    device = microphones().get(microphone)  # None: system default, also when the chosen one is missing
    q = queue.Queue()
    with sd.InputStream(device=device, samplerate=HZ, channels=1, blocksize=BLOCK, dtype="float32",
                        callback=lambda data, *_: q.put(data[:, 0].copy())):
        def blocks():  # not iter(..., None): it would compare every numpy block with None
            while True:
                yield q.get(timeout=2)

        return capture(blocks(), stop, on_partial, transcribe)


def speakable(text: str) -> str:
    text = re.sub(r"```.*?(```|$)", " ", text, flags=re.S)
    text = re.sub(r"https?://\S+|[A-Za-z]:\\[^\s`\"]+|(?<![\w/])/[\w.~-]+/[^\s`\"]*|`[^`]*[\\/][^`]*`", " ", text)
    return " ".join(re.sub(r"[*_#`|>]", "", text).split())


def pieces(text: str) -> list[str]:
    """Cut a reply at sentence ends: a short first piece starts soon, longer ones follow."""
    out = []
    for sentence in re.split(r"(?<=[.!?;:])\s+", text):
        if out and len(out[-1]) + len(sentence) < (200 if len(out) == 1 else 400):
            out[-1] += " " + sentence
        elif sentence:
            out.append(sentence)
    return out


def is_yes(text: str) -> bool:
    words = re.sub(r"[^\w ]", " ", text.lower()).split()
    return " ".join(words) in i18n.t("yes")


def online_voices(lang: str) -> list[str]:
    """Microsoft voices for a language; only the default one if the list cannot be fetched."""
    try:
        import edge_tts
        found = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), 6))
        return sorted(v["ShortName"] for v in found if v["ShortName"].startswith(lang + "-"))
    except Exception as e:
        print(f"Voice list unavailable: {e}", file=sys.stderr)
        return [VOICES[lang][0]]


def read_wav(data: io.BytesIO) -> tuple[np.ndarray, int]:
    data.seek(0)
    with wave.open(data, "rb") as f:
        return np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).reshape(-1, f.getnchannels()), f.getframerate()


def online_wav(text: str, voice: str) -> tuple[np.ndarray, int]:
    """Microsoft online voice (e.g. it-IT-DiegoNeural): the spoken text is sent to Microsoft."""
    import av
    import edge_tts
    data, out_wav = io.BytesIO(), io.BytesIO()
    for chunk in edge_tts.Communicate(text, voice, rate=ONLINE_RATE, connect_timeout=5, receive_timeout=15).stream_sync():
        if chunk["type"] == "audio":
            data.write(chunk["data"])
    data.seek(0)
    # the player only reads WAV: convert the received MP3
    with av.open(data) as mp3, wave.open(out_wav, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(24000)
        resampler = av.AudioResampler(format="s16", layout="mono", rate=24000)
        for frame in mp3.decode(audio=0):
            for out in resampler.resample(frame):
                f.writeframes(out.to_ndarray().tobytes())
    return read_wav(out_wav)


def piper_wav(text: str, voice: str) -> tuple[np.ndarray, int]:
    global _piper
    if _piper[0] != voice:
        from piper import PiperVoice
        _piper = (voice, PiperVoice.load(ensure_voice(voice)))
    data = io.BytesIO()
    with wave.open(data, "wb") as f:
        _piper[1].synthesize_wav(text, f)
    return read_wav(data)


class Player:
    """Playback that can be paused, resumed and replayed."""

    def __init__(self):
        self.data, self.rate, self.pos, self.stream, self.paused = None, 0, 0, None, False
        self.lock = threading.RLock()

        self.pending = False  # more audio is still being prepared
        self.loaded = 0  # which reply is loaded

    def load(self, data, rate, pending=False) -> int:
        with self.lock:
            self.stop()
            self.data, self.rate, self.pos, self.pending = data, rate, 0, pending
            self.loaded += 1
            return self.loaded

    def append(self, loaded: int, data, rate, pending: bool) -> bool:
        """Add the next piece of a reply; False if another reply has replaced it."""
        with self.lock:
            if loaded != self.loaded:
                return False
            if data is not None:
                if rate != self.rate:  # the fallback voice has another sample rate
                    at = np.arange(0, len(data), rate / self.rate)
                    data = np.interp(at, np.arange(len(data)), data[:, 0]).astype(np.int16).reshape(-1, 1)
                self.data = np.concatenate((self.data, data))
            self.pending = pending
            return True

    def _feed(self, out, frames, *_):
        import sounddevice as sd
        more = self.pending  # read before data: the last piece is added before this turns False
        chunk = self.data[self.pos:self.pos + frames]
        out[:len(chunk)] = chunk
        out[len(chunk):] = 0  # silence while the next piece is not there yet
        self.pos += len(chunk)
        if self.pos >= len(self.data) and not more:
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


def synthesize(text: str, voice: str) -> tuple[np.ndarray, int]:
    with _saying:  # the local voice is not thread safe
        if not voice.endswith(".onnx"):
            try:
                return online_wav(text, voice)
            except Exception as e:  # offline: fall back to the local voice
                print(f"Online voice unavailable, using the local one: {e}", file=sys.stderr)
                voice = VOICES[i18n.lang][1]
        return piper_wav(text, voice)


def say(text: str, voice: str) -> float:
    """Start reading aloud, preparing the rest while the first piece plays; a newer call replaces an older one.
    Return the duration of the first piece in seconds (the whole text if it is short), 0 if nothing is said."""
    parts = pieces(speakable(text))
    if not parts:
        return 0.0
    hush()
    mine = _ticket
    try:
        data, rate = synthesize(parts[0], voice)
    except Exception as e:  # no voice at all: the reply stays on screen
        print(f"No voice available: {e}", file=sys.stderr)
        return 0.0
    if mine != _ticket:
        return 0.0
    loaded = player.load(data, rate, pending=len(parts) > 1)
    player.play()
    if len(parts) > 1:
        threading.Thread(target=_rest, args=(loaded, parts[1:], voice), daemon=True).start()
    return len(data) / rate


def _rest(loaded: int, parts: list[str], voice: str):
    # after a hush the rest is still prepared, so that replay has the whole reply
    for i, part in enumerate(parts):
        try:
            data, rate = synthesize(part, voice)
        except Exception as e:
            print(f"Voice stopped halfway: {e}", file=sys.stderr)
            player.append(loaded, None, 0, False)
            return
        if not player.append(loaded, data, rate, i < len(parts) - 1):
            return


def hush():
    global _ticket
    _ticket += 1
    player.stop()
