# Stationeers One-Click — BepInEx + LaunchPad

**[Stationeers One-Click download page and setup guide](https://nickcapretta4737-beep.github.io/Stationeers-One-Click/)**

Install **BepInEx 5** and the **Stationeers LaunchPad** client together on Windows, Linux or Steam Deck. Stationeers One-Click finds your Steam library, creates the plugin folder and installs both packages while the game stays closed.

| Platform | Download | Alternative |
| --- | --- | --- |
| Windows x64 | [Windows installer](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/latest/download/Stationeers-Setup.exe) | [ZIP with instructions](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/latest/download/Stationeers-Setup.zip) |
| Linux / Steam Deck with Proton | [Linux installer archive](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/latest/download/Stationeers-Setup-Linux.tar.gz) | [Single-file Python app](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/latest/download/Stationeers-Setup-Linux.pyz) |

[Release notes](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/latest/) · [SHA-256 checksums](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/latest/download/SHA256SUMS.txt)

Version 1.2.1 fixes a Linux desktop dialog warning. The Windows downloads are unchanged from 1.1.0.

## Windows

Requires Windows x64 and .NET Framework 4.7.2 or later.

1. Close Stationeers and double-click **Stationeers-Setup.exe**. If you downloaded the ZIP, extract it first.
2. Setup finds your Steam library and starts a fresh installation automatically. If a loader is already installed, review the game folder and click **Check and install**. If prompted for a file, choose `rocketstation.exe` from **Steam → Stationeers → Manage → Browse local files**.
3. When you see **Ready to play**, click **Finish**. Start the game from Steam whenever you want to play. Look for LaunchPad at the bottom of the loading screen.

![Example of a completed installation with the game closed](docs/installed.png)

## Linux and Steam Deck

Use Steam on Linux to play the Windows version of Stationeers through Proton. Setup needs Python 3.8 or newer and uses Zenity, KDialog or a terminal. On Steam Deck, switch to **Desktop Mode**.

1. Close Stationeers. Extract `Stationeers-Setup-Linux.tar.gz` and run **Install.sh** as a program. You can also open a terminal in the extracted folder and run `sh Install.sh`. For the single-file download, run `python3 Stationeers-Setup-Linux.pyz` instead. Use your normal account without `sudo`.
2. Check the detected folder. If asked, select the folder containing `rocketstation.exe`. Find it in Steam under **Stationeers → Manage → Browse local files**.
3. Proton needs to load the game's `winhttp.dll` for BepInEx to start. Setup can add this setting with your permission if it finds a matching, idle Proton prefix (the game's Windows environment). If setup reports that the setting is already active or was added, you're ready to play.

**If setup asks you to configure Proton manually**, open **Steam → Stationeers → Properties → General → Launch Options**. If the field is empty, paste this line.

```text
WINEDLLOVERRIDES="winhttp=n,b" %command%
```

Keep any custom options and use `%command%` only once. If `WINEDLLOVERRIDES` already lists other DLLs, add `winhttp=n,b` inside its quotes, separated by a semicolon. Update an existing `winhttp` entry in place.

Start Stationeers from Steam when you're ready. Look for LaunchPad on the loading screen. See the [Linux guide](linux/README.txt) for terminal options and backups.

## Where does the Stationeers LaunchPad plugin go?

The installer places `StationeersLaunchPad.dll` in `BepInEx/plugins/StationeersLaunchPad` alongside the other client files.

Setup downloads the latest stable [BepInEx 5 Windows x64](https://github.com/BepInEx/BepInEx/releases) and [LaunchPad client](https://github.com/StationeersLaunchPad/StationeersLaunchPad/releases) packages directly from their official GitHub releases. It checks file sizes, verifies the SHA-256 digests when published and validates the ZIP paths before writing to the game.

The [manual installation guide](https://github.com/StationeersLaunchPad/StationeersLaunchPad#installation) uses a first run to create the folder structure. Setup creates those directories itself and leaves [configuration and logs](https://docs.bepinex.dev/articles/user_guide/installation/index.html) to BepInEx on your next normal launch. Key paths in your Stationeers folder are shown below.

```text
rocketstation.exe
winhttp.dll
doorstop_config.ini
BepInEx/
  core/
  config/
  patchers/
  plugins/
    StationeersLaunchPad/
      StationeersLaunchPad.dll
      LaunchPadBooster.dll
      StationeersMods.Interface.dll
      StationeersMods.Shared.dll
```

## Updates and troubleshooting

- A Zenity accessibility warning about `/root/.cache/at-spi/bus_0` concerns desktop prompts. If installation completed successfully, you can keep playing. Use `sh Install.sh --cli` for terminal prompts. No permission changes are needed.
- Run the installer again to check for updates. Matching files are skipped. Setup keeps your other plugins and BepInEx settings. It backs up replaced files, including an incompatible or disabled Doorstop configuration.
- If GitHub limits version checks during a fresh Linux install, setup can download BepInEx 5.4.23.6 and LaunchPad 1.3.0 and verify both against the SHA-256 hashes included in setup. Existing installations wait for a successful update check.
- **Windows** keeps logs and downloads in dated folders under `%LOCALAPPDATA%\StationeersSetup`. The **Backup** folder contains replaced files in their original directory structure. Close the game before restoring them.
- **Linux and Steam Deck** keep backups under `~/.local/state/stationeers-one-click/` or `$XDG_STATE_HOME/stationeers-one-click/` if configured. Close Stationeers and Proton before restoring files.
- If setup finds the old **StationeersMods** loader or a duplicate LaunchPad, move the conflicting copy outside `BepInEx\plugins`. Keep the two `StationeersMods.*` DLLs that ship with LaunchPad.
- If a copy fails, resolve the error and retry. On Windows, setup attempts to undo that package's changes. A successful BepInEx installation stays in place if the LaunchPad step fails.

This independent utility needs a writable Stationeers game folder and internet access to GitHub. The Windows executable is unsigned. Dedicated servers need a different package. No game files or third-party mod binaries are bundled.

## Build and test

**Linux** uses the Python standard library. From the project root, run the following commands to test setup and build both Linux downloads in `dist/`.

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
python3 tools/build_linux.py
```

Run `bash tests/smoke_linux.sh` on Linux to test the packaged installer with live GitHub downloads in a temporary Steam library.

**Windows** uses built-in .NET libraries. Run `src\Build.cmd` on Windows to compile `src\bin\Stationeers-Setup.exe` with the .NET Framework compiler.

To run the offline tests, put [BepInEx_win_x64_5.4.23.6.zip](https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.6/BepInEx_win_x64_5.4.23.6.zip) and [StationeersLaunchPad-client-v1.3.0.zip](https://github.com/StationeersLaunchPad/StationeersLaunchPad/releases/download/v1.3.0/StationeersLaunchPad-client-v1.3.0.zip) in a folder. With the game closed, run `tests\Run.cmd "path to that folder"`. Tests check both hashes and use mock game directories under `tests\bin`. The installer itself looks up current releases each time.
