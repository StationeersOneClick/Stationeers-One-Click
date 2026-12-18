"""Test Linux desktop dialog subprocesses without starting a desktop or the game."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch


LINUX = Path(__file__).resolve().parents[1] / "linux"
sys.path.insert(0, str(LINUX))
ROOT_BUS = "unix:path=/root/.cache/at-spi/bus_0"
USER_BUS = "unix:path=/run/user/1000/at-spi/bus_0"
WARNING = ("(zenity:34548): dbind-WARNING **: 14:38:08.975: Couldn't connect to accessibility bus: "
           "Failed to connect to socket /root/.cache/at-spi/bus_0: Permission denied\n")
FOLDER = "/home/player/Steam Library/Stationeers"
OPTION = 'WINEDLLOVERRIDES="winhttp=n,b" %command%'


def output(value, options):
    """Mirror subprocess text and binary modes."""
    if options.get("text") or options.get("encoding") or options.get("universal_newlines"):
        return value
    return value.encode("utf-8")


class DialogTests(unittest.TestCase):
    def mock(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    def setUp(self):
        self.desktop = {
            "HOME": "/home/player",
            "DISPLAY": ":0",
            "WAYLAND_DISPLAY": "wayland-0",
            "XDG_CURRENT_DESKTOP": "GNOME",
            "XDG_RUNTIME_DIR": "/run/user/1000",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
            "AT_SPI_BUS_ADDRESS": ROOT_BUS,
        }
        self.mock(patch.dict(os.environ, self.desktop, clear=True))
        for name in ("getuid", "geteuid"):
            self.mock(patch.object(os, name, create=True, return_value=1000))
        self.which = self.mock(patch.object(shutil, "which", side_effect={"zenity": "/usr/bin/zenity"}.get))
        self.run = self.mock(patch.object(subprocess, "run"))
        self.popen = self.mock(patch.object(subprocess, "Popen"))
        self.interface = runpy.run_path(str(LINUX / "__main__.py"))["Interface"]

    def exercise_zenity(self):
        parent = dict(os.environ)
        calls = []

        def record(args, **options):
            # Check at launch as well as after the dialog closes. A temporary
            # mutation of the setup process would still leak into other calls.
            self.assertEqual(dict(os.environ), parent)
            child = options.get("env")
            child = dict(os.environ if child is None else child)
            calls.append((args, child))
            self.assertNotEqual(options.get("stderr"), subprocess.DEVNULL)
            if "--progress" in args:
                proc = MagicMock(returncode=0)
                proc.poll.return_value = None
                proc.communicate.return_value = (None, output("", options))
                return proc
            reply = FOLDER + "\n" if "--file-selection" in args else ""
            return subprocess.CompletedProcess(args, 0, output(reply, options), output("", options))

        self.run.side_effect = record
        self.popen.side_effect = record
        ui = self.interface(False)
        self.assertTrue(ui.confirm("Continue?", "Install", "Cancel"))
        self.assertEqual(ui.choose([], False), Path(FOLDER))
        with ui.progress() as update:
            update("Downloading")
        ui.message("Done")
        ui.message("Check this folder", error=True)
        ui.finish("Files installed", needs_option=True)
        self.assertEqual(dict(os.environ), parent)
        self.assertEqual(self.popen.call_count, 1)
        self.assertEqual(self.run.call_count, 5)
        for flag in ("--question", "--file-selection", "--progress", "--info", "--error", "--entry"):
            self.assertTrue(any(flag in args for args, _ in calls), flag)
        self.assertTrue(any("--entry-text=" + OPTION in args for args, _ in calls))
        for args, child in calls:
            with self.subTest(dialog=args[1:]):
                self.assertEqual(Path(args[0]).name, "zenity")
                for key, value in parent.items():
                    if key != "AT_SPI_BUS_ADDRESS":
                        self.assertEqual(child.get(key), value, key)
                if parent["AT_SPI_BUS_ADDRESS"] == ROOT_BUS:
                    address = child.get("AT_SPI_BUS_ADDRESS")
                    if address is not None:
                        self.assertTrue(address.startswith("unix:path="))
                        self.assertNotIn("/root/", address)
                else:
                    self.assertEqual(child.get("AT_SPI_BUS_ADDRESS"), parent["AT_SPI_BUS_ADDRESS"])
                self.assertNotIn("NO_AT_BRIDGE", child)
                self.assertNotEqual(child.get("GTK_A11Y"), "none")

    def test_root_bus_is_removed_or_corrected_for_each_zenity_dialog(self):
        self.exercise_zenity()

    def test_valid_user_bus_is_preserved_for_each_zenity_dialog(self):
        for bus in (USER_BUS, "unix:path=/home/player/.cache/at-spi/bus_0"):
            with self.subTest(bus=bus), patch.dict(os.environ, AT_SPI_BUS_ADDRESS=bus):
                self.run.reset_mock()
                self.popen.reset_mock()
                self.exercise_zenity()

    def test_healthy_alternative_address_survives(self):
        os.environ["AT_SPI_BUS_ADDRESS"] = ROOT_BUS + ",guid=123abc;" + USER_BUS
        self.assertEqual(self.interface(False).env["AT_SPI_BUS_ADDRESS"], USER_BUS)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Unix socket ownership")
    def test_verified_socket_replaces_bad_environment_or_x11_address(self):
        with tempfile.TemporaryDirectory() as temp, socket.socket(socket.AF_UNIX) as bus:
            runtime = Path(temp).resolve()
            path = runtime / "at-spi/bus_0"
            path.parent.mkdir()
            os.environ["XDG_RUNTIME_DIR"] = str(runtime)
            os.geteuid.return_value = runtime.stat().st_uid
            path.touch()
            self.assertNotIn("AT_SPI_BUS_ADDRESS", self.interface(False).env)
            path.unlink()
            bus.bind(str(path))
            bus.listen()
            expected = "unix:path=" + str(path)
            self.assertEqual(self.interface(False).env["AT_SPI_BUS_ADDRESS"], expected)
            os.geteuid.return_value += 1
            self.assertNotIn("AT_SPI_BUS_ADDRESS", self.interface(False).env)
            os.geteuid.return_value -= 1
            del os.environ["WAYLAND_DISPLAY"], os.environ["AT_SPI_BUS_ADDRESS"]
            self.which.side_effect = lambda name: "/usr/bin/" + name
            self.run.return_value = subprocess.CompletedProcess([], 0, f'AT_SPI_BUS(STRING) = "{ROOT_BUS}"\n')
            self.assertEqual(self.interface(False).env["AT_SPI_BUS_ADDRESS"], expected)
            self.assertEqual(self.run.call_args.args[0], ["xprop", "-root", "AT_SPI_BUS"])
            self.run.return_value = subprocess.CompletedProcess([], 0, f'AT_SPI_BUS(STRING) = "{USER_BUS}"\n')
            self.assertNotIn("AT_SPI_BUS_ADDRESS", self.interface(False).env)

    def test_successful_zenity_dialogs_explain_a_persistent_session_problem_once(self):
        os.environ["XDG_RUNTIME_DIR"] = "no-session"
        ui = self.interface(False)
        other = WARNING.replace("/root/.cache", "/home/player/.cache")
        self.run.return_value = subprocess.CompletedProcess([], 0, "", WARNING + other)

        def progress(args, **opts):
            opts["stderr"].write((WARNING + "Other progress message\n").encode())
            return MagicMock(returncode=0)

        self.popen.side_effect = progress
        errors = StringIO()
        with redirect_stderr(errors):
            ui.message("Begin")
            with ui.progress():
                pass
            ui.message("Done")
        self.assertEqual(errors.getvalue().count("--cli"), 1)
        self.assertNotIn("/root/", errors.getvalue())
        self.assertIn("Other progress message", errors.getvalue())
        self.assertEqual(errors.getvalue().count(other), 2)
        self.run.return_value = subprocess.CompletedProcess([], 2, "", WARNING + "Cannot open display\n")
        errors = StringIO()
        with redirect_stderr(errors), self.assertRaises(RuntimeError):
            ui.message("Open")
        self.assertEqual(errors.getvalue(), WARNING + "Cannot open display\n")

    def test_cancel_is_distinct_from_other_dialog_failures(self):
        ui = self.interface(False)
        self.run.side_effect = lambda args, **opts: subprocess.CompletedProcess(
            args, 1, output("", opts), output("", opts))
        self.assertFalse(ui.confirm("Continue?", "Install", "Cancel"))

        diagnostic = "Failed to open display"

        def fail(args, **options):
            if options.get("stderr") is None and not options.get("capture_output"):
                print(diagnostic, file=sys.stderr)
            return subprocess.CompletedProcess(args, 2, output("", options), output(diagnostic + "\n", options))

        self.run.side_effect = fail
        errors = StringIO()
        with redirect_stderr(errors), self.assertRaises(RuntimeError) as error:
            ui.message("Status")
        self.assertIn(diagnostic, errors.getvalue() + str(error.exception))
        self.assertEqual(dict(os.environ), self.desktop)

    def test_cli_uses_terminal_even_on_a_desktop(self):
        out, err = StringIO(), StringIO()
        with patch("builtins.input", side_effect=["yes", FOLDER]), redirect_stdout(out), redirect_stderr(err):
            ui = self.interface(True)
            self.assertTrue(ui.confirm("Continue?", "Install", "Cancel"))
            self.assertEqual(ui.choose([], False), Path(FOLDER))
            with ui.progress() as update:
                update("Downloading")
            ui.message("Check this folder", error=True)
            ui.finish("Files installed", needs_option=True)
        self.assertIn("Downloading", out.getvalue())
        self.assertIn(OPTION, out.getvalue())
        self.assertIn("Check this folder", err.getvalue())
        self.which.assert_not_called()
        self.run.assert_not_called()
        self.popen.assert_not_called()
        self.assertEqual(dict(os.environ), self.desktop)


if __name__ == "__main__":
    unittest.main()
