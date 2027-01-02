"""Settings, installed-mod discovery, archive installation, control-file writing."""
import sys, os, json, shutil, zipfile, tarfile, subprocess, tempfile, re, time

import configparser, uuid
DEFAULT_GAMES = [("F5", "Forward 5 [F5]", "F5"), ("G5", "G5", "G5"), ("ZZ", "ZZ", "ZZ")]
KEY_RE = re.compile(r"[A-Za-z0-9_.\-]{1,16}")
from . import res
ROOT = res.app_dir()
MODS_DIR = os.path.join(ROOT, "mods"); RUN_DIR = os.path.join(ROOT, "runtime"); CORE_DLL = os.path.join(ROOT, "core", "mhf_core.dll")
SETTINGS = os.path.join(ROOT, "settings.json")
LOADER_VERSION = "v1.1.0"
OVERLAY_DEFAULTS = {"enabled": False, "vk": 0x24, "x": 0, "y": 0, "w": 520, "h": 480, "opacity": 92, "scale": 100}

def safe_folder(name):
    f = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "game"
    return f[:60]

def unique_folder(s, name, g=None):
    base = safe_folder(name); f = base; i = 2; used = {x["folder"].lower() for x in s["games"] if x is not g}
    while f.lower() in used: f = "%s (%d)" % (base, i); i += 1
    return f

def new_game(name, version="", paths=None):
    return {"id": "g" + uuid.uuid4().hex[:8], "name": name, "version": version or name.split()[0][:16], "paths": list(paths or []), "selected": 0, "folder": safe_folder(name), "module": ""}

def default_settings():
    games = [{"id": i, "name": n, "version": v, "paths": [], "selected": 0, "folder": safe_folder(n), "module": ""} for i, n, v in DEFAULT_GAMES]
    return {"current": "F5", "games": games, "enabled": {}, "rev": {}, "auto_attach": True, "auto_add": True, "stalk": False, "auto_ignored": [], "tray": False, "run_as_admin": False, "overlay": dict(OVERLAY_DEFAULTS), "hidden_categories": [], "show_hidden": False, "group": True, "collapsed": [],
            "adv_log": False, "crash_dump": True, "theme": "tex", "font": "", "font_scale": 100, "ui_scale": 100, "layout": "list", "start_size": "1280x720", "win_w": 1280, "win_h": 720}

def load_settings():
    s = default_settings()
    try:
        d = json.load(open(SETTINGS, encoding="utf-8"))
        for k in ("auto_attach", "auto_add", "stalk", "ov_key_home", "auto_ignored", "tray", "run_as_admin", "overlay", "rev", "hidden_categories", "show_hidden", "group", "collapsed", "enabled", "adv_log", "crash_dump", "perm_fixed", "theme", "font", "font_scale", "ui_scale", "layout", "start_size", "win_w", "win_h"):
            if k in d: s[k] = d[k]
        if isinstance(d.get("games"), list) and d["games"] and "id" in d["games"][0]:                       # new format
            s["games"] = d["games"]; s["current"] = d.get("current", d["games"][0]["id"])
        elif isinstance(d.get("games"), dict):                                                            # v1.0 format: games keyed by version
            for g in s["games"]:
                old = d["games"].get(g["id"])
                if old: g["paths"] = old.get("paths", []); g["selected"] = old.get("selected", 0)
            s["current"] = d.get("version", "F5")
            if isinstance(d.get("enabled"), dict) and all(isinstance(v, list) for v in d["enabled"].values()): s["enabled"] = d["enabled"]
    except Exception: pass
    for g in list(s["games"]):                                              # the separate "Frontier Z" profile is gone (ZZ covers it): drop it when unused
        if g.get("name") == "Frontier Z" and g.get("version") == "Z" and not g.get("paths") and len(s["games"]) > 1:
            s["games"].remove(g); s["enabled"].pop(g.get("id"), None)
    for g in s["games"]: g.setdefault("folder", safe_folder(g["name"])); g.setdefault("module", ""); g.setdefault("paths", []); g.setdefault("selected", 0)
    ov = dict(OVERLAY_DEFAULTS); ov.update(s.get("overlay") if isinstance(s.get("overlay"), dict) else {}); ov.pop("block", None); s["overlay"] = ov
    if not s.get("ov_key_home") and ov.get("vk") == 0x2D: ov["vk"] = 0x24                 # default toggle key is Home now (Insert was the first default)
    s["ov_key_home"] = True
    if s["current"] not in [g["id"] for g in s["games"]] and s["games"]: s["current"] = s["games"][0]["id"]
    return s

