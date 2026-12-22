# International Jarvis: design and plan

Approved in chat on 21 December 2026. Spec and plan are one document on purpose.

## Intent

Anyone, on Windows, macOS or Linux, downloads an installer, opens Jarvis, picks a language next to the core, and is asked (by voice, answered by clicking) for style, color, voice, microphone and Claude connection.

## Decisions

- Languages: en (default), it, es, fr, de, pt. One JSON file per language in `jarvis/locales/`: screen text, spoken phrases, safety questions, yes words. The language also drives Whisper and Claude's replies.
- Voices: online Microsoft voices for the chosen language (listed live), plus one local Piper voice per language, downloaded on first use.
- Setup is a first-run screen inside the app, identical on all systems, reopenable from settings. Native installers only copy files.
- Claude: sign in through the unmodified bundled Claude Code (`claude auth login`), or an API key kept in the system keychain. Jarvis never handles claude.ai tokens. Confirm the sign-in path with Anthropic before public distribution.
- Data (settings, models, voices): the repo folder when run from source, the per-user data folder when packaged. Speech model downloaded during setup.
- macOS and Linux: pynput hotkey; no tray, hiding minimizes; selected file from Finder on macOS, drag and drop on Linux.
- Safety stays code: on macOS only plain folders, documents and apps under `/Applications` open without asking.
- Packaging: PyInstaller; Inno Setup (Windows), DMG (macOS), deb and tar.gz (Linux); GitHub Actions on `v*` tags. Packages are unsigned.

## Tasks

1. i18n and voices: locales, `i18n.py`, test that every language has the same keys.
2. Setup wizard and Claude connection.
3. Platform layer in `system.py`, guard for POSIX paths.
4. `jarvis.spec`, installer scripts, workflow.

## Not done in this version

Code signing and notarization, autostart on macOS and Linux, RPM packages, a wake word.
