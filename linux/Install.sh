#!/bin/sh
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
app="$here/Stationeers-Setup-Linux.pyz"

if ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
    reason="Stationeers One-Click needs Python 3.8 or newer. Install Python 3 with your distribution's package manager and retry."
    printf '%s\n' "$reason" >&2
    if command -v kdialog >/dev/null; then
        kdialog --error "$reason"
    elif command -v zenity >/dev/null; then
        zenity --error --text="$reason"
    fi
    exit 1
fi

# File managers may start a program without a terminal attached.
if [ "$#" -eq 0 ] && ! [ -t 0 ] && ! command -v zenity >/dev/null && ! command -v kdialog >/dev/null; then
    for terminal in x-terminal-emulator konsole gnome-terminal xfce4-terminal xterm; do
        if command -v "$terminal" >/dev/null; then
            case "$terminal" in
                gnome-terminal) flag=-- ;;
                xfce4-terminal) flag=-x ;;
                *) flag=-e ;;
            esac
            exec "$terminal" "$flag" sh -c 'python3 -I "$1" --cli; printf "\nPress Enter to close."; read -r answer' sh "$app"
        fi
    done
fi
exec python3 -I "$app" "$@"
