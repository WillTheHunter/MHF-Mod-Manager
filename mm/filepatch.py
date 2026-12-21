"""Permanent file patches: write a mod's changes into the game's own DLL (with a backup next to it) so the loader is not needed any more.
A mod's config page (ui.py) provides  file_patch_plan(data, vals) -> list of Entry  and shows a PatchPanel (see patchui.py)."""
import os, re, struct, shutil, hashlib
BAK = ".mhfmm.bak"

class Entry:
    """one change: at file offset `off` the bytes must be `stock` (the original) or `new` (already applied); `accept` may allow other current values"""
    def __init__(self, off, new, stock, name="", accept=None): self.off = off; self.new = bytes(new); self.stock = bytes(stock) if stock is not None else None; self.name = name; self.accept = accept

def sections(data):
    pe = struct.unpack_from("<I", data, 0x3C)[0]; n = struct.unpack_from("<H", data, pe + 6)[0]; opt = struct.unpack_from("<H", data, pe + 20)[0]; out = []
    for i in range(n):
        o = pe + 24 + opt + i * 40; vs, va, rs, rp = struct.unpack_from("<IIII", data, o + 8); out.append((va, max(vs, rs), rp, rs))
    return out

def rva_to_off(data, rva):
    for va, vs, rp, rs in sections(data):
        if va <= rva < va + vs: return rp + rva - va
    raise ValueError("address %X is not inside the DLL's sections" % rva)

def pattern_re(text):
    """'6A 59 ?? E8' -> compiled regex; lookahead so overlapping matches are all counted"""
    parts = []
    for t in text.split():
        parts.append(b"." if t == "??" else re.escape(bytes([int(t, 16)])))
    return re.compile(b"(?=" + b"".join(parts) + b")", re.DOTALL)

def find_all(data, text): return [m.start() for m in pattern_re(text).finditer(data)]

def module_paths(app):
    """every game DLL next to the selected game executable (the profile's 'Game DLL', mhfo.dll, mhfo-hd.dll) - a client may ship both and load either"""
    from . import store
    gp = app.game_path()
    if not gp: return []
    ex = store.game_exe_of(gp) or gp; d = os.path.dirname(ex)
    out = []
    for n in [app.g.get("module") or "", "mhfo.dll", "mhfo-hd.dll"]:
        p = os.path.join(d, n) if n else ""
        if n and os.path.isfile(p) and os.path.normcase(p) not in [os.path.normcase(x) for x in out]: out.append(p)
    return out
def module_path(app):
    m = module_paths(app); return m[0] if m else None

def load(path, kind=None):
    """bytes to patch: the file itself, or for kind 'ecd' (mhfpac.bin, mhfdat.bin ...) the decrypted + decompressed content"""
    raw = open(path, "rb").read()
    if kind != "ecd": return raw
    from . import gamedata as gd
    p = gd.ecd_decode(raw)
    return gd.jkr_decode(p) if p[:4] == b"JKR\x1a" else p
def save(path, data, kind=None):
    if kind != "ecd": return _write(path, data)
    from . import gamedata as gd
    cur = open(path, "rb").read(); like = cur[:16]; p = gd.ecd_decode(cur)
    if p[:4] == b"JKR\x1a":
        try: j = gd.jkr_patch(p, bytes(data))                                   # same compressed layout as the game's own file, only the touched bytes differ
        except Exception: j = gd.jkr_encode(bytes(data))                        # fallback: plain literal stream
    else: j = bytes(data)
    _write(path, gd.ecd_encode(j, like))

def status(path, plan, kind=None):
    """('none'|'original'|'patched'|'mixed'|'unknown', has_backup)"""
    bak = os.path.isfile(path + BAK)
    if not plan: return "none", bak
    data = load(path, kind); st = []
    for e in plan:
        cur = data[e.off:e.off + len(e.new)]
        st.append("patched" if cur == e.new else ("original" if (e.stock is not None and cur == e.stock) or (e.accept and e.stock is None and e.accept(cur)) else "other"))
    if all(s == "patched" for s in st): return "patched", bak
    if all(s == "original" for s in st): return "original", bak
    if all(s in ("patched", "original") for s in st): return "mixed", bak
    return ("modified" if bak else "unknown"), bak

def regex_entries(data, pattern, new_at, stock_byte, new_byte, name):
    """Entry for byte `new_at` (offset inside each match) of every match of the bytes regex `pattern`"""
    return [Entry(m.start() + new_at, new_byte, stock_byte, name) for m in re.finditer(pattern, data)]

def _write(path, data):
    tmp = path + ".mhfmm.tmp"
    with open(tmp, "wb") as f: f.write(data)
    os.replace(tmp, path)

def apply(path, plan, kind=None):
    """returns (ok, message).  The first time (file still original) the whole file is copied to <file>.mhfmm.bak."""
    try:
        if not plan: return False, "Nothing to patch: every option of this mod is switched off."
        data = bytearray(load(path, kind)); bak = path + BAK
        for e in plan:
            cur = bytes(data[e.off:e.off + len(e.new)])
            if cur == e.new: continue
            if e.stock is not None and cur == e.stock: continue
            if e.accept and e.accept(cur): continue
            return False, "%s: the bytes in this DLL are not what this patch expects (%s). It is a different build - nothing was changed." % (e.name or hex(e.off), cur.hex())
        bak_ok = os.path.isfile(bak) and (kind == "ecd" or os.path.getsize(bak) == os.path.getsize(path))            # an existing backup is never replaced (several mods can patch the same DLL)
        if not bak_ok:
            if not all(bytes(data[e.off:e.off + len(e.new)]) == e.stock for e in plan if e.stock is not None):
                return False, "This DLL is already modified and there is no usable backup of the original next to it, so a restore would not be possible. Put the original DLL back first."
            shutil.copy2(path, bak)
        for e in plan: data[e.off:e.off + len(e.new)] = e.new
        save(path, bytes(data), kind); return True, "Patched %s (backup: %s)." % (os.path.basename(path), os.path.basename(bak))
    except PermissionError: return False, "Windows would not let the file be written. Close the game, press 'Detach from game' (or close the manager's hold on it) and try again."
    except OSError as ex: return False, "Could not write the file: %s" % ex

def restore(path):
    bak = path + BAK
    try:
        if not os.path.isfile(bak): return False, "There is no backup next to the DLL, so there is nothing to restore."
        shutil.copy2(bak, path); os.remove(bak); return True, "Original %s restored." % os.path.basename(path)
    except PermissionError: return False, "Windows would not let the file be written. Close the game and try again."
    except OSError as ex: return False, "Could not restore the file: %s" % ex
