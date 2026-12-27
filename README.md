# Jarvis

A voice assistant for Windows, connected to Claude Code. Press a key, talk, and it acts on your PC, asking before anything risky.

Speaks and shows its interface in English, Italian, Spanish, French, German and Brazilian Portuguese.

## Install

Download the package for your system from the [releases page](https://github.com/AndrewRicc/jarvis/releases):

| System | File | Notes |
|---|---|---|
| Windows 10/11 | `…-windows-setup.exe` | Unsigned: SmartScreen asks you to choose "More info" > "Run anyway" |
| Windows 10/11, portable | `…-windows-portable.zip` | No installation: extract it and run `Jarvis.exe` |
| macOS (Apple silicon) | `…-macos-arm64.dmg`, or from Terminal | Not notarized: [see below](#macos) |
| Debian/Ubuntu | `…-linux-amd64.deb` | A `.tar.gz` is also provided. The global hotkey needs X11 |

On first launch Jarvis asks, out loud, for language, look, voice, microphone and your Claude account; you answer by clicking. It then downloads what is missing, including the speech model (about 500 MB).

Setup lets you choose between the Claude Code already on your computer and a private copy, even if you have one. With either, Jarvis has its own sign-in, chats and plugins in its folder: nothing in `~/.claude` is used or changed. After updating from a version that shared them, sign in once more: the "Connect Claude" button opens Settings > Claude account. You need your own Claude account: sign in through Claude Code, or paste an [API key](https://console.anthropic.com/).

Uninstalling on Windows also signs Jarvis out of Claude and removes everything Jarvis downloaded or saved, its chats, its logs and the notes Windows keeps about it for your user. Chats from versions that shared `~/.claude` stay there, as they cannot be told from yours. Your Claude Code sign-in in `~/.claude` is kept, because Claude Code itself uses it.

### macOS

Jarvis is not notarized by Apple. There are two ways to install it.

**Disk image:** open the `.dmg` and drag Jarvis to Applications. The first time, macOS says it cannot verify it: close the message, open System Settings > Privacy & Security, click "Open Anyway" and confirm with your password. After an update this is asked again.

**Terminal**, with no warning; paste this to install or to update:

```sh
curl -fsSL https://raw.githubusercontent.com/AndrewRicc/jarvis/main/install.sh | sh
```

It puts Jarvis in Applications and opens it. With either way, macOS asks for the microphone, and for control of Finder to read the selected file.

To remove it, delete Jarvis from Applications and `~/Library/Application Support/Jarvis`.

### Portable version

Extract the zip to a folder you can write to (not `Program Files`), also on a USB drive. `portable.txt`, next to `Jarvis.exe`, is what makes it portable: do not delete it. Settings, models, voices, chats, the Claude sign-in and the private Claude Code all stay in the `data` folder. If you choose the Claude Code of the computer instead, only the program is shared: chats and sign-in still stay in `data`, but on a computer without it you have to choose the program again in Settings > Claude account.

- **Credentials**: the API key, and the Claude sign-in while Jarvis is closed, are encrypted for your Windows account (DPAPI); the installed version does the same, with the API key in the Credential Manager. On another computer you sign in again. While Jarvis is open, or after a crash, the sign-in is in clear, as Claude Code itself keeps it.
- **Chats are not encrypted**: do not share `data`. On an internal NTFS drive the chats and the sign-in can be read only by your Windows account and by administrators; on external drives by anyone who has the drive.
- To update, extract the new zip over the old folder; `data` is kept. To remove Jarvis, open `Remove Jarvis.cmd` or use the button in Settings > General: it signs out, deletes what is listed below and then the folder, keeping any file of yours in it. To be sure the sign-in no longer works, revoke it on claude.ai too (Settings > Account, or Settings > Claude Code).
- Close the installed Jarvis first: only one can run at a time.
- Some files cannot be kept in the folder for technical reasons:

| What | Where | Removed |
|---|---|---|
| Claude Code's logs of connectors and computer control | `%LOCALAPPDATA%\claude-cli-nodejs\Cache` | By Jarvis, at startup and on exit; those of your own Claude Code are kept |
| State of computer control (DeskDive) | `%USERPROFILE%\.config\deskdive` | By Jarvis, at startup and on exit, unless it was there before; what you have set up in it since is kept |
| Windows' notes about the programs you ran (tray icon, name, compatibility, sound, search, Start menu), crash reports | Your user's registry, `%LOCALAPPDATA%` | By `Remove Jarvis` |
| Protected system records (Prefetch, Amcache, BAM, SRUM, event log) | Windows | No: names and times of programs, no chats or credentials |

Files you ask Jarvis to create elsewhere are yours and stay.

## Run from source

Python 3.10. On Linux install `libportaudio2`; on macOS, `brew install portaudio`.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m jarvis.app
```

On macOS and Linux use `.venv/bin/` instead of `.venv\Scripts\`. On Windows an NVIDIA GPU with `nvidia-cublas-cu12` and `nvidia-cudnn-cu12` installed makes transcription much faster.

Start at boot from source (Windows): `.\install-startup.ps1` (`-Remove` to undo).

## Usage

- `Ctrl+Alt+J`: talk. The request is sent after 1.5 s of silence or when you press the key again. While it is working, the key interrupts it.
- `Esc` (with Jarvis in the foreground): cancel or hide.
- Drag a file onto the core to talk about it.
- The "Talk" button does the same as the hotkey; next to it, pause, resume and replay control the voice.
- Drag the top edge to move the window. In the settings you choose whether the close button hides Jarvis in the tray or quits it, whether it hides by itself when idle (off by default), and the Claude model. You can also ask Jarvis to switch model while talking.
- Scroll up (or `PgUp`): history. Close it by scrolling back to the bottom, with the button, or with `Esc`.
- Settings (appearance, voice and language, microphone, Claude account, setup) are in the full-screen window. On macOS and Linux, hiding minimizes the window; selecting a file in the file manager works on Windows and macOS only.

## Configuration

`settings.json` is in the repo folder when run from source, in `data` in the portable version, otherwise in `%APPDATA%\Jarvis`, `~/Library/Application Support/Jarvis` or `~/.config/Jarvis`. Everything except the hotkey (`ctrl+alt+j`, `f9`, …) can be changed from the app.

Online voices send the spoken replies to Microsoft; offline, or with "Local voice", speech is made on your computer.

## Connectors

Settings > Connectors lists the connectors of your claude.ai account (Google Drive, Gmail, Calendar and others). All are off until you switch them on. Every use asks for your yes; you can let a connector be read without asking. While one is on, opening a web address asks too. They need sign-in with a Claude account: add or authorize them on claude.ai.

## Computer control

Settings > Computer lets Jarvis see the screen and use mouse and keyboard through [DeskDive](https://github.com/lymvista/DeskDive). It is off by default and downloaded only when you switch it on (one pinned release, checked against its SHA-256). Jarvis asks before each task, saying what it will do; after your yes it can do anything you could until that request ends. The talk key stops it. Screen images are sent to Claude.

## Updates

Jarvis compares its version with the tag of the latest GitHub release, at startup and every six hours. It only tells you, unless you choose automatic downloads in Settings > Updates. On Windows it downloads the new installer, checks its checksum and applies it with a restart. On other systems, and in the portable version, it opens the download page; on macOS, the instructions above.

## Safety

`jarvis/guard.py` lists the actions that run freely. Everything else asks for confirmation.

## Tests

```powershell
.venv\Scripts\python -m unittest discover tests
```

## Building the installers

Push a `v1.2.3` tag: [the workflow](.github/workflows/release.yml) tests, builds the Windows and Linux packages and publishes a release. Locally: `pyinstaller packaging/jarvis.spec`, then `packaging/windows.iss`, `python packaging/portable.py 1.2.3` or `packaging/linux.sh`.
