"""Find Stationeers Proton clients and check whether the game is running."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Optional


_PROC = Path("/proc")
_CLIENT = b"rocketstation.exe"
_WINE = {b"wine", b"wine64", b"wine-preloader", b"wine64-preloader"}
_VDF_PAIR = re.compile(r'//[^\r\n]*|"(\w+)"\s*"((?:[^"\\\r\n]|\\.)*)"')


def _pairs(path: Path):
    """Read quoted Valve KeyValues pairs, skipping comments and block headers."""
    try:
        if not path.is_file():
            return
        with path.open("rb") as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            return
    except OSError:
        return
    for match in _VDF_PAIR.finditer(os.fsdecode(data)):
        key, value = match.groups()
        if key and "\0" not in value:
            yield key.lower(), re.sub(r'\\(["\\])', r"\1", value)


def manifest_game(apps: Path) -> Optional[Path]:
    """Read the client manifest in a steamapps folder without following its game path."""
    fields = {}
    for key, value in _pairs(apps / "appmanifest_544550.acf"):
        if key in ("appid", "installdir") and key in fields:
            return None
        fields[key] = value
    name = fields.get("installdir", "")
    if fields.get("appid") != "544550" or not name.strip() or name in (".", ".."):
        return None
    if any(separator in name for separator in ("/", "\\", ":")):
        return None
    return apps / "common" / name


def is_game(folder: Path) -> bool:
    """Require the Windows client and its managed Unity game data."""
    try:
        return ((folder / "rocketstation.exe").is_file() and
                (folder / "rocketstation_Data/Managed/Assembly-CSharp.dll").is_file())
    except (OSError, ValueError):
        return False


def _steam_roots():
    home = Path.home()
    flatpak = home / ".var/app/com.valvesoftware.Steam"
    for base in (home, flatpak, home / "snap/steam/common", home / "snap/steam/current"):
        yield base / ".local/share/Steam"
        yield base / ".steam/steam"
        yield base / ".steam/root"
        yield base / ".steam/debian-installation"
    yield flatpak / "data/Steam"
    data = Path(os.environ.get("XDG_DATA_HOME", ""))
    if data.is_absolute():
        yield data / "Steam"


def _directories(paths):
    for path in paths:
        try:
            if path.is_absolute() and path.is_dir():
                yield path.resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            # Steam aliases can be broken symlinks, and SD cards can be offline.
            continue


def find_games() -> list[Path]:
    """Return unique resolved client paths, including libraries on removable drives."""
    roots = set(_directories(_steam_roots()))
    libraries = roots.copy()
    for root in roots:
        for location in ("steamapps", "SteamApps", "config"):
            pairs = _pairs(root / location / "libraryfolders.vdf")
            # Modern entries contain "path". Legacy entries are number/path pairs.
            libraries.update(_directories(Path(v) for k, v in pairs if k == "path" or k.isdigit()))

    games = set()
    for library in libraries:
        for apps in (library / "steamapps", library / "SteamApps"):
            folder = manifest_game(apps)
            if folder is None or not is_game(folder):
                folder = apps / "common/Stationeers"
            if is_game(folder):
                games.update(_directories([folder]))
    return sorted(games)


def _running_client(pid: Path) -> bool:
    try:
        comm = (pid / "comm").read_bytes().rstrip(b"\n").lower()
    except OSError:
        comm = b""
    try:
        with (pid / "cmdline").open("rb") as stream:
            args = stream.read(8192).split(b"\0", 2)[:2]
    except OSError:
        args = []
    # Only inspect the executable or Wine's executable argument. File managers,
    # installers and text editors can all receive the game path as an argument.
    names = [a.strip(b'"').replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() for a in args]
    if names and names[0] in _WINE:
        names = names[1:]
    if names and names[0] == _CLIENT:
        return True
    # Linux comm has space for 15 bytes. Avoid matching similarly named installers.
    if comm == _CLIENT[:15] and names and names[0].startswith(comm) and names[0] != comm:
        return False
    return comm in (_CLIENT[:15], _CLIENT, b"rocketstation")


def require_closed() -> None:
    """Refuse to install while Stationeers is running. Never signal a process."""
    try:
        for pid in _PROC.iterdir():
            if pid.name.isdigit() and _running_client(pid):
                raise RuntimeError("Stationeers is open. Save your game and quit it, then retry setup.")
    except OSError as error:
        raise RuntimeError("Cannot check running processes in /proc. Keep Stationeers closed and retry setup.") from error
