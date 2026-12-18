STATIONEERS ONE-CLICK 1.2.1
Linux and Steam Deck with Proton

Install BepInEx 5 and the LaunchPad client for the Windows version of
Stationeers running through Proton. Setup never starts Steam or the game.

You need Python 3.8 or newer, internet access to GitHub and permission to
write to your game folder. Use your normal account without sudo. Setup
can show dialogs with Zenity or KDialog, or run in a terminal.

INSTALL

1. On Steam Deck, switch to Desktop Mode. Close Stationeers.
2. Extract Stationeers-Setup-Linux.tar.gz and run Install.sh as a program.
   You can also open a terminal in the extracted folder and run

       sh Install.sh

   If you downloaded the standalone Python app instead, open a terminal
   in its folder and run

       python3 Stationeers-Setup-Linux.pyz

3. Check the game folder. If asked, select the folder with rocketstation.exe.
   In Steam, choose Stationeers > Manage > Browse local files to find it.
4. Follow the Proton prompt below. Then start Stationeers from Steam when
   you want to play. Look for LaunchPad on the loading screen.

PROTON

Proton needs to use the copy of winhttp.dll in the Stationeers folder
for BepInEx to start. Setup can add this preference for rocketstation.exe
with your permission when it finds the game's existing, idle Proton prefix.
If the setting is already active or setup added it, you're done.

If setup asks you to use the manual option, open Steam > Stationeers >
Properties > General > Launch Options. Paste this line if the field is empty.

    WINEDLLOVERRIDES="winhttp=n,b" %command%

Keep any other options. Use %command% only once. If WINEDLLOVERRIDES is
already set, add winhttp=n,b to its quoted list, separated by a semicolon.
Update an existing winhttp entry in place. For example, to keep a dinput8
override and the -windowed option, the combined line would be

    WINEDLLOVERRIDES="dinput8=n,b;winhttp=n,b" %command% -windowed

TERMINAL OPTIONS

Add these flags after the command you used above.

    --cli              Use terminal prompts.
    --game-dir PATH    Select the folder containing rocketstation.exe.
    --yes              Approve the game file installation only.
    --proton ask       Ask before changing the Proton setting (default).
    --proton manual    Leave the Proton prefix alone and use launch options.
    --proton auto      Authorize the setting if setup can apply it safely.
    --dry-run          Preview the installation without changing the game.
    --version          Print the setup version.

To preview a specific game folder, replace the sample path below.

    sh Install.sh --cli --game-dir "/path/to/Stationeers" --dry-run

UPDATES AND BACKUPS

If Zenity reports an accessibility bus warning after a successful install,
you can keep playing. It affects desktop prompts. For terminal prompts,
run sh Install.sh --cli from the extracted folder. Do not use sudo.

Run setup again to check for updates. LaunchPad belongs in
BepInEx/plugins/StationeersLaunchPad/ inside the game folder.
Backups are kept under ~/.local/state/stationeers-one-click/ or
$XDG_STATE_HOME/stationeers-one-click/ if configured. Close the game and
Proton before restoring files.

Official project downloads and checksums
https://github.com/nickcapretta4737-beep/Stationeers-One-Click/releases/latest/
