"""Read-only planner for one Wine DLL override in Stationeers' Proton prefix."""

from __future__ import annotations

import os
from pathlib import Path
import re
import stat
from typing import Optional

from steam import is_game, manifest_game


LAUNCH_OPTION = 'WINEDLLOVERRIDES="winhttp=n,b" %command%'
_PROC = Path("/proc")
_LIMIT = 8 * 1024 * 1024
_APP = rb"Software\\Wine\\AppDefaults\\rocketstation.exe\\DllOverrides"
_GLOBAL = rb"Software\\Wine\\DllOverrides"
_OVERRIDES = {_APP.lower(), _GLOBAL.lower()}
_SETTING = b'"winhttp"="native,builtin"'
_SECTION = re.compile(rb'\[((?:[^\\\]]|\\[\\\[\]]|\\x[0-9a-fA-F]{1,4})*)\](?:\s+\d+)?')
_QUOTED = rb'"(?:[^"\\]|\\.)*"'
_VALUE = re.compile(rb'(@|' + _QUOTED + rb')\s*=\s*(.*)')
_STRING = re.compile(rb'(?:str(?:\([27]\))?:)?' + _QUOTED)
_HEX = re.compile(rb'hex(?:\([0-9a-fA-F]+\))?:(.*)')
_BYTES = re.compile(rb'(?:[0-9a-fA-F]{2},)*(?:[0-9a-fA-F]{2}|\\)')


def _check_idle(prefix: Path) -> None:
    """Fail closed if an active Wine server could overwrite the registry."""
    if not (_PROC / "self/comm").is_file():
        raise OSError("Cannot check running processes.")
    uid = os.geteuid()
    info = prefix.stat()
    # Wine names its Unix socket directory after the prefix's device and inode.
    socket = Path(f"/tmp/.wine-{uid}/server-{info.st_dev:x}-{info.st_ino:x}/socket")
    if os.path.lexists(socket):
        raise ValueError("The Stationeers Proton prefix may be busy.")
    # Steam containers can have a private /tmp. Check process names too, without
    # reading command lines or environment variables from other applications.
    for pid in _PROC.iterdir():
        if not pid.name.isdigit():
            continue
        try:
            if pid.stat().st_uid != uid:
                continue
            name = (pid / "comm").read_bytes().strip().lower()
        except (FileNotFoundError, ProcessLookupError):
            continue  # Process exited during the check.
        if (name.startswith((b"wineserver", b"rocketstation", b"wine-preload", b"wine64-preload"))
                or name in (b"wine", b"wine64", b"proton", b"wineboot.exe")):
            raise ValueError("Wine or Proton is running. Close it and retry setup.")

    # Proton may be replacing the prefix before a Wine process exists. Its lock
    # file persists when idle. Probe it without creating, deleting or truncating it.
    lock = prefix.parent / "pfx.lock"
    try:
        mode = lock.lstat().st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISREG(mode):
        raise ValueError("The Proton lock file is unusual.")
    import fcntl
    with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Proton is updating the prefix. Retry when it finishes.") from None


def _registry(game: Path) -> Path:
    """Never guess between libraries or create an uninitialized prefix."""
    apps = game.parent.parent
    manifest = apps / "appmanifest_544550.acf"
    if (apps.name not in ("steamapps", "SteamApps") or game.resolve(strict=True) != game
            or manifest.is_symlink() or manifest_game(apps) != game or not is_game(game)):
        raise ValueError("Could not match this game folder to its Steam manifest.")
    for marker in (game / "rocketstation.exe", game / "rocketstation_Data/Managed/Assembly-CSharp.dll"):
        if marker.resolve(strict=True) != marker:
            raise ValueError("The game markers point outside the selected installation.")
    prefix = apps / "compatdata/544550/pfx"
    path = prefix / "user.reg"
    if path.resolve(strict=True) != path or not stat.S_ISDIR((prefix / "drive_c").lstat().st_mode):
        raise ValueError("The Proton prefix is linked or incomplete.")
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= _LIMIT
            or (hasattr(os, "geteuid") and info.st_uid != os.geteuid())):
        raise ValueError("The Proton registry is not a regular, private file.")
    for variable, expected in (("WINEPREFIX", prefix), ("STEAM_COMPAT_DATA_PATH", prefix.parent)):
        if os.environ.get(variable) and Path(os.environ[variable]) != expected:
            raise ValueError("A different Wine or Proton prefix was specified.")
    if "winhttp" in os.environ.get("WINEDLLOVERRIDES", "").lower():
        raise ValueError("The current environment already specifies a winhttp override.")
    return path


