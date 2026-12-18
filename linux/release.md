**Install BepInEx 5 and Stationeers LaunchPad while the game stays closed.**

Version 1.2.1 fixes a Linux desktop warning. Zenity now ignores a stale root accessibility address and can use a verified socket for your account. If the desktop still reports the same permission issue, setup gives one terminal-mode tip. Other errors remain visible.

**Already installed successfully?** No need to reinstall the mods. Use the new installer for future updates.

### Linux and Steam Deck

1. Close Stationeers. On Steam Deck, switch to Desktop Mode.
2. Download **[Stationeers-Setup-Linux.tar.gz](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/download/v1.2.1/Stationeers-Setup-Linux.tar.gz)** and extract it. Run **Install.sh** as a program, or open a terminal in the extracted folder and run `sh Install.sh`.
3. Confirm the detected Steam folder and follow the Proton prompt. If setup offers to configure the existing Proton prefix, you can approve the change for Stationeers alone.

If setup asks for a manual step, open **Steam → Stationeers → Properties → General → Launch Options**. Paste this line into an empty field.

```text
WINEDLLOVERRIDES="winhttp=n,b" %command%
```

Keep your existing options. Use `%command%` only once and merge `winhttp=n,b` into any existing `WINEDLLOVERRIDES` list.

Requires Python 3.8 or newer and internet access. Use Zenity, KDialog or a terminal. For the [standalone Python download](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/download/v1.2.1/Stationeers-Setup-Linux.pyz), run `python3 Stationeers-Setup-Linux.pyz`. Add `--dry-run` to preview setup.

### Windows

The [Windows x64 installer](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/download/v1.2.1/Stationeers-Setup.exe) and [ZIP with instructions](https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/download/v1.2.1/Stationeers-Setup.zip) are unchanged from 1.1.0. If you already have that version, you can keep using it.

Both installers download the official packages at setup time. This independent community tool is unsigned. Use **SHA256SUMS.txt** to verify your download. [Setup guide and troubleshooting](https://nickcapretta4737-beep.github.io/Stationeers-One-Click/).