def save_settings(s):
    os.makedirs(ROOT, exist_ok=True); tmp = SETTINGS + ".tmp"
    json.dump(s, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, SETTINGS)

def game_by_id(s, gid): return next((g for g in s["games"] if g["id"] == gid), None)
def game_mods_dir(g):
    p = os.path.join(MODS_DIR, g["folder"]); os.makedirs(p, exist_ok=True); return p
def ensure_game_folders(s):
    """every game instance gets mods/<folder>/ ; mods of the v1.0 flat layout are moved into the first game's folder"""
    os.makedirs(MODS_DIR, exist_ok=True)
    for g in s["games"]: game_mods_dir(g)
    zf = os.path.join(MODS_DIR, "Frontier Z")                                   # leftover folder of the removed "Frontier Z" profile: delete it when no game uses it and it is empty
    if os.path.isdir(zf) and not any(x["folder"].lower() == "frontier z" for x in s["games"]):
        try: os.rmdir(zf)
        except OSError: pass
    flat = [d for d in os.listdir(MODS_DIR) if os.path.isfile(os.path.join(MODS_DIR, d, "mod.json"))]
    if flat and s["games"]:
        dst = game_mods_dir(next((g for g in s["games"] if g["version"] == "F5"), s["games"][0]))
        for d in flat:
            if not os.path.exists(os.path.join(dst, d)): shutil.move(os.path.join(MODS_DIR, d), os.path.join(dst, d))

def rename_game_folder(s, g, newname):
    old = g["folder"]; new = unique_folder(s, newname, g)
    if new != old:
        op, np_ = os.path.join(MODS_DIR, old), os.path.join(MODS_DIR, new)
        if os.path.isdir(op) and not os.path.exists(np_): shutil.move(op, np_)
        g["folder"] = new
    g["name"] = newname; game_mods_dir(g)

# ---------------------------------------------------------------- mod config.txt:  [manager] name/author/description/visible/categories   [mod] options read by the DLL
def _cp():
    c = configparser.ConfigParser(interpolation=None, delimiters=("=",)); c.optionxform = str; return c
def read_cfg_file(path):
    c = _cp()
    try: c.read(path, encoding="utf-8")
    except Exception: pass
    return c
def write_cfg_file(path, c):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("; config.txt - edit here or in the Mod Manager (Edit button).  [manager] = how the mod is shown, [mod] = options read by the mod itself.\n")
        c.write(f, space_around_delimiters=False)
    os.replace(tmp, path)
def split_cats(v): return [x.strip() for x in str(v).replace(";", ",").split(",") if x.strip()]

class Mod:
    def __init__(self, folder, gdir, meta):
        self.folder = folder; self.dir = os.path.join(gdir, folder); self.meta = meta; self.id = meta["id"]
        self.targets = meta.get("targets", {}); self.schema = meta.get("config", []); self.ui = meta.get("ui")
        self.cfg_path = os.path.join(self.dir, "config.txt"); self.reload_info()
    def reload_info(self):
        m = self.meta; c = read_cfg_file(self.cfg_path); mg = c["manager"] if c.has_section("manager") else {}
        self.name = mg.get("name") or m.get("name", self.id); self.author = mg.get("author") or m.get("author", "unknown"); self.version = m.get("version", "1.0")
        self.description = mg.get("description") if "description" in mg else m.get("description", ""); self.visible = str(mg.get("visible", "1")) not in ("0", "false", "no")
        self.categories = split_cats(mg["categories"]) if "categories" in mg else list(m.get("categories", []))
    def supports(self, ver): return ver in self.targets
    def dll(self, ver): return os.path.join(self.dir, self.targets[ver]["dll"])
    @property
    def configurable(self): return bool(self.schema or self.ui)

def read_meta(folder_path):
    d = json.load(open(os.path.join(folder_path, "mod.json"), encoding="utf-8-sig"))
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,48}", str(d.get("id", ""))): raise ValueError("mod.json: 'id' must be letters/digits/_/- (max 48)")
    if not isinstance(d.get("targets"), dict) or not d["targets"]: raise ValueError("mod.json: 'targets' missing")
    for v, t in d["targets"].items():
        if not KEY_RE.fullmatch(v): raise ValueError("mod.json: bad game version key '%s'" % v)
        if not os.path.isfile(os.path.join(folder_path, t.get("dll", ""))): raise ValueError("mod.json: dll '%s' for %s not found in the package" % (t.get("dll"), v))
    return d

