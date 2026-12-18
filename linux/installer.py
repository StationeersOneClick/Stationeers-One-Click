"""Validate and install both packages as one transaction, with private backups."""

from __future__ import annotations

import configparser
import json
import os
import stat
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import packages
import proton
import steam


PLUGIN = "BepInEx/plugins/StationeersLaunchPad/StationeersLaunchPad.dll"
FOLDERS = ("BepInEx/plugins", "BepInEx/config", "BepInEx/patchers")
VERSION = "1.2.0"


def _target(game: Path, name: str, directory: bool = False) -> Path:
    """Proton can see ambiguous names where Linux sees two different files."""
    parts = Path(name).parts
    path = game
    for i, part in enumerate(parts):
        if part in ("", ".", "..") or Path(part).anchor or "\\" in part or ":" in part:
            raise ValueError(f"Unsafe destination {name!r}.")
        if path.is_dir():
            for entry in path.iterdir():
                if entry.name != part and entry.name.casefold() == part.casefold():
                    raise ValueError(f"Check the capitalization of {entry}. Setup expects {part}.")
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Cannot install through a symbolic link at {path}.")
        if path.exists():
            folder = directory or i < len(parts) - 1
            if not (path.is_dir() if folder else path.is_file()):
                raise ValueError(f"Unexpected file or folder at {path}.")
    return path


def _raise_walk_error(error):
    raise error


def check_game(game: Path) -> None:
    if not steam.is_game(game):
        raise ValueError("Choose the Stationeers folder containing rocketstation.exe and its game data.")
    steam.require_closed()
    for folder in FOLDERS:
        _target(game, folder, directory=True)
    if _target(game, "BepInEx/core/BepInEx.Core.dll").exists():
        raise ValueError("Found BepInEx 6. Remove it before installing BepInEx 5.")
    if (_target(game, "winhttp.dll").exists()
            and not _target(game, "BepInEx/core/BepInEx.dll").exists()
            and not _target(game, ".doorstop_version").exists()):
        raise ValueError("Found an unrecognized winhttp.dll. Check which loader uses it before retrying.")
    plugins = game / FOLDERS[0]
    if plugins.is_dir():
        for root, dirs, files in os.walk(plugins, onerror=_raise_walk_error):
            for name in dirs + files:
                path = Path(root) / name
                if name.casefold() in ("stationeersmods", "stationeersmods.dll"):
                    raise ValueError(f"Move the legacy loader outside the plugins folder first.\n{path}")
                if name.casefold() == "stationeerslaunchpad.dll" and path != game / PLUGIN:
                    raise ValueError(f"Move this duplicate LaunchPad outside the plugins folder first.\n{path}")


def _enabled(config: Optional[bytes]) -> bool:
    if not config:
        return False
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(config.decode("utf-8-sig"))
        general = parser["General"]
        target = general["target_assembly"].replace("\\", "/")
        return (general["enabled"].lower() == "true" and
                target == "BepInEx/core/BepInEx.Preloader.dll")
    except (UnicodeError, configparser.Error, KeyError):
        return False


def _snapshot(path: Path) -> Optional[bytes]:
    if path.is_symlink():
        raise ValueError(f"Unexpected link at {path}.")
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError(f"Cannot safely replace {path}.")
    return path.read_bytes()


def _replace(path: Path, expected: Optional[bytes], data: Optional[bytes]) -> None:
    """Write and sync alongside the destination before an atomic rename."""
    temporary = None
    try:
        if data is not None:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".one-click-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if expected is not None:
                temporary.chmod(stat.S_IMODE(path.stat().st_mode) & 0o777)
        if path.parent.resolve(strict=True) != path.parent or _snapshot(path) != expected:
            raise RuntimeError(f"{path} changed while setup was running. Please retry.")
        if data is None:
            path.unlink()
        else:
            os.replace(temporary, path)
            temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@dataclass
class Change:
    path: Path
    before: Optional[bytes]
    after: bytes
    relative: str


