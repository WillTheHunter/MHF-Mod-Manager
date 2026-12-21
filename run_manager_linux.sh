#!/bin/bash
# Starts MHFModManager.exe INSIDE the Wine prefix of your game (Proton), so it can see the game process and load the mods into it.
#   ./run_manager_linux.sh <steam appid of the game's prefix> [path to a Proton folder]      (Steam / Proton)
#   ./run_manager_linux.sh /path/to/the/wine/prefix                                              (plain Wine, Lutris, Bottles: the prefix the game uses)
# The appid is the number of the folder in  <Steam>/steamapps/compatdata/  that your game uses (for a non-Steam game: Steam shows it in the shortcut's
# properties / the folder with the newest modification date).  MHF_LOCALE=ja_JP.UTF-8 (default) is what makes Japanese text readable (Locale Emulator's job on Windows);
# the locale must exist:  sudo locale-gen ja_JP.UTF-8   (Debian/Mint: also  sudo dpkg-reconfigure locales)
APPID="$1"; PROTON_DIR="$2"
[ -z "$APPID" ] && { sed -n '2,7p' "$0"; exit 1; }
DIR="$(cd "$(dirname "$0")" && pwd)"
# this script must sit next to MHFModManager.exe (the folder dist_exe/MHFModManager made by build_exe.bat)
if [ ! -f "$DIR/MHFModManager.exe" ]; then echo "MHFModManager.exe is not in $DIR"; echo "Copy this script into the folder that contains MHFModManager.exe (dist_exe/MHFModManager)."; exit 1; fi
FS="$(findmnt -no FSTYPE -T "$DIR" 2>/dev/null)"
case "$DIR:$FS" in /mnt/hgfs*|*vmhgfs*|*fuse*) echo "WARNING: $DIR is on a shared/FUSE folder ($FS). Wine often cannot load DLLs from there (QtCore 'module not found'). Copy the whole folder to a normal local disk, e.g. ~/MHFModManager.";; esac
if [ -d "$APPID" ]; then       # a folder was given: plain Wine prefix (not Steam)
  command -v wine >/dev/null || { echo "wine not found in PATH"; exit 1; }
  export WINEPREFIX="$(cd "$APPID" && pwd)" LC_ALL="${MHF_LOCALE:-ja_JP.UTF-8}" LANG="${MHF_LOCALE:-ja_JP.UTF-8}"; echo "Wine prefix: $WINEPREFIX"
  cd "$DIR" && exec wine "$DIR/MHFModManager.exe"
fi
for S in "$HOME/.steam/steam" "$HOME/.local/share/Steam" "$HOME/.var/app/com.valvesoftware.Steam/.local/share/Steam"; do [ -d "$S/steamapps" ] && STEAM="$S" && break; done
[ -z "$STEAM" ] && { echo "Steam folder not found"; exit 1; }
PFX="$STEAM/steamapps/compatdata/$APPID"; [ -d "$PFX/pfx" ] || { echo "No prefix at $PFX (wrong appid, or start the game once from Steam first)"; exit 1; }
if [ -z "$PROTON_DIR" ]; then
  PROTON_DIR="$(ls -d "$STEAM"/compatibilitytools.d/*/ "$STEAM"/steamapps/common/Proton*/ 2>/dev/null | sort -V | tail -n1)"; PROTON_DIR="${PROTON_DIR%/}"
fi
[ -x "$PROTON_DIR/proton" ] || { echo "Proton not found ($PROTON_DIR). Pass the folder as 2nd argument."; exit 1; }
echo "Steam: $STEAM"; echo "Prefix: $PFX"; echo "Proton: $PROTON_DIR"
[ -f "$PFX/version" ] && echo "This prefix was created by Proton: $(cat "$PFX/version")  (use the same Proton as the 2nd argument if it differs from the line above)"
export STEAM_COMPAT_DATA_PATH="$PFX" STEAM_COMPAT_CLIENT_INSTALL_PATH="$STEAM"
export LC_ALL="${MHF_LOCALE:-ja_JP.UTF-8}" LANG="${MHF_LOCALE:-ja_JP.UTF-8}"
# DEBUG_DLL=1 ./run_manager_linux.sh <appid>   -> writes ~/mhf_manager_wine.log (which DLL Wine could not load); send me that file
if [ -n "$DEBUG_DLL" ]; then export WINEDEBUG="err+module,+loaddll"; LOG="$HOME/mhf_manager_wine.log"; echo "Logging to $LOG"
  cd "$DIR" && "$PROTON_DIR/proton" run "$DIR/MHFModManager.exe" > "$LOG" 2>&1; echo "exit code $?"; grep -i "not found\|err:module\|failed" "$LOG" | head -20; exit; fi
cd "$DIR" && exec "$PROTON_DIR/proton" run "$DIR/MHFModManager.exe" "$@"
