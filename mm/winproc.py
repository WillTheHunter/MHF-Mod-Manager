"""Windows process helpers (ctypes): find the game, list modules, inject the core, call its exports."""
import os, sys, struct, time
IS_WIN = os.name == "nt"
if IS_WIN:
    import ctypes, ctypes.wintypes as wt
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wt.HANDLE; k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k.VirtualAllocEx.restype = ctypes.c_void_p; k.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
    k.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k.CreateRemoteThread.restype = wt.HANDLE; k.CreateRemoteThread.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    k.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]; k.QueryFullProcessImageNameW.restype = wt.BOOL
    k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    class PE32(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
                    ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD), ("szExeFile", ctypes.c_char * 260)]
    class ME32(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD), ("th32ProcessID", wt.DWORD), ("GlblcntUsage", wt.DWORD), ("ProccntUsage", wt.DWORD),
                    ("modBaseAddr", ctypes.c_void_p), ("modBaseSize", wt.DWORD), ("hModule", wt.HANDLE), ("szModule", ctypes.c_char * 256), ("szExePath", ctypes.c_char * 260)]

def is_wine():
    """True when running under Wine / Proton (Linux)"""
    try: ctypes.windll.ntdll.wine_get_version; return True
    except Exception: return False

def is_admin():
    try: return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False

def find_pids(exe_names):
    """pids of processes whose image name matches one of exe_names (case-insensitive)"""
    if not IS_WIN: return []
    want = {n.lower() for n in exe_names}; out = []
    snap = k.CreateToolhelp32Snapshot(2, 0); e = PE32(); e.dwSize = ctypes.sizeof(e); ok = k.Process32First(snap, ctypes.byref(e))
    while ok:
        if e.szExeFile.decode("mbcs", "replace").lower() in want: out.append(e.th32ProcessID)
        ok = k.Process32Next(snap, ctypes.byref(e))
    k.CloseHandle(snap); return out

def modules(pid, passive=False):
    """{module name: base}.  passive=True (used by the 1-second poll): reads the game's loader list with ReadProcessMemory only.
    The Toolhelp module snapshot makes Windows run a helper thread INSIDE the game and take its loader lock - doing that every second
    while the game loads quests is a plausible crash source, so the poll never uses it."""
    if not IS_WIN: return {}
    if passive: return _modules_peb(pid)
    return _modules_toolhelp(pid)

def _modules_peb(pid):
    out = {}
    h = k.OpenProcess(0x0400 | 0x0010, False, pid)                       # QUERY_INFORMATION | VM_READ (no thread, no suspension)
    if not h: return out
    try:
        nt = ctypes.WinDLL("ntdll"); peb32 = ctypes.c_size_t(0); rl = wt.ULONG(0)
        if nt.NtQueryInformationProcess(h, 26, ctypes.byref(peb32), ctypes.sizeof(peb32), ctypes.byref(rl)) != 0 or not peb32.value: return _modules_toolhelp(pid)
        def rd(addr, n):
            buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t(0)
            return buf.raw if k.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) and got.value == n else None
        def u32(addr):
            b = rd(addr, 4); return struct.unpack("<I", b)[0] if b else 0
        ldr = u32(peb32.value + 0x0C); head = ldr + 0x0C; cur = u32(head)
        for _ in range(600):
            if not cur or cur == head: break
            ent = rd(cur, 0x34)
            if not ent: break
            base = struct.unpack_from("<I", ent, 0x18)[0]; nlen, _m, nbuf = struct.unpack_from("<HHI", ent, 0x2C)
            if nlen and 0 < nlen < 520 and nbuf:
                nm = rd(nbuf, nlen)
                if nm: out[nm.decode("utf-16-le", "replace").lower()] = base
            cur = struct.unpack_from("<I", ent, 0)[0]
    except Exception: pass
    finally: k.CloseHandle(h)
    return out

def _modules_toolhelp(pid):
    out = {}
    snap = k.CreateToolhelp32Snapshot(0x8 | 0x10, pid)
    if snap in (None, -1, 0xFFFFFFFF, ctypes.c_void_p(-1).value): return out
    e = ME32(); e.dwSize = ctypes.sizeof(e); ok = k.Module32First(snap, ctypes.byref(e))
    while ok:
        out[e.szModule.decode("mbcs", "replace").lower()] = e.modBaseAddr or 0; ok = k.Module32Next(snap, ctypes.byref(e))
    k.CloseHandle(snap); return out

