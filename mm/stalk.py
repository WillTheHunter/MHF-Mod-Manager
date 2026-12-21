"""'Stalk the game window': a tiny dinput8.dll placed in the game folder starts the Mod Manager (hidden) when the game starts.
No service, nothing runs when the game is not started.  Removing it = unticking the option in Settings."""
import os, sys, shutil
from . import store, res
MARK = b"MHFMM-STALKER-MARK"
NAME = "dinput8.dll"; CFG = "mhfmm_stalker.txt"

def source(): return os.path.join(store.ROOT, "core", "mhfmm_stalker.dll")
def is_ours(path):
    try:
        with open(path, "rb") as f: b = f.read(); return MARK in b or b"mhfmm_stalker.txt" in b          # (the first builds had no marker, only the config name)
    except OSError: return False
def command():
    if res.FROZEN: return '"%s" --watch' % sys.executable
    pw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe"); py = pw if os.path.isfile(pw) else sys.executable
    return '"%s" "%s" --watch' % (py, os.path.abspath(sys.argv[0]))
NEXT = "dinput8_next.dll"                      # a dinput8.dll that was already in the game folder is renamed to this and the stalker forwards to it
def installed(d): return is_ours(os.path.join(d, NAME))
def flags(d):
    try:
        with open(os.path.join(d, CFG), encoding="utf-8") as f: ln = f.read().split("\n")
        return ln[2].strip().split(",") if len(ln) > 2 else []
    except OSError: return []
def _old_log(d):
    try:
        p = os.path.join(d, "mhfmm_stalker.log")
        if os.path.isfile(p): os.remove(p)                      # older builds wrote their log into the game folder
    except OSError: pass
def install(d, cmd=True, raw=False):
    """put our dinput8.dll into the game folder (an existing foreign one is kept as dinput8_next.dll and still used by the game).  cmd: start the manager with the game;
    raw: also set the G5.2 raw multiplier table to true raw in memory.  -> (ok, message)"""
    dst = os.path.join(d, NAME); nxt = os.path.join(d, NEXT); _old_log(d)
    try:
        if not os.path.isfile(source()): return False, "core/mhfmm_stalker.dll is missing from the Mod Manager folder."
        if os.path.exists(dst) and not is_ours(dst):
            if os.path.exists(nxt): return False, "%s: dinput8.dll and dinput8_next.dll are both there - please remove one of them." % d
            os.replace(dst, nxt)
        try: shutil.copyfile(source(), dst)
        except PermissionError:
            if os.path.exists(dst) and is_ours(dst): pass                # (same file already loaded by a running game)
            else: raise
        with open(os.path.join(d, CFG), "w", encoding="utf-8") as f: f.write((command() if cmd else "") + "\n" + store.ROOT + "\n" + ",".join(x for x, on in (("rawg5", raw),) if on) + "\n")
        return True, "installed in %s" % d
    except OSError as ex: return False, "%s: %s" % (d, ex)
def remove(d):
    _old_log(d)
    try:
        p = os.path.join(d, NAME); nxt = os.path.join(d, NEXT)
        if is_ours(p):
            os.remove(p)
            if os.path.isfile(nxt) and not os.path.exists(p): os.replace(nxt, p)          # give the game folder its own dinput8.dll back
        c = os.path.join(d, CFG)
        if os.path.isfile(c): os.remove(c)
        return True, "removed from %s" % d
    except OSError as ex: return False, "%s: %s (close the game first)" % (d, ex)
def norm(d): return os.path.normcase(os.path.abspath(d))
def raw_dirs(settings): return [d for d in game_dirs(settings) if norm(d) in {norm(x) for x in settings.get("raw_dirs", [])}]
def sync(settings):
    """make every game folder match the settings ('Stalk the game window' and the G5.2 standalone raw).  -> list of problems (usually empty)"""
    bad = []; rd = {norm(x) for x in settings.get("raw_dirs", [])}
    for d in game_dirs(settings):
        want_cmd = bool(settings.get("stalk")); want_raw = norm(d) in rd
        ok, m = install(d, want_cmd, want_raw) if (want_cmd or want_raw) else remove(d)
        if not ok: bad.append(m)
    return bad
def game_dirs(settings):
    out = []
    for g in settings["games"]:
        for p in g["paths"]:
            ex = store.game_exe_of(p) or p; d = os.path.dirname(ex)
            if d and os.path.isdir(d) and d not in out: out.append(d)
    return out