class BrokenMod:
    def __init__(self, folder, err): self.folder = folder; self.id = folder; self.name = folder; self.err = err
    version = "?"; author = "?"; description = ""; targets = {}; schema = []; ui = None; configurable = False; visible = True; categories = []
    def supports(self, v): return False

def ensure_cfg(mod):
    """first time: create config.txt from mod.json (+ migrate the old config.ini / schema defaults)"""
    if os.path.isfile(mod.cfg_path): return
    c = _cp(); c["manager"] = {"name": mod.meta.get("name", mod.id), "author": mod.meta.get("author", "unknown"), "description": mod.meta.get("description", ""), "visible": "1", "categories": ", ".join(mod.meta.get("categories", []))}
    c["mod"] = {f["key"]: str(int(f.get("default", 0)) if f.get("type", "bool") in ("bool",) else f.get("default", "")) for f in mod.schema}
    old = os.path.join(mod.dir, "config.ini")
    if os.path.isfile(old):
        oc = read_cfg_file(old)
        if oc.has_section("mod"): c["mod"].update(dict(oc["mod"]))
    try: write_cfg_file(mod.cfg_path, c)
    except OSError: pass

def list_mods(g):
    out = []; gdir = game_mods_dir(g)
    for f in sorted(os.listdir(gdir)):
        p = os.path.join(gdir, f)
        if f.startswith(".") or not os.path.isfile(os.path.join(p, "mod.json")): continue
        try: m = Mod(f, gdir, read_meta(p)); ensure_cfg(m); m.reload_info(); out.append(m)
        except Exception as e: out.append(BrokenMod(f, str(e)))
    return out

def load_cfg(mod):
    vals = {f["key"]: f.get("default", "") for f in mod.schema}; c = read_cfg_file(mod.cfg_path)
    if c.has_section("mod"): vals.update(dict(c["mod"]))
    return vals

def save_cfg(mod, vals, info=None):
    c = read_cfg_file(mod.cfg_path)
    if not c.has_section("mod"): c.add_section("mod")
    for k, v in vals.items(): c["mod"][k] = str(int(v)) if isinstance(v, bool) else str(v)
    if info is not None:
        if not c.has_section("manager"): c.add_section("manager")
        for k, v in info.items(): c["manager"][k] = str(v)
    write_cfg_file(mod.cfg_path, c); mod.reload_info()

# ---------------------------------------------------------------- archives
class ArchiveError(Exception): pass

def _detect(path):
    with open(path, "rb") as f: h = f.read(8)
    if h[:4] == b"PK\x03\x04" or h[:4] == b"PK\x05\x06": return "zip"
    if h[:6] == b"7z\xbc\xaf\x27\x1c": return "7z"
    if h[:4] == b"Rar!": return "rar"
    if h[:2] == b"\x1f\x8b" or h[:3] == b"BZh" or h[:6] == b"\xfd7zXZ\x00" or tarfile.is_tarfile(path): return "tar"
    return None

def _safe_join(base, name):
    dest = os.path.realpath(os.path.join(base, name))
    if not (dest == os.path.realpath(base) or dest.startswith(os.path.realpath(base) + os.sep)): raise ArchiveError("unsafe path in archive: %s" % name)
    return dest

def extract(path, dest):
    kind = _detect(path)
    if kind == "zip":
        with zipfile.ZipFile(path) as z:
            for n in z.namelist(): _safe_join(dest, n)
            z.extractall(dest)
    elif kind == "tar":
        with tarfile.open(path) as t:
            for m in t.getmembers(): _safe_join(dest, m.name)
            t.extractall(dest)
    elif kind == "7z":
        try: import py7zr
        except ImportError: return _extract_external(path, dest, "py7zr is not installed (pip install py7zr)")
        with py7zr.SevenZipFile(path) as z:
            for n in z.getnames(): _safe_join(dest, n)
            z.extractall(dest)
    elif kind == "rar":
        try:
            import rarfile
            with rarfile.RarFile(path) as r:
                for n in r.namelist(): _safe_join(dest, n)
                r.extractall(dest)
        except Exception as e:
            if isinstance(e, ArchiveError): raise
            _extract_external(path, dest, "rar needs 7-Zip or UnRAR installed (%s)" % e)
    else: raise ArchiveError("Unknown archive format (zip, 7z, rar, tar.* supported)")
    # final sweep: nothing may have escaped
    for root, dirs, files in os.walk(dest):
        for n in dirs + files:
            if os.path.islink(os.path.join(root, n)): os.remove(os.path.join(root, n))

