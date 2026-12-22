"""Texts in the chosen language, from jarvis/locales/<code>.json."""
import json
from pathlib import Path

FOLDER = Path(__file__).with_name("locales")
LANGUAGES = ("en", "it", "es", "fr", "de", "pt")
lang, strings = "en", {}


def load(code: str) -> dict:
    return json.loads((FOLDER / f"{code}.json").read_text("utf-8"))


def use(code: str):
    global lang, strings
    lang = code if code in LANGUAGES else "en"
    strings = load(lang)


def t(key: str, **values):
    text = strings[key]
    return text.format(**values) if values else text


use("en")
