"""Desktop and terminal entry point for Stationeers One-Click."""

import argparse
from contextlib import contextmanager, nullcontext
import html
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import quote

if sys.version_info < (3, 8):
    sys.exit("Stationeers One-Click requires Python 3.8 or newer.")

import installer
import proton
import steam


TITLE = "Stationeers One-Click"
MANUAL = (
    "In Steam, open Stationeers → Properties → General → Launch Options.\n"
    "If the field is empty, paste this line before you play.\n\n"
    + proton.LAUNCH_OPTION + "\n\n"
    "Keep existing options. Use %command% once and merge winhttp=n,b "
    "into any existing WINEDLLOVERRIDES list."
)


class Cancelled(Exception):
    pass


# AT-SPI can get a stale root address from the environment or X11. Never
# change the desktop, relax socket permissions or turn off the user's bridge.
_ROOT_SOCKET = r"/(?:root/\.cache|run/user/0)/at-spi/bus(?:_[0-9]+(?:\.[0-9]+)?)?"
_ROOT_ADDRESS = re.compile(r"unix:path=" + _ROOT_SOCKET + r"(?:,guid=[a-fA-F0-9]+)?")
_ROOT_WARNING = re.compile(
    r"\(zenity:\d+\): dbind-WARNING \*\*: \d\d:\d\d:\d\d(?:\.\d+)?: "
    r"Couldn't connect to accessibility bus: Failed to connect to socket "
    + _ROOT_SOCKET + r": Permission denied"
)


def _user_bus(env):
    """Use only this user's socket for the current local display, if available."""
    display = env.get("DISPLAY", "")
    if not re.fullmatch(r"(?::\d+(?:\.\d+)?)?", display) or env.get("AT_SPI_DISPLAY"):
        return None
    uid = os.geteuid()
    runtime = Path(env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}")
    if not runtime.is_absolute():
        return None
    path = runtime / "at-spi" / ("bus" + display.replace(":", "_"))
    try:
        info = path.lstat()
        if info.st_uid == uid and stat.S_ISSOCK(info.st_mode) and path.resolve(strict=True) == path:
            return "unix:path=" + quote(str(path))
    except (OSError, RuntimeError):
        pass
    return None


def _zenity_env():
    env = os.environ.copy()
    address = env.get("AT_SPI_BUS_ADDRESS", "")
    if address:
        entries = [a for a in address.split(";") if not _ROOT_ADDRESS.fullmatch(a)]
        if entries:
            env["AT_SPI_BUS_ADDRESS"] = ";".join(entries)
            return env
        del env["AT_SPI_BUS_ADDRESS"]
    elif not env.get("DISPLAY") or env.get("WAYLAND_DISPLAY") or env.get("AT_SPI_DISPLAY"):
        return env
    replacement = _user_bus(env)
    if not replacement:
        return env
    if not address:
        # Only override an X11 property if it actually names the root socket.
        if not shutil.which("xprop"):
            return env
        try:
            prop = subprocess.run(["xprop", "-root", "AT_SPI_BUS"], capture_output=True,
                                  text=True, timeout=1, env=env)
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            return env
        if prop.returncode or not _ROOT_ADDRESS.fullmatch(prop.stdout.partition("=")[2].strip().strip('"')):
            return env
    env["AT_SPI_BUS_ADDRESS"] = replacement
    return env