def _extract_external(path, dest, why):
    for exe in ("7z", "7za", "7zz", r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if shutil.which(exe) or os.path.isfile(exe):
            r = subprocess.run([shutil.which(exe) or exe, "x", "-y", "-o" + dest, path], capture_output=True, text=True)
            if r.returncode == 0: return
            raise ArchiveError("7-Zip failed: " + (r.stderr or r.stdout)[-300:])
    raise ArchiveError(why)

def install(path, gdir=None):
    """extract an archive into mods\\<id>\\ ; returns the new Mod's id.  Keeps config.ini of a previous install."""
    gdir = gdir or MODS_DIR; os.makedirs(gdir, exist_ok=True); tmp = os.path.join(gdir, ".inst_" + uuid.uuid4().hex[:10]); os.mkdir(tmp)   # NOT tempfile.mkdtemp: on Python 3.13+ that locks the folder to admins only
    try:
        extract(path, tmp)
        root = tmp
        if not os.path.isfile(os.path.join(root, "mod.json")):
            subs = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
            if len(subs) == 1 and os.path.isfile(os.path.join(tmp, subs[0], "mod.json")): root = os.path.join(tmp, subs[0])
            else: raise ArchiveError("No mod.json found in the archive (not a mod package)")
        meta = read_meta(root); dest = os.path.join(gdir, meta["id"]); keep = None
        if os.path.isdir(dest):
            old = os.path.join(dest, "config.txt")
            if os.path.isfile(old): keep = open(old, "rb").read()
            shutil.rmtree(dest)
        shutil.move(root, dest)
        if keep: open(os.path.join(dest, "config.txt"), "wb").write(keep)
        return meta["id"]
    finally: shutil.rmtree(tmp, ignore_errors=True)

def remove_mod(mod): shutil.rmtree(mod.dir, ignore_errors=True)

def fix_permissions(background=True):
    """Folders created by an older build while running as administrator can be locked to admins (Explorer then asks for
    permission to delete them).  Reset the ACL of the manager's data folders to the normal inherited one (icacls /reset)."""
    if os.name != "nt": return
    def run():
        for d in (MODS_DIR, RUN_DIR):
            if not os.path.isdir(d): continue
            try:
                r = subprocess.run(["icacls", d, "/reset", "/T", "/C", "/Q"], capture_output=True, text=True, creationflags=0x08000000, timeout=120)
                mlog("icacls reset %s -> %d %s" % (d, r.returncode, (r.stderr or "").strip()[:200]), force=True)
            except Exception: log_exception("fix_permissions")
    if background: import threading; threading.Thread(target=run, daemon=True).start()
    else: run()

# ---------------------------------------------------------------- control files for the core
def write_active(settings, game, mods):
    os.makedirs(RUN_DIR, exist_ok=True); ver = game["version"] if game else ""; en = settings["enabled"].get(game["id"], []) if game else []
    lines = ["#core 1", "#version=" + ver, "#debug=%d" % (1 if settings.get("adv_log") else 0), "#dump=%d" % (1 if settings.get("crash_dump", True) else 0)]
    for m in mods:                           # load order = id order; merged hooks run in that order
        if isinstance(m, BrokenMod): continue
        if m.id in en and m.supports(ver):
            lines.append("mod|%s|%s|%s|%s|%d" % (m.id, m.dll(ver), m.dir.rstrip("\\/") + os.sep, m.cfg_path, settings["rev"].get(game["id"] + "/" + m.id, 0)))
    text = "\n".join(lines) + "\n"; path = os.path.join(RUN_DIR, "active.txt")
    try:                                     # the manager calls this every second: touch the disk only when something changed, otherwise an open
        with open(path, encoding="utf-8") as f:     # Explorer window on this folder keeps reshuffling and the core in the game re-reads the list non-stop
            if f.read() == text: return
    except (OSError, UnicodeError): pass
    tmp = os.path.join(RUN_DIR, "active.tmp")
    with open(tmp, "w", encoding="utf-8") as f: f.write(text)
    os.replace(tmp, path)

def _clean(x): return str(x).replace("|", "/").replace("\r", " ").replace("\n", " ")
def _atomic(path, text):
    tmp = path + ".tmp"; open(tmp, "w", encoding="utf-8").write(text); os.replace(tmp, path)

def read_status():
    out = {"core": None, "mods": {}}
    try:
        for line in open(os.path.join(RUN_DIR, "status.txt"), encoding="utf-8", errors="replace"):
            p = line.rstrip("\r\n").split("|")
            if p[0] == "core" and len(p) >= 3: out["core"] = p[2]
            elif p[0] == "mod" and len(p) >= 3: out["mods"][p[1]] = (p[2], p[3] if len(p) > 3 else "")
    except OSError: pass
    return out


# ---------------------------------------------------------------- logging / diagnostics
import uuid
import time, traceback, platform, hashlib, zipfile
ADV = False
def manager_log_path(): return os.path.join(RUN_DIR, "manager.log")
def set_adv(on): global ADV; ADV = bool(on)
def mlog(msg, level="INFO", force=False):
    """runtime\\manager.log.  Errors are always written; INFO/DEBUG only while 'Advanced log' is on."""
    if not (ADV or force or level in ("ERROR", "WARN")): return
    try:
        os.makedirs(RUN_DIR, exist_ok=True); t = time.time(); ms = int((t % 1) * 1000)
        with open(manager_log_path(), "a", encoding="utf-8", errors="replace") as f: f.write("%s.%03d [%s] %s\n" % (time.strftime("%H:%M:%S", time.localtime(t)), ms, level, msg))
    except Exception: pass
def rotate_logs():
    for n in ("manager.log", "core.log"):
        p = os.path.join(RUN_DIR, n)
        try:
            if os.path.getsize(p) > 6 * 1024 * 1024: os.replace(p, os.path.join(RUN_DIR, n.replace(".log", ".old.log")))
        except OSError: pass
def log_exception(where):
    mlog("exception in %s:\n%s" % (where, traceback.format_exc()), "ERROR")
def md5(path):
    try: return hashlib.md5(open(path, "rb").read()).hexdigest()
    except Exception: return "?"
def system_report(settings=None):
    try: import PySide6; qt = PySide6.__version__
    except Exception: qt = "?"
    lines = ["Loader %s, frozen=%s" % (LOADER_VERSION, res.FROZEN), "Python %s  PySide6 %s" % (sys.version.split()[0], qt), "OS %s %s (%s)" % (platform.system(), platform.version(), platform.machine()),
             "root %s" % ROOT, "core dll %s md5 %s" % (CORE_DLL, md5(CORE_DLL))]
    try:
        import ctypes; lines.append("admin=%s" % bool(ctypes.windll.shell32.IsUserAnAdmin()))
    except Exception: pass
    if settings:
        lines.append("current game: %s" % settings.get("current"))
        for g in settings.get("games", []): lines.append("game %-18s ver=%s module=%s folder=%s paths=%s selected=%s" % (g["name"], g["version"], g.get("module") or "-", g["folder"], g["paths"], g["selected"]))
        lines.append("enabled: %s" % json.dumps(settings.get("enabled", {}))); lines.append("rev: %s" % json.dumps(settings.get("rev", {})))
    return lines
def mods_report(settings):
    out = []
    for g in settings.get("games", []):
        out.append("== game %s (%s) folder mods\\%s" % (g["name"], g["version"], g["folder"]))
        try: mods = list_mods(g)
        except Exception as e: out.append("  cannot list: %s" % e); continue
        for m in mods:
            if isinstance(m, BrokenMod): out.append("  BROKEN %s: %s" % (m.folder, m.err)); continue
            for v, t in m.targets.items():
                dp = os.path.join(m.dir, t["dll"]); out.append("  %s v%s [%s] dll=%s size=%s md5=%s" % (m.id, m.version, v, t["dll"], os.path.getsize(dp) if os.path.isfile(dp) else "missing", md5(dp)))
            try: out.append("    config.txt: " + open(m.cfg_path, encoding="utf-8", errors="replace").read().replace("\n", " | "))
            except Exception: pass
    return out
def export_diag(path, settings):
    """one zip with everything needed to analyse a crash"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("system.txt", "\n".join(system_report(settings))); z.writestr("mods.txt", "\n".join(mods_report(settings)))
        for n in ("core.log", "core.old.log", "manager.log", "manager.old.log", "status.txt", "active.txt"):
            p = os.path.join(RUN_DIR, n)
            if os.path.isfile(p): z.write(p, n)
        dmps = sorted([f for f in os.listdir(RUN_DIR) if f.lower().endswith(".dmp")]) if os.path.isdir(RUN_DIR) else []
        for f in dmps[-2:]: z.write(os.path.join(RUN_DIR, f), f)
        if os.path.isfile(SETTINGS): z.write(SETTINGS, "settings.json")
    return path


# ---------------------------------------------------------------- shortcuts (.lnk) as game launchers
def parse_lnk(path):
    """minimal reader of a Windows shortcut: {'target','args','workdir'} or None (MS-SHLLINK)"""
    try:
        import struct
        d = open(path, "rb").read()
        if len(d) < 76 or struct.unpack_from("<I", d, 0)[0] != 0x4C: return None
        flags = struct.unpack_from("<I", d, 20)[0]; pos = 76; target = ""
        if flags & 1: pos += 2 + struct.unpack_from("<H", d, pos)[0]
        if flags & 2:
            li = pos; size = struct.unpack_from("<I", d, li)[0]; hdr = struct.unpack_from("<I", d, li + 4)[0]; lf = struct.unpack_from("<I", d, li + 8)[0]
            if lf & 1:
                def cs(o, wide):
                    e = o
                    if wide:
                        while d[e:e + 2] != b"\0\0" or (e - o) % 2: e += 1
                        return d[o:e].decode("utf-16-le", "replace")
                    while d[e] != 0: e += 1
                    return d[o:e].decode("mbcs" if os.name == "nt" else "latin-1", "replace")
                bo = struct.unpack_from("<I", d, li + 16)[0]; so = struct.unpack_from("<I", d, li + 24)[0]
                if hdr >= 0x24 and struct.unpack_from("<I", d, li + 28)[0]:
                    target = cs(li + struct.unpack_from("<I", d, li + 28)[0], True); so2 = struct.unpack_from("<I", d, li + 32)[0]
                    if so2: target += cs(li + so2, True)
                else:
                    target = cs(li + bo, False)
                    if so: target += cs(li + so, False)
            pos += size
        wide = bool(flags & 0x80); out = {}
        for bit, key in ((4, "name"), (8, "rel"), (0x10, "workdir"), (0x20, "args"), (0x40, "icon")):
            if flags & bit:
                n = struct.unpack_from("<H", d, pos)[0]; pos += 2
                if wide: out[key] = d[pos:pos + 2 * n].decode("utf-16-le", "replace"); pos += 2 * n
                else: out[key] = d[pos:pos + n].decode("mbcs" if os.name == "nt" else "latin-1", "replace"); pos += n
        return {"target": target, "args": out.get("args", ""), "workdir": out.get("workdir", ""), "rel": out.get("rel", ""), "icon": out.get("icon", "")}
    except Exception: return None

LAUNCHERS = ("leproc.exe", "leinstaller.exe", "leeditor.exe", "lecontextmenuhandler.exe")
def is_lnk(p): return bool(p) and p.lower().endswith(".lnk")
def lnk_game(path):
    """-> (game_exe_path or '', game_folder or '') for a shortcut: the .exe named in its arguments (Locale Emulator style), else its target; folder = that exe's folder, else the shortcut's working directory"""
    import ntpath
    i = parse_lnk(path)
    if not i: return "", os.path.dirname(path)
    cands = []
    for m in re.finditer(r'"([^"]+?\.exe)"|([A-Za-z]:[\\/][^"]*?\.exe)', i["args"], re.I): cands.append(m.group(1) or m.group(2))
    cands.append(i["target"])
    base = i["workdir"] or ntpath.dirname(i["target"] or path)
    for c in cands:
        if not c: continue
        if not ntpath.isabs(c): c = ntpath.join(base, c)
        if ntpath.basename(c).lower() not in LAUNCHERS: return c, ntpath.dirname(c)
    return "", base
def game_exe_of(path):
    """the real game executable behind a configured path (an .exe itself, or what a shortcut starts)"""
    if is_lnk(path): return lnk_game(path)[0]
    return path
