#!/usr/bin/env bash
# Run from the repository root after building the Linux zipapp.
set -euo pipefail
umask 077
box=$(mktemp -d -- /tmp/stationeers-zenity.XXXXXXXXXX)
trap '[[ $box == /tmp/stationeers-zenity.?????????? ]] && rm -rf -- "$box"' EXIT
export HOME="$box" XDG_RUNTIME_DIR="$box/runtime" XDG_CACHE_HOME="$box/cache"
export XDG_CONFIG_HOME="$box/config" XDG_DATA_HOME="$box/data"
mkdir -m 700 "$XDG_RUNTIME_DIR"
unset WAYLAND_DISPLAY AT_SPI_DISPLAY NO_AT_BRIDGE GTK_A11Y
export XDG_CURRENT_DESKTOP=GNOME GDK_BACKEND=x11 GSK_RENDERER=cairo

timeout 30s xvfb-run -a dbus-run-session -- \
    env AT_SPI_BUS_ADDRESS=unix:path=/root/.cache/at-spi/bus_0 \
    python3 -IB - "$PWD/dist/Stationeers-Setup-Linux.pyz" <<'PY'
import os
import runpy
import sys
import time
from unittest.mock import patch

key = "AT_SPI_BUS_ADDRESS"
inherited = os.environ[key]
children = []

def observe(event, args):
    # Inspect the real exec environment without substituting a fake Zenity.
    if event == "subprocess.Popen" and "--progress" in args[1]:
        env = args[3] if args[3] is not None else os.environ
        children.append(env.get(key, ""))

sys.addaudithook(observe)
ui = runpy.run_path(sys.argv[1])["Interface"](terminal=False)
assert ui.tool == "zenity", ui.tool
with patch.object(ui, "_diagnostics", wraps=ui._diagnostics) as diagnostics:
    with ui.progress() as update:
        update("Testing the packaged desktop dialog")
        time.sleep(1)  # Let GTK initialize before closing the progress pipe.
    diagnostics.assert_called_once()
    text, code = diagnostics.call_args.args
    assert code == 0, (code, text)
    assert "/root/.cache/at-spi/" not in text, text
assert len(children) == 1 and "/root/" not in children[0], children
assert os.environ[key] == inherited
print("Zenity progress passed with the stale root accessibility address isolated.")
PY
