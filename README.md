# Stationeers One-Click — BepInEx + LaunchPad

**[Stationeers One-Click download page and setup guide](https://stationeersoneclick.github.io/Stationeers-One-Click/)**

Install **BepInEx 5** and the **Stationeers LaunchPad** client together on Windows. Stationeers One-Click finds your Steam library, creates the plugin folder and installs both packages while the game stays closed.

[Download the Windows x64 installer](https://github.com/StationeersOneClick/Stationeers-One-Click/releases/latest/download/Stationeers-Setup.exe) · [ZIP with instructions](https://github.com/StationeersOneClick/Stationeers-One-Click/releases/latest/download/Stationeers-Setup.zip) · [Release notes and checksums](https://github.com/StationeersOneClick/Stationeers-One-Click/releases/latest)

## How to install BepInEx and LaunchPad for Stationeers

1. Close Stationeers and double-click **Stationeers-Setup.exe**. If you downloaded the ZIP, extract it first.
2. Setup finds your Steam library and starts a fresh installation automatically. If a loader is already installed, review the game folder and click **Check and install**. If prompted for a file, choose `rocketstation.exe` from **Steam → Stationeers → Manage → Browse local files**.
3. When you see **Ready to play**, click **Finish**. Start the game from Steam whenever you want to play. Look for LaunchPad at the bottom of the loading screen.

![Example of a completed installation with the game closed](docs/installed.png)

## Where does the Stationeers LaunchPad plugin go?

The installer places `StationeersLaunchPad.dll` in `BepInEx\plugins\StationeersLaunchPad` alongside the other client files.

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

- Run the installer again to check for updates. Matching files are skipped. Setup keeps your other plugins and BepInEx settings. It backs up replaced files, including an incompatible or disabled Doorstop configuration.
- Open `%LOCALAPPDATA%\StationeersSetup` in File Explorer. Each dated folder contains the setup log and available downloads. If any files were replaced, the **Backup** folder contains their previous versions in the original directory structure. Close the game before restoring them.
- If setup finds the old **StationeersMods** loader or a duplicate LaunchPad, move the conflicting copy outside `BepInEx\plugins`. Keep the two `StationeersMods.*` DLLs that ship with LaunchPad.
- If a copy fails, setup attempts to undo that package's changes. A successful BepInEx installation stays in place if the LaunchPad step fails. Resolve the error and retry.

This is an independent, unsigned Windows utility for the Steam client. It requires Windows x64, .NET Framework 4.7.2 or later, a writable game folder and internet access to GitHub. Dedicated servers need a different package. No game files or third-party mod binaries are bundled.

## Build and test

Run `src\Build.cmd` on Windows to compile `src\bin\Stationeers-Setup.exe` with the .NET Framework compiler. The project uses built-in libraries.

To run the offline tests, put [BepInEx_win_x64_5.4.23.6.zip](https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.6/BepInEx_win_x64_5.4.23.6.zip) and [StationeersLaunchPad-client-v1.3.0.zip](https://github.com/StationeersLaunchPad/StationeersLaunchPad/releases/download/v1.3.0/StationeersLaunchPad-client-v1.3.0.zip) in a folder. With the game closed, run `tests\Run.cmd "path to that folder"`. Tests check both hashes and use mock game directories under `tests\bin`. The installer itself looks up current releases each time.
