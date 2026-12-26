# MHF Mod Manager & Loader

A mod manager and in-game mod loader for **Monster Hunter Frontier** private-server clients (Forward.5, G5 / G5.2, ZZ and any other client you add).
Drop a mod package in, switch it on, press **Launch**: the manager starts the game and loads the mod into the running game. Switch it off and the original game
code is restored: no restart, and nothing is ever written to your save or sent to a server.

> **Inspired by [Relial](https://github.com/Relial)'s Monster Hunter Frontier mod manager.** Thank you, Relial, for the idea and for the original mods this ecosystem grew from.

## Features
- One list of mods **per game profile** (Forward.5, G5.2, ZZ ... add as many as you like, each with its own executables, mods folder and enabled mods).
- Switch mods on/off while the game is running; every mod can have a settings window (generated from `mod.json`, or the mod's own themed page).
- Several mods may hook the same place in the game: the core merges them instead of corrupting each other, and shows a *Conflict* badge when two mods really overlap.
- Launch the game from the manager (plain `.exe` **or a `.lnk` shortcut**, e.g. one made by Locale Emulator so Japanese text is readable), attach automatically, or **Detach from game** so no mod files are "in use".
- Drag & drop installs: `.zip`, `.7z`, `.rar`, `.tar.*`.
- **Overlay window** (off by default): a key you choose opens a small always-on-top panel over the game window where you can switch mods on/off and change their options; move it, resize it, set its opacity and text size in **Settings > Overlay**.
- **Finds your game by itself**: any running exe that has `mhfo.dll` / `mhfo-hd.dll` next to it (Forward.5, G5.2, ZZ ... whatever the exe is called) is added to the matching profile automatically, and the profile of the game that is running gets selected (can be switched off in **Settings > Games**).
- **Stalk the game window** (Settings > Games, off by default): puts a tiny `dinput8.dll` in the game folder (if the folder already has a `dinput8.dll` it is renamed to `dinput8_next.dll` and the stalker forwards to it, so both keep working; turning stalking off puts it back) that starts the manager hidden in the tray when the game starts and closes that instance when the game closes - no service, nothing runs while the game is off. While it is on the manager always has a tray icon, the window's X only hides it to the tray, and **Quit** in the tray menu ends every manager process (stalking stays on). Only one manager runs at a time: starting it again just brings the running one to the front. A manager you opened or have clicked in is never hidden or closed automatically. Under Wine/Proton add `WINEDLLOVERRIDES="dinput8=n,b"` to the game's launch options. **Create desktop shortcut** makes a shortcut that starts the game with mods the same way (`ModManager.pyw --launch`; `--watch` waits for a game started elsewhere).
- **Permanent patch (mods that offer it)**: write a mod's changes into the game DLL with a backup, so the loader is no longer needed; one click restores the original.
- Optional **minimize to system tray**, themes, font and UI scale, per-mod categories, logs and crash dumps (Settings > Logs).
- **Runs without administrator rights** (asks for them only when the game itself runs elevated).
- Runs on **Windows** and on **Linux through Wine / Proton** (see below).

## Mods
| Mod | Page |
|---|---|
| True Raw Display (Forward.5 and G5.2) | https://github.com/WillTheHunter/MHF-True-Raw |
| Fosta Party Manager (Forward.5) | https://github.com/WillTheHunter/MHF-Fosta-Party-Manager |
| Rasta Party Manager (Forward.5, legendary rastas) | https://github.com/WillTheHunter/MHF-Rasta-Party-Manager |

The only package bundled here is **Game Memory Dump (debug)**, a read-only diagnostic used to find game addresses. Everything else is installed from its own page with **Add Mod** (or drag and drop the `.zip` into the window).

## Install and run (Windows)
Two ways:

**Built exe (recommended, no Python needed to run it).** Install any Python 3.9 or newer, then double-click `build_exe.bat`.
It downloads its own private Python 3.13 for the build (your Python is not touched), builds `dist_exe\MHFModManager\MHFModManager.exe`, and deletes the temporary environment.
The result is a normal folder you can zip and share.

**From source.** Run `install_requirements.bat` once, then double-click `ModManager.pyw`.

**No administrator rights are needed**: the manager runs as a normal user and attaches to a game started by the same user. Only if your game itself runs *as administrator* (for example a launcher or shortcut set to "Run as administrator") does Windows block a normal program from attaching: the manager then says so and offers **Restart as administrator**, or you can tick **Settings > Always run as administrator**. Keep the manager in a folder you can write to (not `C:\Program Files`).

### First setup
1. **Settings > Games**: pick a game profile (or *Add game*) and **Add exe...** the game's `mhf.exe` (a `.lnk` shortcut also works). *Set as active* chooses the one that **Launch** starts.
2. The profile's **Version key** (F5, G5, ZZ ...) must match the game version a mod was made for. Use `G5` for G5.2.
3. **Add Mod**, switch it on, press **Launch**. If the game is already running with *Attach automatically* on, the manager attaches by itself.

## Linux (Wine / Proton)
The game is a Windows program, so on Linux it runs under Wine or Proton and the manager runs there too. What matters is **not** how you start the game, but this:

> **The manager and the game must run inside the SAME Wine prefix.** The manager injects its loader into the game process, and a different prefix cannot see that process.

* **Steam is not required.** Any Wine setup works: Steam/Proton, Lutris, Bottles, ProtonUp-Qt-installed Proton, or plain Wine.
* **The manager does not download Wine or Proton for you.** Install one of them yourself (Steam's Proton, or `wine` from your distribution, or Lutris/Bottles).
* **Adding the games to Steam as "Non-Steam Games" is only needed if you choose to run the game through Steam.** That is just the easiest way to get a ready Proton prefix (`steamapps/compatdata/<appid>`). If you launch the game through Lutris/Bottles/plain Wine, use that prefix instead.
* Build the exe **on Windows** with `build_exe.bat` (the manager is a Windows program here too), then copy the finished `dist_exe/MHFModManager` folder to a **normal local disk** of the Linux machine. Do not run it from a VM shared folder or other FUSE mount: Wine cannot load DLLs from there.
* PySide6 is pinned to **6.9.3** in the build scripts on purpose: PySide6 6.10+ needs Windows' `icuuc.dll`, which Wine/Proton do not have (the Qt window then fails with "module not found").
* Japanese text needs a Japanese locale on the Linux side: `sudo locale-gen ja_JP.UTF-8` (Debian/Mint: also `sudo dpkg-reconfigure locales`).

Start it with the helper script that sits next to `MHFModManager.exe`:

```bash
chmod +x run_manager_linux.sh
./run_manager_linux.sh <steam appid of the game's prefix> [path to a Proton folder]    # Steam / Proton
./run_manager_linux.sh /path/to/the/wine/prefix                                        # plain Wine, Lutris, Bottles
```
For a Steam game, the appid is the number of the folder in `~/.local/share/Steam/steamapps/compatdata/` that the game uses (for a Non-Steam shortcut it is the most recently changed folder). If the manager fails to open, run it with `DEBUG_DLL=1` in front: it writes `~/mhf_manager_wine.log`, which names the DLL Wine could not load.
Tested by the author on Linux Mint (Debian Edition) with Steam and Proton; the plain-Wine mode of the script is untested.

## Overlay window
**Settings > Overlay** has an on/off switch, the **toggle key** (click the button, press a key; default Home), position, size, opacity and text size. With the game in front, press the key:
- a small panel opens **on top of the game window** (it is a separate window of the manager, like a hit-zone viewer - nothing is injected into the game for it);
- tick a mod to switch it on/off; **Options** unfolds its settings (`bool`, `int`, `choice`, text from `mod.json`) and every change is saved and applied at once. Mods with their own settings page open it in the manager window;
- drag the title bar to move the panel, drag any edge or corner to resize it, the **X** or the toggle key closes it and gives the keyboard back to the game; position and size are remembered **relative to the game window**, so the panel follows the game when you move it, and it hides when you switch to another program;
- the game has to run **windowed or borderless**: a game in exclusive fullscreen is drawn over every other window. The manager has to stay open. Under Wine/Proton run the manager in the same prefix as the game.
Status: layout and behaviour were tested headless; use in the real game is not yet confirmed.

The overlay keeps its open mod panels, tabs and selections while it is closed; the open panels and scroll position are also restored the next time the manager runs. Mods hidden in the main window (per mod or by category) are not listed, unless **Show hidden** is ticked; hiding does not switch a mod off.

## Permanent patch (optional, per mod)
Mods that support it show a **Permanent patch** box on their settings page. **Apply permanent patch** writes the mod's current options into the game's `mhfo.dll` and saves the original next to it as `mhfo.dll.mhfmm.bak`; **Restore original** puts it back. Close the game first. The manager does this on your PC only (never on the server). If you update the game files, restore first or just let the game's updater replace the DLL. Mods can also offer a *standalone* variant (True Raw on G5.2) that puts a tiny `dinput8.dll` in the game folder instead of patching any file.

## Making a mod
See [`MOD_FORMAT.txt`](MOD_FORMAT.txt) and the header in [`sdk/mhf_core.h`](sdk/mhf_core.h). A mod is a small DLL exporting `ModInit(const MHFCore*)` / `ModShutdown()` plus a `mod.json`; it asks the core to patch or hook instead of touching the game itself, which is what makes mods mergeable and removable at run time.
`mhf_core.dll` is built from `sdk/core.c`:
```
zig cc -target x86-windows-gnu -shared -O2 -Wall sdk/core.c -o core/mhf_core.dll
```

## Safety notes
- The loader works only in the memory of the running game and is undone when you switch a mod off or detach. Nothing is written to your save.
- Mod settings are stored on your own PC (`mods/<game>/<mod>/config.txt`), never on the server.
- Online-game rules differ per server: use mods on servers that allow them.

## Credits
- **WillTheHunter**: author.
- **[Relial](https://github.com/Relial)**: the inspiration for this manager, and the author of the original mods that some of the mods here are ported from.
- **Claude (Anthropic)**: AI pair-programmer.

This is an **AI-assisted project**: it was built by WillTheHunter together with Claude (Anthropic's AI model). WillTheHunter did the reverse engineering, direction, testing and a good part of the work; Claude wrote much of the code and documentation. Everything was tested by hand in the real game.
