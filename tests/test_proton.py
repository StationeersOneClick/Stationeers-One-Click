"""Offline tests for the read-only Stationeers Proton override planner."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
import proton


HEADER = (b"WINE REGISTRY Version 2\n"
          b";; All keys relative to \\\\User\\\\S-1-5-21-0-0-0-1000\n\n#arch=win64\n\n")
EXISTING = (b"[Software\\\\Valve\\\\Steam] 1710000000\n#time=1da000000000000\n"
            b'"State"=dword:00000001\n"Binary"=hex:01,02,\\\n  03,04\n'
            b'@=str(2):"C:\\\\Steam"\n"Text"="value \\"one\\""\n')
APP = rb"[Software\\Wine\\AppDefaults\\rocketstation.exe\\DllOverrides]"
GLOBAL = rb"[Software\\Wine\\DllOverrides]"
SETTING = b'"winhttp"="native,builtin"\n'


class ProtonPlanTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.apps = self.root / "Steam Library/steamapps"
        self.game = self.apps / "common/Stationeers"
        (self.game / "rocketstation_Data/Managed").mkdir(parents=True)
        (self.game / "rocketstation.exe").touch()
        (self.game / "rocketstation_Data/Managed/Assembly-CSharp.dll").touch()
        self.manifest = self.apps / "appmanifest_544550.acf"
        self.manifest.write_bytes(b'"AppState"\n{\n"appid" "544550"\n"installdir" "Stationeers"\n}\n')
        self.prefix = self.apps / "compatdata/544550/pfx"
        (self.prefix / "drive_c").mkdir(parents=True)
        self.reg = self.prefix / "user.reg"
        self.reg.write_bytes(HEADER + EXISTING)
        # All process checks use a fixture. No live Steam or Wine state is required.
        self.proc = self.root / "proc"
        (self.proc / "self").mkdir(parents=True)
        (self.proc / "self/comm").write_bytes(b"python\n")
        for mocked in (
            patch.object(proton, "_PROC", self.proc),
            patch.object(os, "geteuid", return_value=self.root.stat().st_uid, create=True),
            patch.dict(os.environ, WINEPREFIX="", STEAM_COMPAT_DATA_PATH="", WINEDLLOVERRIDES=""),
        ):
            mocked.start()
            self.addCleanup(mocked.stop)

    def manual(self):
        path, update, message = proton.plan_proton(self.game)
        self.assertIsNone(path)
        self.assertIsNone(update)
        self.assertTrue(message)

    def test_only_app_specific_key_is_added_and_rerunning_is_safe(self):
        before = self.reg.read_bytes()
        path, update, _ = proton.plan_proton(self.game)
        self.assertEqual(path, self.reg)
        self.assertEqual(update, before + b"\n" + APP + b"\n" + SETTING)
        self.assertEqual(self.reg.read_bytes(), before)
        self.assertNotIn(GLOBAL, update)
        self.reg.write_bytes(update)
        self.assertEqual(proton.plan_proton(self.game)[:2], (self.reg, None))
        self.assertEqual(self.reg.read_bytes(), update)

    def test_preserve_other_keys_values_and_line_endings(self):
        other = APP.replace(b"rocketstation.exe", b"other.exe") + b'\n"winhttp"="builtin"\n'
        current = (APP.upper() + b' 1710000000\n#time=1da000000000000\n"version"="builtin"\n'
                   + b'"Binary"=hex:ff,ee,\\\n  dd,cc\n')
        for newline in (b"\n", b"\r\n"):
            with self.subTest(newline=newline):
                before = (HEADER + other + current + b"\n" + EXISTING).replace(b"\n", newline)
                self.reg.write_bytes(before)
                path, update, _ = proton.plan_proton(self.game)
                self.assertEqual(path, self.reg)
                expected = HEADER + other + current + SETTING + b"\n" + EXISTING
                self.assertEqual(update, expected.replace(b"\n", newline))
                self.assertEqual(self.reg.read_bytes(), before)

    def test_equivalent_global_or_specific_override_is_left_alone(self):
        for section in (GLOBAL, APP):
            for setting in (b'"WinHTTP"="n,b"\n', b'"winhttp"="Native, Builtin"\n', SETTING):
                with self.subTest(key=section, value=setting):
                    self.reg.write_bytes(HEADER + section + b"\n" + setting)
                    self.assertEqual(proton.plan_proton(self.game)[:2], (self.reg, None))

    def test_conflicting_settings_or_duplicate_sections(self):
        for data in (APP + b'\n"winhttp"="builtin"\n', GLOBAL + b'\n"winhttp"=""\n',
                     APP + b'\n"*winhttp"="builtin"\n', APP + b'\n"winhttp"=dword:00000000\n',
                     APP + b"\n" + SETTING * 2, APP + b"\n" + APP.lower() + b"\n",
                     APP + b"\n" + SETTING + GLOBAL + b'\n"winhttp"="b,n"\n'):
            with self.subTest(data=data):
                self.reg.write_bytes(HEADER + data)
                self.manual()
                self.assertEqual(self.reg.read_bytes(), HEADER + data)

    def test_unrecognized_or_truncated_registry(self):
        for data in (b"", HEADER, HEADER.replace(b"win64", b"win32") + EXISTING,
                     b"Windows Registry Editor Version 5.00\n", HEADER + b"[broken\n",
                     HEADER + APP + b'\n"winhttp"="broken\n', HEADER + EXISTING + b"#link\n",
                     HEADER + EXISTING + b'"Bad"=hex:01,\\\n', HEADER + EXISTING + b"\0\n",
                     HEADER + EXISTING + b"\r\n", HEADER + EXISTING + b"invalid data\n",
                     HEADER + APP.replace(b"Software", rb"\x53oftware") + b"\n",
                     HEADER.replace(b"User", b"Machine") + EXISTING):
            with self.subTest(data=data):
                self.reg.write_bytes(data)
                self.manual()

    def test_missing_prefix_never_created_and_other_app_never_used(self):
        other = self.prefix.parent.with_name("123456")
        self.prefix.parent.rename(other)
        self.manual()
        self.assertFalse(self.prefix.parent.exists())
        self.assertEqual((other / "pfx/user.reg").read_bytes(), HEADER + EXISTING)

    def test_manifest_must_match_both_game_and_app_id(self):
        for manifest in (b'"appid" "544550" "installdir" "Other"',
                         b'"appid" "123456" "installdir" "Stationeers"', b""):
            with self.subTest(data=manifest):
                self.manifest.write_bytes(manifest)
                self.manual()

    def test_custom_prefix_or_overrides_are_not_guessed(self):
        for name in ("WINEPREFIX", "STEAM_COMPAT_DATA_PATH", "WINEDLLOVERRIDES"):
            with self.subTest(name=name), patch.dict(os.environ, {name: "winhttp=b,n"}):
                self.manual()

    @unittest.skipUnless(os.name == "posix", "Unix hard links")
    def test_hard_linked_registry(self):
        os.link(self.reg, self.root / "another.reg")
        self.manual()

    @unittest.skipUnless(os.name == "posix", "Unix symbolic links")
    def test_symlinked_prefix_and_files_are_rejected(self):
        for path in (self.prefix, self.reg, self.manifest):
            with self.subTest(path=path):
                moved = self.root / path.name
                path.rename(moved)
                path.symlink_to(moved)
                self.manual()
                path.unlink()
                moved.rename(path)

    def test_running_wine_and_unknown_process_state(self):
        pid = self.proc / "123"
        pid.mkdir()
        for name in (b"wineserver", b"wineserver64", b"rocketstation.e", b"wine64", b"proton"):
            with self.subTest(name=name):
                (pid / "comm").write_bytes(name + b"\n")
                self.manual()
        (self.proc / "self/comm").unlink()
        self.manual()

    @unittest.skipUnless(os.name == "posix", "Proton uses Unix flock")
    def test_proton_lock_is_probed_without_truncating_it(self):
        import fcntl
        lock = self.prefix.parent / "pfx.lock"
        lock.write_bytes(b"unchanged")
        with lock.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            self.manual()
        self.assertEqual(proton.plan_proton(self.game)[0], self.reg)
        self.assertEqual(lock.read_bytes(), b"unchanged")

    def test_registry_changed_during_planning(self):
        def race(data):
            self.reg.write_bytes(data + b";another writer\n")
            return data + SETTING
        with patch.object(proton, "_plan_bytes", side_effect=race):
            self.manual()
        self.assertTrue(self.reg.read_bytes().endswith(b";another writer\n"))

    def test_manual_option(self):
        self.assertEqual(proton.LAUNCH_OPTION, 'WINEDLLOVERRIDES="winhttp=n,b" %command%')


if __name__ == "__main__":
    unittest.main()
