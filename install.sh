#!/bin/sh
# Installs or updates Jarvis on a Mac with Apple silicon. See README.md.
# Downloaded by curl the app carries no quarantine mark, so macOS opens it without asking.
set -eu

main() {  # in a function: a download cut halfway runs nothing
    url=${JARVIS_URL:-https://github.com/AndrewRicc/jarvis/releases/latest/download/Jarvis-macos-arm64.zip}
    [ "$(uname)" = Darwin ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ] || {
        echo "Jarvis needs a Mac with Apple silicon." >&2
        exit 1
    }
    apps=${JARVIS_DIR:-/Applications}
    [ -w "$apps" ] || apps="$HOME/Applications"
    mkdir -p "$apps"
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    echo "Downloading Jarvis..."
    curl -fL --progress-bar "$url" -o "$tmp/Jarvis.zip"
    ditto -x -k "$tmp/Jarvis.zip" "$tmp"
    codesign --verify --deep --strict "$tmp/Jarvis.app"
    # the old copy goes away only now that the new one is whole
    pkill -f "$apps/Jarvis.app/Contents/MacOS/" 2>/dev/null || true
    rm -rf "$apps/Jarvis.app"
    mv "$tmp/Jarvis.app" "$apps/"
    echo "Jarvis is in $apps."
    [ -n "${JARVIS_DIR:-}" ] || open "$apps/Jarvis.app"
}

main
