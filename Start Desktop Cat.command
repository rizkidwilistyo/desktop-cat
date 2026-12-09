#!/bin/bash
# Starts Desktop Cat on macOS.
# The first run makes a private Python environment in
# ~/Library/Application Support/DesktopCat/venv and installs PyObjC (the bridge from
# Python to macOS) into it. Later runs start the cat right away.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="$HOME/Library/Application Support/DesktopCat"
VENV="$DATA/venv"

find_python() {
    for p in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
             /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 2>/dev/null)"; do
        if [ -n "$p" ] && [ -x "$p" ] && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
            echo "$p"; return 0
        fi
    done
    return 1
}

if [ ! -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c 'import AppKit, Quartz' 2>/dev/null; then
    PY="$(find_python)" || {
        echo "Python 3.9 or newer was not found."
        echo "Install it from https://www.python.org/downloads/macos/ and run this again."
        read -r -p "Press Return to close." _
        exit 1
    }
    echo "First run: setting up Desktop Cat (needs internet, about a minute)..."
    mkdir -p "$DATA"
    "$PY" -m venv "$VENV"
    "$VENV/bin/python" -m pip install --quiet --upgrade pip
    "$VENV/bin/python" -m pip install --quiet pyobjc-framework-Cocoa pyobjc-framework-Quartz
    echo "Done."
fi

nohup "$VENV/bin/python" "$HERE/DesktopCat.pyw" >/dev/null 2>&1 &
disown
echo "Desktop Cat is running. You can close this window."
exit 0