def export_rva(path, name_prefix):
    """RVA of an export (matches 'Name' or stdcall-decorated 'Name@N') read from the PE file"""
    d = open(path, "rb").read(); pe = struct.unpack_from("<I", d, 0x3C)[0]; nsec = struct.unpack_from("<H", d, pe + 6)[0]; osz = struct.unpack_from("<H", d, pe + 20)[0]
    opt = pe + 24; magic = struct.unpack_from("<H", d, opt)[0]; dd = opt + (96 if magic == 0x10B else 112)
    exp_rva = struct.unpack_from("<I", d, dd)[0]
    secs = [struct.unpack_from("<IIII", d, opt + osz + i * 40 + 8) for i in range(nsec)]
    def off(rva):
        for vs, va, rs, ro in secs:
            if va <= rva < va + max(vs, rs): return rva - va + ro
        raise ValueError
    if not exp_rva: return 0
    eo = off(exp_rva); nn, = struct.unpack_from("<I", d, eo + 24); fa, na, oa = struct.unpack_from("<III", d, eo + 28)
    for i in range(nn):
        nm_rva, = struct.unpack_from("<I", d, off(na) + 4 * i); nm = d[off(nm_rva):d.index(b"\0", off(nm_rva))].decode()
        if nm == name_prefix or nm.startswith(name_prefix + "@"):
            ordv, = struct.unpack_from("<H", d, off(oa) + 2 * i); fr, = struct.unpack_from("<I", d, off(fa) + 4 * ordv); return fr
    return 0

def _remote_call(h, fn_addr, arg_bytes=None, arg_val=0, timeout=15000):
    if arg_bytes is not None:
        arg_val = k.VirtualAllocEx(h, None, len(arg_bytes), 0x3000, 4); n = ctypes.c_size_t(0); k.WriteProcessMemory(h, arg_val, arg_bytes, len(arg_bytes), ctypes.byref(n))
    tid = wt.DWORD(0); th = k.CreateRemoteThread(h, None, 0, ctypes.c_void_p(fn_addr), ctypes.c_void_p(arg_val), 0, ctypes.byref(tid))
    if not th: return None
    k.WaitForSingleObject(th, timeout); code = wt.DWORD(0); k.GetExitCodeThread(th, ctypes.byref(code)); k.CloseHandle(th); return code.value

def _kernel32_fn(pid, name):
    mods = modules(pid, passive=True) or modules(pid); src = r"C:\Windows\SysWOW64\kernel32.dll"
    if not os.path.exists(src): src = r"C:\Windows\System32\kernel32.dll"
    return mods["kernel32.dll"] + export_rva(src, name)

def _open(pid): return k.OpenProcess(0x0002 | 0x0008 | 0x0010 | 0x0020 | 0x0400, False, pid)

NEED_ADMIN = False        # set when the game process refused access because it runs with higher rights than the manager

def inject(pid, dll_path):
    global NEED_ADMIN
    h = _open(pid)
    if not h:
        err = ctypes.get_last_error(); NEED_ADMIN = (err == 5 and not is_admin() and not is_wine())
        if is_wine(): return False, "Could not open the game process (the manager must run inside the same Wine/Proton prefix as the game)."
        if NEED_ADMIN: return False, "Access denied: the game runs as administrator, so the manager must too (Settings > Always run as administrator)."
        return False, "Could not open the game process (Windows error %d)." % err
    NEED_ADMIN = False
    r = _remote_call(h, _kernel32_fn(pid, "LoadLibraryA"), os.path.abspath(dll_path).encode("mbcs") + b"\0"); k.CloseHandle(h)
    return bool(r), ("ok" if r else "LoadLibrary failed in the game")