def _plan_bytes(data: bytes) -> Optional[bytes]:
    """Accept Wine v2 records. Insert one value, preserving all original bytes."""
    invalid = "The Proton registry format is unfamiliar or incomplete."
    conflict = "An existing winhttp override needs manual review."
    newline = b"\r\n" if data.startswith(b"WINE REGISTRY Version 2\r\n") else b"\n"
    if (not data.startswith(b"WINE REGISTRY Version 2" + newline) or b"\0" in data
            or not data.endswith(newline) or b"\r" in data.replace(newline, b"")):
        raise ValueError(invalid)
    lines = data.splitlines(keepends=True)
    section = None
    seen, configured = set(), set()
    insert_at = None
    arch = continued = False
    for i, raw in enumerate(lines):
        if not raw.endswith(newline) or len(raw) > 131072:
            raise ValueError(invalid)
        line = raw.strip()
        if not i:
            continue
        if continued:
            if not _BYTES.fullmatch(line):
                raise ValueError(invalid)
            continued = line.endswith(b"\\")
            if section == _APP.lower():
                insert_at = i + 1
            continue
        if line.startswith(b";; All keys relative to ") and not line.lower().startswith(
                rb";; all keys relative to \\user\\"):
            raise ValueError(invalid)
        if not line or line.startswith(b";"):
            continue
        if line == b"#arch=win64" and section is None and not arch:
            arch = True
            continue
        header = _SECTION.fullmatch(line)
        if header:
            if not arch:
                raise ValueError(invalid)
            section = header[1].lower()
            # A noncanonical escape can disguise an existing override section.
            if (b"\\\\\\\\" in section or any(int(x, 16) < 128 for x in
                    re.findall(rb"\\x([0-9a-f]{1,4})", section.replace(b"\\\\", b"/")))):
                raise ValueError(invalid)
            if section in _OVERRIDES:
                if section in seen:
                    raise ValueError(conflict)
                seen.add(section)
        if section is None:
            raise ValueError(invalid)
        if section == _APP.lower():
            insert_at = i + 1
        if header or re.fullmatch(rb'#time=[0-9a-fA-F]+|#class=' + _QUOTED, line):
            continue
        record = _VALUE.fullmatch(line)
        if not record:  # Includes registry links and unknown options.
            raise ValueError(invalid)
        name, value = record.groups()
        binary = _HEX.fullmatch(value)
        if binary:
            if binary[1] and not _BYTES.fullmatch(binary[1]):
                raise ValueError(invalid)
            continued = value.endswith(b"\\")
        elif not (_STRING.fullmatch(value) or re.fullmatch(rb"dword:[0-9a-fA-F]{8}", value)):
            raise ValueError(invalid)
        if section not in _OVERRIDES:
            continue
        if b"winhttp" in name.lower() or b"\\" in name:
            if (name.lower() != b'"winhttp"' or section in configured
                    or not re.fullmatch(rb'"n(?:ative)?\s*,\s*b(?:uiltin)?"', value.lower())):
                raise ValueError(conflict)
            configured.add(section)
    if continued or section is None:
        raise ValueError(invalid)
    if configured:
        return None
    if insert_at is None:
        # Wine assigns the current key time when the optional timestamp is absent.
        return data + newline + b"[" + _APP + b"]" + newline + _SETTING + newline
    lines.insert(insert_at, _SETTING + newline)
    return b"".join(lines)


def plan_proton(game: Path) -> tuple[Optional[Path], Optional[bytes], str]:
    """Return a proposed edit, an existing setting, or a manual fallback reason.

    Recheck this plan just before committing. No lock survives this function.
    """
    try:
        path = _registry(game)
        _check_idle(path.parent)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            original = os.fstat(stream.fileno())
            data = stream.read(_LIMIT + 1)
        if len(data) > _LIMIT or len(data) != original.st_size:
            raise ValueError("The Proton registry changed during setup.")
        update = _plan_bytes(data)
        current = path.lstat()
        if (not os.path.samestat(original, current) or original.st_mtime_ns != current.st_mtime_ns
                or original.st_size != current.st_size or current.st_nlink != 1):
            raise ValueError("The Proton registry changed during setup.")
    except FileNotFoundError:
        return None, None, "No existing Stationeers Proton prefix was found."
    except (OSError, RuntimeError):
        return None, None, "Could not safely read or check the Stationeers Proton prefix."
    except ValueError as error:
        return None, None, str(error)
    if update is None:
        return path, None, "Proton already prefers the native winhttp DLL."
    return path, update, "Prefer native winhttp for rocketstation.exe in this Proton prefix only."
