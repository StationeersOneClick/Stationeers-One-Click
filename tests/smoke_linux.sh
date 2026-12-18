#!/usr/bin/env bash
# Run from the repository root after building both Linux release assets.
set -euo pipefail
umask 077
if (( EUID == 0 )); then
    echo "Run this smoke test as an ordinary user." >&2
    exit 1
fi

dist="$PWD/dist"
box=$(mktemp -d -- /tmp/stationeers-smoke.XXXXXXXXXX)
trap '[[ $box == /tmp/stationeers-smoke.?????????? ]] && rm -rf -- "$box"' EXIT
export HOME="$box/home" XDG_DATA_HOME="$box/data" XDG_STATE_HOME="$box/state"
export XDG_CACHE_HOME="$box/cache" XDG_CONFIG_HOME="$box/config" TMPDIR="$box/tmp"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY WINEPREFIX WINEDLLOVERRIDES STEAM_COMPAT_DATA_PATH
mkdir -p "$HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME" "$TMPDIR"

cd "$box"
tar -xzf "$dist/Stationeers-Setup-Linux.tar.gz"
bundle="$box/Stationeers-One-Click"
app="$bundle/Stationeers-Setup-Linux.pyz"
launcher="$bundle/Install.sh"
[[ -s "$bundle/README.txt" && -x "$launcher" ]]
cmp "$dist/Stationeers-Setup-Linux.pyz" "$app"
version=$(python3 "$app" --version)
echo "$version"
[[ "$version" =~ [0-9]+\.[0-9]+\.[0-9]+ ]]

# Require auto-discovery via a second library and a non-default install name.
steam="$HOME/.local/share/Steam/steamapps"
library="$box/External Steam Library"
apps="$library/steamapps"
game="$apps/common/Stationeers Client"
prefix="$apps/compatdata/544550/pfx"
mkdir -p "$steam" "$game/rocketstation_Data/Managed" "$box/bin"
cat > "$steam/libraryfolders.vdf" <<EOF
"libraryfolders"
{
    "0" { "path" "$HOME/.local/share/Steam" }
    "1" { "path" "$library" "apps" { "544550" "1" } }
}
EOF
cat > "$apps/appmanifest_544550.acf" <<'EOF'
"AppState"
{
    "appid" "544550"
    "installdir" "Stationeers Client"
}
EOF
printf '#!/bin/sh\ntouch "%s/unexpected-launch"\nexit 99\n' "$box" > "$box/bin/steam"
chmod +x "$box/bin/steam"
cp "$box/bin/steam" "$game/rocketstation.exe"
touch "$game/rocketstation_Data/Managed/Assembly-CSharp.dll"
export PATH="$box/bin:$PATH"

# Previewing a fresh client must leave the game and absent prefix alone.
python3 "$app" --cli --yes --proton auto --dry-run </dev/null | tee preview.txt
grep -Fq 'WINEDLLOVERRIDES="winhttp=n,b" %command%' preview.txt
[[ ! -e "$apps/compatdata" && ! -e "$game/BepInEx" && ! -e "$game/winhttp.dll" ]]
[[ ! -e "$box/unexpected-launch" && ! -e "$XDG_STATE_HOME/stationeers-one-click" ]]

mkdir -p "$prefix/drive_c"
touch "$prefix/../pfx.lock"
cat > original.reg <<'EOF'
WINE REGISTRY Version 2
;; All keys relative to \\User\\S-1-5-21-0-0-0-1000

#arch=win64

[Software\\Wine\\AppDefaults\\another.exe\\DllOverrides] 1710000000
#time=1da000000000000
"winhttp"="builtin"
EOF
cp original.reg "$prefix/user.reg"

# The only online invocation. Execute the actual launcher outside its folder.
"$launcher" --cli --yes --proton auto </dev/null
[[ ! -e "$box/unexpected-launch" ]]
cmp "$box/bin/steam" "$game/rocketstation.exe"
[[ -d "$game/BepInEx/config" && -d "$game/BepInEx/patchers" ]]
[[ ! -e "$game/BepInEx/config/BepInEx.cfg" && ! -e "$game/BepInEx/LogOutput.log" ]]
[[ -s "$game/BepInEx/plugins/StationeersLaunchPad/StationeersLaunchPad.dll" ]]
[[ -s "$game/BepInEx/core/BepInEx.dll" && -s "$game/winhttp.dll" ]]
[[ -s "$game/doorstop_config.ini" && ! -e "$game/BepInEx/plugins/StationeersLaunchPad.dll" ]]

python3 - "$game" "$prefix" "$XDG_STATE_HOME/stationeers-one-click" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

game, prefix, state = map(Path, sys.argv[1:])
run, = state.glob("*/setup.json")
report = json.loads(run.read_text(encoding="utf-8"))
assert report["game"] == str(game)
original = Path("original.reg").read_bytes()
assert (run.parent / "Backup/Proton/user.reg").read_bytes() == original
expected = original + b"\n" + rb"[Software\\Wine\\AppDefaults\\rocketstation.exe\\DllOverrides]"
assert (prefix / "user.reg").read_bytes() == expected + b'\n"winhttp"="native,builtin"\n'

loader, client = report["downloads"]
for item, repo, target in (
    (loader, "BepInEx/BepInEx", game),
    (client, "StationeersLaunchPad/StationeersLaunchPad", game / "BepInEx/plugins"),
):
    assert item["url"].startswith(f"https://github.com/{repo}/releases/download/")
    path = run.parent / "Downloads" / item["url"].rsplit("/", 1)[1]
    assert sha256(path.read_bytes()).hexdigest() == item["sha256"].lower()
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            if not entry.is_dir():
                assert (target / entry.filename).read_bytes() == archive.read(entry), entry.filename
    print(f"Verified {repo} {item['version']} against its release archive")
print("Linux smoke test passed. The game stayed closed.")
PY
