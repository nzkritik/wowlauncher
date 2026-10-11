#!/bin/bash
# Start the launcher. Needs Python 3.10+ with PySide6 (pacman -S pyside6).
cd "$(dirname "$(readlink -f "$0")")" || exit 1
exec python3 -m wowlauncher "$@"