class Interface:
    def __init__(self, terminal):
        self.tool = None
        if not terminal and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            kde = "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
            for tool in (("kdialog", "zenity") if kde else ("zenity", "kdialog")):
                if shutil.which(tool):
                    self.tool = tool
                    break
        self.env = _zenity_env() if self.tool == "zenity" else None
        self.accessibility_notice = False

    def _diagnostics(self, text, code):
        """Keep failures and other diagnostics intact, even on mixed lines."""
        for line in (text or "").splitlines(keepends=True):
            if self.tool == "zenity" and code == 0 and _ROOT_WARNING.fullmatch(line.strip()):
                if not self.accessibility_notice:
                    self.accessibility_notice = True
                    # X11 may have supplied the address without xprop installed.
                    socket = _user_bus(self.env)
                    if socket and not self.env.get("AT_SPI_BUS_ADDRESS"):
                        self.env["AT_SPI_BUS_ADDRESS"] = socket
                    else:
                        print("Zenity couldn't reach the accessibility service. "
                              "For terminal prompts, use --cli.", file=sys.stderr)
            else:
                sys.stderr.write(line)

    def _command(self, kind, message, *extra):
        if self.tool == "zenity":
            return ["zenity", "--title=" + TITLE, "--width=490", "--" + kind,
                    "--text=" + html.escape(message, quote=False), *extra]
        return ["kdialog", "--title", TITLE, "--" + kind, message, *extra]

    def _show(self, args, allow_cancel=False):
        result = subprocess.run(args, stdout=subprocess.PIPE, text=True, env=self.env,
                                stderr=subprocess.PIPE if self.tool == "zenity" else None,
                                errors="replace")
        self._diagnostics(result.stderr, result.returncode)
        if result.returncode == 1 and allow_cancel:
            raise Cancelled
        if result.returncode:
            raise RuntimeError("Cannot open a desktop dialog. Run setup from a terminal with --cli.")
        return result.stdout.rstrip("\n")

    def message(self, message, error=False):
        if not self.tool:
            print(message, file=sys.stderr if error else sys.stdout)
            return
        kind = "error" if error else ("info" if self.tool == "zenity" else "msgbox")
        self._show(self._command(kind, message))

    def confirm(self, message, accept, decline):
        if self.tool == "zenity":
            args = self._command("question", message, "--ok-label=" + accept,
                                 "--cancel-label=" + decline, "--default-cancel")
        elif self.tool == "kdialog":
            args = self._command("yesno", message, "--yes-label", accept, "--no-label", decline)
        else:
            return input(message + "\n" + accept + "? [y/N] ").strip().lower() in ("y", "yes")
        try:
            self._show(args, allow_cancel=True)
            return True
        except Cancelled:
            return False

    def choose(self, games, unattended):
        if len(games) == 1:
            return games[0]
        title = "Choose the Stationeers folder containing rocketstation.exe"
        if unattended:
            detail = "Multiple installations found." if games else "Could not find Stationeers."
            raise ValueError(f"{detail} Specify the game folder with --game-dir.")
        if self.tool == "zenity":
            args = ["zenity", "--file-selection", "--directory", "--title=" + title]
            if games:
                args.append("--filename=" + str(games[0].parent) + "/")
            answer = self._show(args, allow_cancel=True)
        elif self.tool == "kdialog":
            start = games[0].parent if games else Path.home()
            answer = self._show(["kdialog", "--title", title, "--getexistingdirectory", str(start)],
                                allow_cancel=True)
        else:
            for number, game in enumerate(games, 1):
                print(f"  {number}. {game}")
            answer = input(title + (" (number or path)" if games else "") + "\n> ").strip()
            if answer.isdigit() and 1 <= int(answer) <= len(games):
                return games[int(answer) - 1]
        if not answer:
            raise Cancelled
        return Path(answer).expanduser()

    @contextmanager
    def progress(self):
        if not self.tool:
            yield lambda status: print(status, flush=True)
            return
        label = "Setting up BepInEx and LaunchPad. Keep Stationeers closed."
        if self.tool == "zenity":
            args = self._command("progress", label, "--pulsate", "--auto-close", "--no-cancel")
        else:
            args = self._command("passivepopup", label, "60")
        # A progress dialog stays open throughout downloads. A file avoids
        # filling a stderr pipe while we're still sending status updates.
        with tempfile.TemporaryFile() if self.tool == "zenity" else nullcontext() as errors:
            with self._progress_process(args, errors) as update:
                yield update

    @contextmanager
    def _progress_process(self, args, errors):
        process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                   text=True, stderr=errors, env=self.env)

        def update(message):
            if self.tool == "zenity" and process.poll() is None:
                try:
                    process.stdin.write("# " + message + "\n")
                    process.stdin.flush()
                except BrokenPipeError:
                    pass
        try:
            yield update
        finally:
            if self.tool == "kdialog" and process.poll() is None:
                process.terminate()
            try:
                process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
            if errors is not None:
                errors.seek(0)
                self._diagnostics(errors.read().decode("utf-8", "replace"), process.returncode)

    def finish(self, summary, needs_option):
        if not needs_option:
            self.message(summary + "\n\nStart Stationeers from Steam when you're ready to play.")
        elif self.tool:
            # A selectable text field lets players copy the exact option on Deck.
            text = summary + "\n\n" + MANUAL.replace(proton.LAUNCH_OPTION + "\n\n", "")
            if self.tool == "zenity":
                args = self._command("entry", text, "--entry-text=" + proton.LAUNCH_OPTION,
                                     "--ok-label=Finish")
            else:
                args = self._command("inputbox", text, proton.LAUNCH_OPTION)
            self._show(args, allow_cancel=True)
        else:
            self.message(summary + "\n\n" + MANUAL)


