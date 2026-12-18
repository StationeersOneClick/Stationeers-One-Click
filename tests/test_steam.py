"""Offline checks for Linux Steam paths and the read-only game process guard."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
import steam


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def make_game(library, name="Stationeers", apps="steamapps"):
    folder = library / apps / "common" / name
    write(folder / "rocketstation.exe", "mock")
    write(folder / "rocketstation_Data/Managed/Assembly-CSharp.dll", "mock")
    return folder.resolve()


class SteamDiscovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.native = self.home / ".local/share/Steam"
        self.flatpak = self.home / ".var/app/com.valvesoftware.Steam"
        patches = [
            patch.object(Path, "home", return_value=self.home),
            patch.dict(os.environ, {"XDG_DATA_HOME": str(self.home / "xdg")}),
        ]
        for mock in patches:
            mock.start()
            self.addCleanup(mock.stop)

    def test_empty_and_incomplete(self):
        self.assertEqual(steam.find_games(), [])
        piece = self.native / "steamapps/common/Stationeers"
        write(piece / "rocketstation.exe", "mock")
        server = self.flatpak / "data/Steam/steamapps/common/Stationeers"
        write(server / "rocketstation_DedicatedServer.exe", "mock")
        write(server / "rocketstation_Data/Managed/Assembly-CSharp.dll", "mock")
        self.assertFalse(steam.is_game(piece))
        self.assertFalse(steam.is_game(server))
        self.assertEqual(steam.find_games(), [])

    def test_common_install_locations(self):
        roots = [
            self.native,
            self.home / ".steam/steam",
            self.home / ".steam/root",
            self.home / ".steam/debian-installation",
            self.flatpak / ".local/share/Steam",
            self.flatpak / "data/Steam",
            self.home / "snap/steam/common/.local/share/Steam",
            self.home / "snap/steam/current/.steam/steam",
            self.home / "xdg/Steam",
        ]
        expected = [make_game(root) for root in roots]
        self.assertEqual(steam.find_games(), sorted(expected))

    def test_modern_legacy_and_external_libraries(self):
        sd = self.home / "run/media/deck/SD Card 01"
        secondary = self.home / "media/Other library/Games and mods"
        ignored = self.home / "ignored"
        make_game(ignored)
        new = make_game(sd, "Stationeers Test")
        make_game(sd)  # A valid custom manifest takes precedence over a stale default.
        old = make_game(secondary, apps="SteamApps")
        write(sd / "steamapps/appmanifest_544550.acf",
              '"AppState" { "appid" "544550" "installdir" "Stationeers Test" }')
        write(self.native / "steamapps/libraryfolders.vdf",
              '"libraryfolders"\n{\n'
              f'  "0" {{ "path" "{sd.as_posix()}" "apps" {{ "544550" "145" }} }}\n'
              f'  "1" {{ "path" "{sd.as_posix()}/" }}\n'
              f'  // "2" {{ "path" "{ignored.as_posix()}" }}\n'
              '  "3" { "path" "relative/library" }\n'
              '  "4" { "path" "broken\0path" }\n}')
        write(self.native / "config/libraryfolders.vdf",
              f'"LibraryFolders" {{ "1"\t"{secondary.as_posix()}" }}')
        self.assertEqual(steam.manifest_game(sd / "steamapps"), new)
        self.assertEqual(steam.find_games(), sorted([old, new]))

    @unittest.skipIf(os.name == "nt", "Linux permits quoted path components and user symlinks")
    def test_symlinks_escapes_and_non_ascii(self):
        lib = self.home / '存储/Steam "Games" \\ 2'
        game = make_game(lib)
        alias = self.home / ".steam/root"
        alias.parent.mkdir(parents=True)
        alias.symlink_to(lib, target_is_directory=True)
        cyclic = self.home / ".steam/steam"
        cyclic.symlink_to(cyclic, target_is_directory=True)
        escaped = str(lib).replace("\\", "\\\\").replace('"', '\\"')
        file = self.native / "steamapps/libraryfolders.vdf"
        write(file, f'"libraryfolders" {{ "1" {{ "path" "{escaped}" }} }}')
        self.assertEqual(steam.find_games(), [game])
        alias.unlink()
        self.assertEqual(steam.find_games(), [game])

    def test_unsafe_or_wrong_manifest(self):
        apps = self.native / "steamapps"
        game = make_game(self.native, "Other")
        file = apps / "appmanifest_544550.acf"
        for app, name in [("1", "Other"), ("", "Other"), ("544550", ".."),
                          ("544550", game.as_posix()), ("544550", "../common/Other"),
                          ("544550", r"..\Other"), ("544550", "")]:
            with self.subTest(name=name, app=app):
                write(file, f'"AppState" {{ "appid" "{app}" "installdir" "{name}" }}')
                self.assertIsNone(steam.manifest_game(apps))
                self.assertEqual(steam.find_games(), [])


class ProcessGuard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.proc = Path(temp.name) / "proc"
        self.proc.mkdir()
        mock = patch.object(steam, "_PROC", self.proc)
        mock.start()
        self.addCleanup(mock.stop)

    def process(self, comm, *args, pid="123"):
        write(self.proc / pid / "comm", comm + "\n")
        write(self.proc / pid / "cmdline", b"\0".join(args) + b"\0")

    def test_wine_paths_and_truncated_names(self):
        for row in [
            ("rocketstation.e",),
            ("rocketstation.exe",),
            ("wine64", rb"Z:\Steam Library\Stationeers\RocketStation.EXE"),
            ("wine", b"/usr/bin/wine", b"/games/Stationeers/rocketstation.exe"),
            ("wine64-preloade", b"/usr/bin/wine64-preloader", rb'"C:\games\rocketstation.exe"'),
            ("wine64", b"/opt/steam/rocketstation.exe", b"-popupwindow"),
        ]:
            with self.subTest(process=row):
                self.process(*row)
                with self.assertRaisesRegex(RuntimeError, "Stationeers is open"):
                    steam.require_closed()

    def test_non_game_arguments_and_installers(self):
        self.process("python3", b"python3", b"setup.py", b"/games/rocketstation.exe")
        self.process("setup", b"setup", b"/games/rocketstation.exe", pid="124")
        self.process("wine64", b"wine64", b"Stationeers-Setup.exe", b"rocketstation.exe", pid="125")
        self.process("rocketstation.e", b"rocketstation.exe-installer", pid="126")
        self.process("wine", b"wine", b"rocketstation_DedicatedServer.exe", pid="127")
        self.process("wine", b"wine", b"otherrocketstation.exe", pid="128")
        self.process("rocketstation.e", b"rocketstation.exe", pid="self")
        (self.proc / "129").mkdir()  # A process exited during enumeration.
        self.assertIsNone(steam.require_closed())

    def test_proc_unavailable(self):
        self.proc.rmdir()
        with self.assertRaisesRegex(RuntimeError, "/proc"):
            steam.require_closed()


if __name__ == "__main__":
    unittest.main()