@contextmanager
def _locked(game: Path):
    if os.name != "posix":  # Permit offline tests on other platforms.
        yield
        return
    import fcntl
    fd = os.open(game, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another copy of setup is working on this game folder.") from None
        yield
    finally:
        os.close(fd)


def _new_run() -> Path:
    state = Path(os.environ.get("XDG_STATE_HOME", ""))
    if not state.is_absolute():
        state = Path.home() / ".local/state"
    base = state / "stationeers-one-click"
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=base))


def install(game: Path, approved, status: Callable[[str], None]):
    """Only a matching approved Proton plan can change the existing registry."""
    with _locked(game):
        check_game(game)
        run = _new_run()
        try:
            return _install(game, approved, run, status)
        except Exception as error:
            raise RuntimeError(f"{error}\n\nSetup files\n{run}") from error


def _fresh(game):
    return not any((game / name).exists() for name in ("BepInEx", "winhttp.dll", "doorstop_config.ini"))


def _install(game, approved, run, status):
    loader, plugin = packages.fetch(run / "Downloads", status, fresh=_fresh(game))
    files = packages.read_package(loader, plugin=False)
    files.update(packages.read_package(plugin, plugin=True))
    if not _enabled(files["doorstop_config.ini"]):
        raise ValueError("The downloaded Doorstop configuration does not enable BepInEx 5.")
    status("Checking installed files and preparing backups...")
    check_game(game)
    if loader.pinned and not _fresh(game):
        raise RuntimeError("An existing installation appeared during the download. Please retry later.")
    changes = []
    for name, data in files.items():
        path = _target(game, name)
        old = _snapshot(path)
        if name == "doorstop_config.ini" and _enabled(old):
            files[name] = old
        elif data != old:
            changes.append(Change(path, old, data, name))

    registry = None
    current = proton.plan_proton(game)
    path, update, note = current
    ready = path is not None and update is None
    if update is not None:
        if approved == current:
            registry = Change(path, _snapshot(path), update, "Proton/user.reg")
            changes.append(registry)
        else:
            note = "The Proton settings were left unchanged."

    for change in changes:
        if change.before is not None:
            backup = run / "Backup" / change.relative
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(change.before)
            if backup.read_bytes() != change.before:
                raise OSError(f"Could not verify the backup of {change.relative}.")
    report = {
        "setup": VERSION, "game": str(game),
        "downloads": [dict(version=p.version, url=p.source, sha256=p.sha256,
                           github_digest_verified=p.verified, pinned=p.pinned) for p in (loader, plugin)],
        "replaced": [c.relative for c in changes if c.before is not None],
        "created": [c.relative for c in changes if c.before is None],
    }
    status("Installing BepInEx and Stationeers LaunchPad...")
    created = []
    applied = []
    try:
        steam.require_closed()
        for name in ("BepInEx", "BepInEx/core", *FOLDERS, "BepInEx/plugins/StationeersLaunchPad"):
            folder = _target(game, name, directory=True)
            if not folder.exists():
                folder.mkdir()
                created.append(folder)
        for change in changes:
            if change is registry:
                steam.require_closed()
                if proton.plan_proton(game) != approved:
                    raise RuntimeError("Proton settings changed during setup. Close Wine and retry.")
            else:
                _target(game, change.relative)
            _replace(change.path, change.before, change.after)
            applied.append(change)
        for name, data in files.items():
            if _snapshot(game / name) != data:
                raise OSError(f"Could not verify {name}.")
        if registry is not None:
            if _snapshot(registry.path) != registry.after:
                raise OSError("Could not verify the Stationeers Proton setting.")
            ready = True
            note = "Configured winhttp for Stationeers in its Proton prefix."
        report["proton"] = note
        (run / "setup.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except BaseException as error:
        failures = []
        for change in reversed(applied):
            try:
                _replace(change.path, change.after, change.before)
            except Exception:
                failures.append(change.relative)
        for folder in reversed(created):
            try:
                folder.rmdir()
            except OSError:
                pass  # Never remove nonempty folders.
        if failures:
            raise RuntimeError("Check your backups. Could not restore " + ", ".join(failures)) from error
        raise
    return run, len(applied), loader.version, plugin.version, ready, note
