"""Entry point for PyInstaller."""
import sys

from jarvis.app import main

if "--self-check" in sys.argv:  # used by CI: fails if something was left out of the package
    from pathlib import Path

    import av, edge_tts, faster_whisper, piper, sounddevice, webview  # noqa: F401
    from jarvis import brain, i18n, system

    import certifi, claude_agent_sdk  # noqa: F401  (needed to download Claude Code during setup)
    assert claude_agent_sdk.__version__
    assert all(i18n.load(code) for code in i18n.LANGUAGES)
    assert brain.system_prompt()
    assert (Path(i18n.__file__).parent / "ui" / "index.html").is_file()
    sys.exit(0)

main()
