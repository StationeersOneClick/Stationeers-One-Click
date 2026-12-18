"""Exercise the Linux install transaction in private, offline fixtures."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
import installer
from packages import Package


CORE = "BepInEx/core/BepInEx.dll"
PAD = "BepInEx/plugins/StationeersLaunchPad/StationeersLaunchPad.dll"
CONFIG = "doorstop_config.ini"
ENABLED = b"[General]\nenabled=true\ntarget_assembly=BepInEx\\core\\BepInEx.Preloader.dll\n"
LOADER = {CORE: b"MZcore", "BepInEx/core/BepInEx.Preloader.dll": b"MZpreloader",
          "winhttp.dll": b"MZdoorstop", CONFIG: ENABLED}
PLUGIN = {PAD: b"MZclient", "BepInEx/plugins/StationeersLaunchPad/LaunchPadBooster.dll": b"MZbooster"}
MANUAL = (None, None, "No matching prefix")


def write(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)


def snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
            for path in root.rglob("*")}


class InstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.game = root / "Test Library/Stationeers"
        write(self.game / "rocketstation.exe", b"fixture")
        write(self.game / "rocketstation_Data/Managed/Assembly-CSharp.dll", b"fixture")
        self.reg = root / "mock prefix/user.reg"
        write(self.reg, b"original")
        self.edit = (self.reg, b"updated", "Proposed winhttp override")
        self.state = root / "state"
        self.mock(patch.dict(os.environ, XDG_STATE_HOME=str(self.state)))
        self.closed = self.mock(patch.object(installer.steam, "require_closed"))
        self.plan = self.mock(patch.object(installer.proton, "plan_proton", return_value=MANUAL))
        packages = [Package(root / "loader.zip", "v5.4", "loader", "a" * 64, True),
                    Package(root / "client.zip", "v1.3", "client", "b" * 64, False)]
        self.fetch = self.mock(patch.object(installer.packages, "fetch", return_value=packages))
        self.read = self.mock(patch.object(installer.packages, "read_package",
                                          side_effect=lambda pkg, plugin: dict(PLUGIN if plugin else LOADER)))

    def mock(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    def install(self, approved=None):
        return installer.install(self.game, approved, lambda message: None)

    def test_clean_install_and_rerun_without_prefix(self):
        run, count, bep, pad, ready, note = self.install()
        self.assertTrue(self.fetch.call_args.kwargs["fresh"])
        self.assertEqual((count, bep, pad, ready, note), (len(LOADER) + len(PLUGIN), "v5.4", "v1.3", False, MANUAL[2]))
        self.assertEqual(run.parent, self.state / "stationeers-one-click")
        for name, data in {**LOADER, **PLUGIN}.items():
            self.assertEqual((self.game / name).read_bytes(), data)
        for folder in ("config", "plugins", "patchers"):
            self.assertTrue((self.game / "BepInEx" / folder).is_dir())
        self.assertFalse((self.game / "BepInEx/config/BepInEx.cfg").exists())
        report = json.loads((run / "setup.json").read_text(encoding="utf-8"))
        self.assertEqual(set(report["created"]), set(LOADER) | set(PLUGIN))
        self.assertEqual([p["github_digest_verified"] for p in report["downloads"]], [True, False])
        before = snapshot(self.game)
        with patch.object(installer, "_replace") as replace:
            next_run, count, *_ = self.install()
            self.assertFalse(self.fetch.call_args.kwargs["fresh"])
            replace.assert_not_called()
        self.assertNotEqual(next_run, run)
        self.assertEqual(count, 0)
        self.assertFalse((next_run / "Backup").exists())
        self.assertEqual(snapshot(self.game), before)

    def test_upgrade_preserves_custom_settings_and_only_backs_up_replacements(self):
        custom = {CONFIG: ENABLED.replace(b"\\", b"/") + b"redirect_output_log=true\n",
                  "BepInEx/plugins/Other/Other.dll": b"keep", "BepInEx/config/BepInEx.cfg": b"keep"}
        old = {CORE: b"old core", PAD: b"old client", "winhttp.dll": b"old loader"}
        for name, data in {**custom, **old}.items():
            write(self.game / name, data)
        run = self.install()[0]
        for name, data in custom.items():
            self.assertEqual((self.game / name).read_bytes(), data)
        self.assertEqual({k: v for k, v in snapshot(run / "Backup").items() if v is not None}, old)
        for name in old:
            self.assertEqual((self.game / name).read_bytes(), {**LOADER, **PLUGIN}[name])

    def test_disabled_config_and_approved_proton_edit_backed_up_together(self):
        write(self.game / CONFIG, b"disabled")
        self.plan.return_value = self.edit
        run, _, _, _, ready, _ = self.install(self.edit)
        self.assertTrue(ready)
        self.assertEqual(self.reg.read_bytes(), b"updated")
        self.assertEqual((run / "Backup/Proton/user.reg").read_bytes(), b"original")
        self.assertEqual((self.game / CONFIG).read_bytes(), ENABLED)
        self.assertEqual((run / "Backup" / CONFIG).read_bytes(), b"disabled")
        self.plan.return_value = (self.reg, None, "Already configured")
        result = self.install()
        self.assertTrue(result[4])
        self.assertEqual(result[1], 0)

    def test_declined_or_stale_proton_approval_installs_files_only(self):
        self.plan.return_value = self.edit
        for approval in (None, (self.reg, b"stale", self.edit[2])):
            with self.subTest(approval=approval):
                run, _, _, _, ready, _ = self.install(approval)
                self.assertFalse(ready)
                self.assertEqual(self.reg.read_bytes(), b"original")
                self.assertFalse((run / "Backup/Proton").exists())
                self.assertEqual((self.game / PAD).read_bytes(), PLUGIN[PAD])

    def test_proton_becoming_busy_rolls_back_changes(self):
        before = snapshot(self.game)
        self.plan.side_effect = [self.edit, MANUAL]
        with self.assertRaisesRegex(RuntimeError, "Proton"):
            self.install(self.edit)
        self.assertEqual(self.reg.read_bytes(), b"original")
        self.assertEqual(snapshot(self.game), before)

    def test_failure_after_proton_write_restores_registry_and_game(self):
        write(self.game / CORE, b"old")
        before = snapshot(self.game)
        self.plan.return_value = self.edit
        with patch.object(Path, "write_text", side_effect=OSError("report failed")):
            with self.assertRaisesRegex(RuntimeError, "report failed"):
                self.install(self.edit)
        self.assertEqual(self.reg.read_bytes(), b"original")
        self.assertEqual(snapshot(self.game), before)

    def test_plugin_write_failure_restores_existing_loader_and_removes_new_files(self):
        write(self.game / CORE, b"original")
        before = snapshot(self.game)
        replace = os.replace

        def fail_plugin(source, target):
            if target == self.game / PAD:
                raise OSError("plugin write failed")
            replace(source, target)

        with patch.object(os, "replace", side_effect=fail_plugin):
            with self.assertRaisesRegex(RuntimeError, "plugin write failed"):
                self.install()
        self.assertEqual(snapshot(self.game), before)

    def test_backup_failure_prevents_install(self):
        write(self.game / CONFIG, b"disabled")
        before = snapshot(self.game)
        with patch.object(Path, "write_bytes", side_effect=OSError("backup failed")):
            with self.assertRaisesRegex(RuntimeError, "backup failed"):
                self.install()
        self.assertEqual(snapshot(self.game), before)

    def test_invalid_download_or_game_started_during_download_leaves_game_intact(self):
        before = snapshot(self.game)
        self.read.side_effect = [dict(LOADER), ValueError("bad ZIP"),
                                 {**LOADER, CONFIG: b"disabled"}, dict(PLUGIN)]
        for error in ("bad ZIP", "Doorstop"):
            with self.assertRaisesRegex(RuntimeError, error):
                self.install()
            self.assertEqual(snapshot(self.game), before)
        self.read.side_effect = [dict(LOADER), dict(PLUGIN)]
        self.closed.side_effect = [None, RuntimeError("game started")]
        with self.assertRaisesRegex(RuntimeError, "game started"):
            self.install()
        self.assertEqual(snapshot(self.game), before)

    def test_conflicts_stop_before_fetch(self):
        for name in ("winhttp.dll", "BepInEx/core/BepInEx.Core.dll", "BepInEx/plugins/StationeersMods.dll",
                     "BepInEx/plugins/other/StationeersLaunchPad.dll", "BepInEx/patchers"):
            with self.subTest(name=name):
                path = self.game / name
                write(path, b"protected")
                with self.assertRaises(ValueError):
                    self.install()
                self.assertEqual(path.read_bytes(), b"protected")
                path.unlink()
        self.fetch.assert_not_called()

    @unittest.skipUnless(os.name == "posix", "Linux filesystem checks")
    def test_symlink_case_conflict_and_concurrent_setup(self):
        link = self.game / "BepInEx"
        link.symlink_to(self.reg.parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.install()
        link.unlink()
        alias = self.game / "bepinex"
        alias.mkdir()
        with self.assertRaises(ValueError):
            self.install()
        alias.rmdir()
        with installer._locked(self.game), self.assertRaises(RuntimeError):
            self.install()
        self.fetch.assert_not_called()
        self.assertEqual(snapshot(self.reg.parent), {"user.reg": b"original"})


if __name__ == "__main__":
    unittest.main()