def detach(pid, dll_path):
    """CoreStop (unloads every mod, restores every patch, ends the worker) then FreeLibrary"""
    mods = modules(pid, passive=True) or modules(pid); base = mods.get(os.path.basename(dll_path).lower())
    if not base: return True, "not loaded"
    h = _open(pid)
    if not h: return False, "Could not open the game process."
    rva = export_rva(dll_path, "CoreStop")
    if rva: _remote_call(h, base + rva, None, 0, 20000)
    time.sleep(0.3); r = _remote_call(h, _kernel32_fn(pid, "FreeLibrary"), None, base); k.CloseHandle(h)
    return bool(r), ("detached" if r else "FreeLibrary failed")


_exe_cache = {}                                  # (pid, name) -> exe path of a game process / "" for a process that is not one

def _image_path(pid):
    h = k.OpenProcess(0x1000, False, pid)                                  # PROCESS_QUERY_LIMITED_INFORMATION: works for an elevated game too
    if not h: return ""
    try:
        buf = ctypes.create_unicode_buffer(1024); n = wt.DWORD(1024)
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally: k.CloseHandle(h)

def find_game_exes():
    """[(pid, full exe path)] of running game processes: any exe that has mhfo.dll / mhfo-hd.dll next to it (whatever the exe is called: F5, G5.2, ZZ ...),
    or an image named like *mhf*/*frontier*/... that has the game module loaded (or whose modules are unreadable because it runs elevated)"""
    if not IS_WIN: return []
    snap = k.CreateToolhelp32Snapshot(2, 0); e = PE32(); e.dwSize = ctypes.sizeof(e); ok = k.Process32First(snap, ctypes.byref(e)); procs = []
    while ok:
        procs.append((e.th32ProcessID, e.szExeFile.decode("mbcs", "replace"))); ok = k.Process32Next(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    live = {(pid, n) for pid, n in procs}
    for key in [x for x in _exe_cache if x not in live]: _exe_cache.pop(key, None)
    out = []; windir = os.environ.get("SystemRoot", r"C:\Windows").lower()
    for pid, name in procs:
        if pid in (0, 4): continue
        key = (pid, name)
        if key not in _exe_cache:
            res = ""
            try:
                path = _image_path(pid)
                if path and not path.lower().startswith(windir):
                    d = os.path.dirname(path); n = name.lower()
                    if os.path.isfile(os.path.join(d, "mhfo.dll")) or os.path.isfile(os.path.join(d, "mhfo-hd.dll")): res = path
                    elif n.endswith(".exe") and ("mhf" in n or "frontier" in n or "monster" in n or "hunter" in n):
                        mods = _modules_peb(pid)               # empty when the game runs elevated and we do not: then the name alone has to do
                        if not mods or "mhfo.dll" in mods or "mhfo-hd.dll" in mods: res = path
            except Exception: pass
            _exe_cache[key] = res
        if _exe_cache[key]: out.append((pid, _exe_cache[key]))
    return out

def game_version_of(exe):
    """best guess of which game build lives next to this exe: 'F5', 'G5' or '' (unknown).  Reads two small spots of mhfo.dll only."""
    try:
        d = os.path.dirname(exe); f = os.path.join(d, "mhfo.dll")
        if not os.path.isfile(f): return ""
        size = os.path.getsize(f)
        with open(f, "rb") as fh:
            fh.seek(0xB73630); a = fh.read(8)                                    # F5: raw multiplier table (480,120 stock / 100,100 patched)
            if a in (struct.pack("<2I", 480, 120), struct.pack("<2I", 100, 100)) and size > 12000000: return "F5"
            fh.seek(0x784190); b = fh.read(12)                                   # G5.2: the %3d0 / %2d0 format strings (the final '0' of each may be patched)
            if b[:3] == b"%3d" and b[8:11] == b"%2d": return "G5"
            if size == 9029632: return "G5"
    except Exception: pass
    return ""


def kill_other_managers():
    """end every other Mod Manager process (old copies left running in the background); best effort"""
    import subprocess
    me = os.getpid(); exe = os.path.basename(sys.executable)
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne %d -and $_.Name -notlike 'powershell*' -and ($_.CommandLine -like '*ModManager.pyw*' -or $_.CommandLine -like '*MHFModManager*' -or $_.ExecutablePath -like '*MHFModManager*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" % me)
    try: subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=20, creationflags=0x08000000)
    except Exception: pass
