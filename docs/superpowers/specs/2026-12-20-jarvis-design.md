# Jarvis AI: specification

20 December 2026. Status: to be approved.

Lines marked **(my choice)** were not discussed: check them.

## Purpose

An assistant on the PC reminiscent of Iron Man's Jarvis: you talk to it, it understands, does things on the computer for you using Claude Code and answers by voice, in Italian.

Examples: "let's analyze this file", "help me do this", "open these things".

## The request cycle

1. You turn on the PC: Jarvis starts by itself, full screen, and greets you.
2. You press the key and speak. The text appears as you speak.
3. The request is sent when you stop talking (1.5 s of silence) or press the key again. Esc cancels. **(my choice)**
4. The request goes to Claude Code, with the instructions that make it behave like Jarvis.
5. Jarvis answers by voice and in writing, and acts on the PC.

Hotkey: `Ctrl+Alt+J`, configurable. **(my choice)**

"This file" is the file selected in File Explorer, or the one you drag onto Jarvis. If there is none, it asks which. **(my choice)**

## Appearance

Reference: `.superpowers/brainstorm/1667-1797764923/content/layout-v3.html`.

| Moment | Shape |
|---|---|
| Startup and conversation | full-screen core |
| Action on the PC (Claude uses a tool) | bottom bar |
| Confirmation request | bar with buttons |

- Style: Reactor by default; Hologram and Command console in the settings. The console shows CPU, memory, disk, time and request log, with real data.
- Color: cyan by default; amber and red in the settings. **(the amber and red pairing is mine)**
- After 30 s of inactivity, or with Esc, Jarvis shrinks to an icon near the clock; the hotkey brings it back. **(my choice)**
- Reduced animations if Windows asks for it.

## Safety

**(my choice: this is the part to read most carefully)**

Without asking:

- read and search files, search the web;
- open installed programs, folders, documents and websites with no parameters in the address.

Asks for confirmation:

- create, edit, move or delete files;
- run any terminal command;
- open scripts, installers or programs outside the installed-program folders, and addresses with parameters;
- read files that contain passwords or keys;
- any tool not listed above.

The confirmation says in Italian what is about to happen and to what, and shows the exact command. You answer with the buttons or by voice ("sì" / "no"). Any other answer, or 30 s of silence, counts as no.

The check is program code, run before every tool. It does not depend on the model obeying instructions. Text found in files and web pages is treated as data, never as an order.

## Voice

- Piper with `it_IT-riccardo-x_low`. The voice file is a setting, so a trained voice can replace it with no other changes.
- Short replies are read in full; for long ones it reads the beginning and leaves the rest on screen. It does not read code or paths. **(my choice)**
- Pressing the key while it speaks interrupts it.

## How it is built

**(my choices)**

- Python 3.10, a single program.
- Interface: `pywebview`, which uses the Edge engine already in Windows and reuses the draft graphics.
- Transcription on the PC with `faster-whisper`, `small` model in Italian. Audio never leaves the computer. Partial text updates about every second.
- Claude Code through `claude-agent-sdk`, with the sign-in already configured on the PC. It does not load your personal settings, plugins or `CLAUDE.md`, so behavior is predictable. Jarvis's instructions live in an editable text file.
- One continuous conversation while Jarvis is open; "new conversation" resets it.
- Autostart with a shortcut in the Startup folder.

Memory: the constraint is to use little. The voice measures 153 MB. Transcription, interface and Claude Code still need measuring; the target is to stay under 1.5 GB of RAM in total.

Risks to try first:

1. a smooth switch from full screen to bar with `pywebview` on Windows;
2. transcription quality and memory; if `small` is not enough or too heavy, change model;
3. the confirmation check wired to the SDK.

## Errors

Jarvis says and writes what happened and what to do: microphone missing or muted, nothing understandable, Claude Code not signed in, no network or over the plan limit.

## Verification

- Automated tests on the safety rules: every item of both lists, plus commands that try to get around them.
- Manual test of the three initial examples, from powering on to the answer.

## Out of scope for this version

Wake word "Jarvis", a voice trained on the dubbing actor, mouse and keyboard control inside apps, seeing the screen, use from a phone.