def execute(args, ui):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("Use this package on Linux. Windows players should download Stationeers-Setup.exe.")
    if os.geteuid() == 0:
        raise RuntimeError("Run setup as your regular Steam user without sudo.")
    folder = args.game_dir.expanduser() if args.game_dir else ui.choose(steam.find_games(), args.yes)
    game = folder.resolve(strict=True)
    installer.check_game(game)
    plan = proton.plan_proton(game)
    path, proposed, note = plan
    intro = ("Install or update BepInEx 5 and Stationeers LaunchPad?\n\n"
             f"{game}\n\nSetup downloads both packages from GitHub and backs up replaced files. "
             "The game stays closed.")
    if args.dry_run:
        result = f"Preview only. No downloads or changes.\n\n{game}\n{installer.PLUGIN}\n\n{note}"
        if not path or (proposed and args.proton == "manual"):
            result += "\n\n" + MANUAL
        ui.message(result)
        return
    if not args.yes and not ui.confirm(intro, "Install", "Cancel"):
        raise Cancelled
    approved = None
    if proposed:
        ask = ("Configure Proton for Stationeers?\n\n" + note +
               "\n\nSetup backs up this registry file first.\n" + str(path) +
               "\n\nChoose Manual to use Steam Launch Options instead.")
        if args.proton == "auto" or (args.proton == "ask" and not args.yes
                                     and ui.confirm(ask, "Configure Proton", "Manual")):
            approved = plan
    with ui.progress() as status:
        run, count, loader, pad, ready, note = installer.install(game, approved, status)
    title = "Setup complete" if ready else "Files installed · Check Steam Launch Options"
    detail = f"{count} files changed" if count else "All files were already up to date"
    ui.finish(f"{title}\n\nBepInEx {loader}  ·  LaunchPad {pad}\n{game}\n"
              f"{detail}\n\nSetup files\n{run}\n\n{note}", not ready)


def main():
    parser = argparse.ArgumentParser(description="Install BepInEx 5 and LaunchPad for Stationeers on Proton.")
    parser.add_argument("--version", action="version", version=f"{TITLE} {installer.VERSION}")
    parser.add_argument("--game-dir", type=Path, help="folder containing rocketstation.exe")
    parser.add_argument("--cli", action="store_true", help="use terminal prompts")
    parser.add_argument("--yes", action="store_true", help="install game files without prompts")
    parser.add_argument("--proton", choices=("ask", "manual", "auto"), default="ask",
                        help="ask (manual with --yes), leave unchanged, or configure if safe")
    parser.add_argument("--dry-run", action="store_true", help="preview without downloading or writing files")
    args = parser.parse_args()
    ui = Interface(args.cli or args.yes or args.dry_run)
    try:
        execute(args, ui)
    except Cancelled:
        return 0
    except (KeyboardInterrupt, EOFError):
        return 130
    except Exception as error:
        try:
            ui.message(str(error), error=True)
        except (OSError, RuntimeError):
            print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
