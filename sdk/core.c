/* mhf_core.dll - loader core of the MHF Mod Manager.
 * Injected into the game by the manager.  Watches runtime\active.txt, loads/unloads mod DLLs, owns every hook/patch so that
 * several mods can hook the same call site (merged) and everything is undone cleanly when a mod is turned off. */
#include <windows.h>
#include <stddef.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <stdlib.h>
#include <tlhelp32.h>
#include "mhf_core.h"

#define CORE_VERSION 2
static char g_dir[MAX_PATH];        /* folder of mhf_core.dll */
static char g_run[MAX_PATH];        /* runtime folder (ends with \) */
static DWORD g_base; static char g_ver[16] = "F5";
static volatile LONG g_stop; static HANDLE g_thread; static CRITICAL_SECTION g_cs;
static HANDLE g_hlog = INVALID_HANDLE_VALUE; static HMODULE g_self;
static volatile LONG g_debug, g_dump;            /* advanced log / crash dump, switched by "#debug=1" "#dump=1" in runtime\active.txt */

static void vlog(const char *pfx, const char *f, va_list a) {
    char b[1024]; int n = 0; SYSTEMTIME t; GetLocalTime(&t);
    if (g_debug) n = wsprintfA(b, "%02d:%02d:%02d.%03d T%04X %s", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds, (unsigned)GetCurrentThreadId(), pfx);
    else n = wsprintfA(b, "%02d:%02d:%02d %s", t.wHour, t.wMinute, t.wSecond, pfx);
    n += vsnprintf(b + n, sizeof b - n - 3, f, a); b[n++] = '\r'; b[n++] = '\n';
    if (g_hlog != INVALID_HANDLE_VALUE) { DWORD w; WriteFile(g_hlog, b, n, &w, NULL); }
}
static void clog(const char *f, ...) { va_list a; va_start(a, f); vlog("[core] ", f, a); va_end(a); }
static void dlog(const char *f, ...) { if (!g_debug) return; va_list a; va_start(a, f); vlog("[dbg ] ", f, a); va_end(a); }
/* ring buffer of the most recent hook/patch events, dumped when something crashes */
typedef struct { DWORD t, tid, a, b; char what[12]; char mod[20]; } Ev;
#define NEV 256
static Ev g_ev[NEV]; static volatile LONG g_evi;
static void ev_add(const char *w, DWORD a, DWORD b, const char *mod) {
    if (!g_debug) return; LONG i = (InterlockedIncrement(&g_evi) - 1) & (NEV - 1); Ev *e = &g_ev[i];
    e->t = GetTickCount(); e->tid = GetCurrentThreadId(); e->a = a; e->b = b; lstrcpynA(e->what, w, 12); lstrcpynA(e->mod, mod ? mod : "", 20);
}
static void log_env(void);
static void hexs(char *o, const BYTE *p, int n) { for (int i = 0; i < n; i++) wsprintfA(o + i * 3, "%02X ", p[i]); o[n * 3] = 0; }

/* ---------------- model ---------------- */
typedef struct Mod Mod;
struct Mod {
    MHFCore api;                       /* MUST stay the first member: mods hand their MHFCore* back to us and MOD(c) casts it to Mod* */
    char id[64], dll[MAX_PATH], dir[MAX_PATH], cfg[MAX_PATH]; int rev;
    HMODULE h; int loaded; char state[16]; char msg[160];
    int (__cdecl *init)(const MHFCore*); void (__cdecl *shutdown)(void); int conflict; int initret;
};
#define MAXMODS 32
static Mod *g_mods[MAXMODS]; static int g_nmods;

/* patches */
typedef struct { DWORD rva, n; BYTE orig[64], cur[64]; Mod *owner; int primary; } Patch;
#define MAXP 128
static Patch g_p[MAXP]; static int g_np;

/* hook sites */
typedef struct { Mod *owner; MHFRegsCb cb; void *user; volatile LONG active; } RegsEntry;
typedef struct { Mod *owner; void *handler; void **next_var; } ChainEntry;
typedef struct Site {
    DWORD rva, addr, target; BYTE orig5[5]; int kind;   /* 1 regs, 2 chain */
    int arg_bytes; BYTE *thunk; volatile LONG inflight;
    RegsEntry re[16]; int nre; ChainEntry ce[16]; int nce; volatile LONG calls;
} Site;
#define MAXS 24
static Site g_s[MAXS]; static int g_ns;

static int rd_ok(const void *p, DWORD n) { return !IsBadReadPtr(p, n); }
static int mem_write(void *addr, const void *data, DWORD n) {
    DWORD old; if (!VirtualProtect(addr, n, PAGE_EXECUTE_READWRITE, &old)) return -3;
    memcpy(addr, data, n); VirtualProtect(addr, n, old, &old); FlushInstructionCache(GetCurrentProcess(), addr, n); return 0;
}

/* ---------------- patches ---------------- */
static int p_patch(Mod *m, DWORD rva, const void *expect, const void *data, DWORD n) {
    if (n == 0 || n > 64) return -3;
    BYTE *a = (BYTE*)(g_base + rva); if (!rd_ok(a, n)) return -3;
    for (int i = 0; i < g_np; i++) {
        Patch *p = &g_p[i]; if (p->rva + p->n <= rva || rva + n <= p->rva) continue;
        if (p->rva == rva && p->n == n && !memcmp(p->cur, data, n) && p->owner != m) {       /* identical patch of another mod: share */
            if (g_np >= MAXP) return -3;
            Patch *q = &g_p[g_np++]; q->rva = rva; q->n = n; q->owner = m; q->primary = 0; memcpy(q->cur, data, n); memcpy(q->orig, p->orig, n);
            clog("patch %X shared between %s and %s", rva, p->owner->id, m->id); return 0;
        }
        clog("CONFLICT: patch %X (%u bytes) of %s overlaps patch of %s", rva, n, m->id, p->owner->id); m->conflict = 1; return -2;
    }
    if (g_np >= MAXP) return -3;
    if (expect && memcmp(a, expect, n)) {
        if (!memcmp(a, data, n)) {                         /* already what the mod wants (game file patched permanently, or another tool did it): not a failure, and nothing to undo later */
            Patch *q = &g_p[g_np++]; q->rva = rva; q->n = n; q->owner = m; q->primary = 0; memcpy(q->cur, data, n); memcpy(q->orig, data, n);
            clog("%s: %X already holds the wanted bytes (permanent patch?) - nothing to do", m->id, rva); return 0;
        }
        clog("%s: bytes at %X differ from expected (other game build?)", m->id, rva); return -1;
    }
    Patch *p = &g_p[g_np]; p->rva = rva; p->n = n; p->owner = m; p->primary = 1; memcpy(p->orig, a, n); memcpy(p->cur, data, n);
    if (mem_write(a, data, n)) return -3; g_np++;
    { char o[200], w[200]; hexs(o, p->orig, n < 32 ? n : 32); hexs(w, p->cur, n < 32 ? n : 32); dlog("%s: patch rva %X (%u bytes) %s-> %s", m->id, rva, n, o, w); ev_add("patch", rva, n, m->id); }
    return 0;
}
static void p_remove_all(Mod *m) {
    for (int i = g_np - 1; i >= 0; i--) {
        Patch *p = &g_p[i]; if (p->owner != m) continue;
        BYTE *a = (BYTE*)(g_base + p->rva); int shadow_exists = 0;
        if (p->primary) for (int j = 0; j < g_np; j++) if (j != i && !g_p[j].primary && g_p[j].rva == p->rva && g_p[j].n == p->n) { g_p[j].primary = 1; shadow_exists = 1; break; }
        if (p->primary && !shadow_exists) { if (rd_ok(a, p->n) && !memcmp(a, p->cur, p->n)) mem_write(a, p->orig, p->n); else clog("patch %X changed by someone else, left alone", p->rva); }
        memmove(&g_p[i], &g_p[i + 1], (g_np - i - 1) * sizeof(Patch)); g_np--;
    }
}

/* ---------------- hook sites ---------------- */
static Site *site_get(DWORD rva, DWORD expect_target_rva, int kind) {
    for (int i = 0; i < g_ns; i++) if (g_s[i].rva == rva) { if (g_s[i].kind != kind) { if (g_s[i].nre || g_s[i].nce) return NULL; g_s[i].kind = kind; } return &g_s[i]; }
    if (g_ns >= MAXS) return NULL;
    BYTE *p = (BYTE*)(g_base + rva); if (!rd_ok(p, 5) || p[0] != 0xE8) { clog("hook site %X is not a call instruction", rva); return NULL; }
    DWORD target = (DWORD)p + 5 + *(DWORD*)(p + 1);
    if (expect_target_rva && target != g_base + expect_target_rva) { clog("hook site %X: call target differs from expected (other build?)", rva); return NULL; }
    Site *s = &g_s[g_ns++]; memset(s, 0, sizeof *s); s->rva = rva; s->addr = (DWORD)p; s->target = target; memcpy(s->orig5, p, 5); s->kind = kind; return s;
}
static int __cdecl dispatch(Site *s, MHFRegs *r) {
    int handled = 0; InterlockedIncrement(&s->inflight); InterlockedIncrement(&s->calls);
    for (int i = 0; i < s->nre && !handled; i++) if (s->re[i].active) {
        ev_add("hook-in", s->rva, 0, s->re[i].owner->id);
        if (s->re[i].cb(r, s->re[i].user)) handled = 1;
        ev_add("hook-out", s->rva, handled, s->re[i].owner->id);
    }
    InterlockedDecrement(&s->inflight); return handled;
}
static void site_patch_call(Site *s, DWORD dest) { DWORD rel = dest - (s->addr + 5); BYTE b[5]; b[0] = 0xE8; memcpy(b + 1, &rel, 4); mem_write((void*)s->addr, b, 5); }
static void build_thunk(Site *s) {
    s->thunk = (BYTE*)VirtualAlloc(NULL, 64, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE); BYTE *q = s->thunk; DWORD x;
    *q++ = 0x60;                                                       /* pushad */
    *q++ = 0x54;                                                       /* push esp  (MHFRegs*) */
    *q++ = 0x68; x = (DWORD)s; memcpy(q, &x, 4); q += 4;               /* push Site* */
    *q++ = 0xB8; x = (DWORD)dispatch; memcpy(q, &x, 4); q += 4;        /* mov eax, dispatch */
    *q++ = 0xFF; *q++ = 0xD0;                                          /* call eax */
    *q++ = 0x83; *q++ = 0xC4; *q++ = 0x08;                             /* add esp, 8 */
    *q++ = 0x85; *q++ = 0xC0;                                          /* test eax, eax */
    *q++ = 0x75; *q++ = 0x07;                                          /* jnz handled */
    *q++ = 0x61;                                                       /* popad */
    *q++ = 0xFF; *q++ = 0x25; x = (DWORD)&s->target; memcpy(q, &x, 4); q += 4;   /* jmp [target]  (tail call, caller's return address intact) */
    *q++ = 0x61;                                                       /* handled: popad */
    if (s->arg_bytes) { *q++ = 0xC2; *q++ = (BYTE)(s->arg_bytes & 0xFF); *q++ = (BYTE)(s->arg_bytes >> 8); } else *q++ = 0xC3;
}
static int p_hook_regs(Mod *m, DWORD rva, DWORD expect, int arg_bytes, MHFRegsCb cb, void *user) {
    Site *s = site_get(rva, expect, 1); if (!s || s->nre >= 16) { clog("%s: cannot hook %X (conflict with another kind of hook or limit)", m->id, rva); m->conflict = 1; return -2; }
    if (!s->thunk) { s->arg_bytes = arg_bytes; build_thunk(s); site_patch_call(s, (DWORD)s->thunk); clog("site %X hooked (first mod: %s)", rva, m->id); }
    else if (s->arg_bytes != arg_bytes) { clog("%s: hook at %X conflicts (different arg_bytes)", m->id, rva); m->conflict = 1; return -2; }
    else clog("site %X: %s merged into existing hook (%d callbacks)", rva, m->id, s->nre + 1);
    RegsEntry *e = &s->re[s->nre]; e->owner = m; e->cb = cb; e->user = user; e->active = 1; MemoryBarrier(); s->nre++; return 0;
}
static int p_hook_call(Mod *m, DWORD rva, DWORD expect, void *handler, void **next_var) {
    Site *s = site_get(rva, expect, 2); if (!s || s->nce >= 16) { clog("%s: cannot hook %X (conflict with another kind of hook or limit)", m->id, rva); m->conflict = 1; return -2; }
    void *below = s->nce ? s->ce[s->nce - 1].handler : (void*)s->target; *next_var = below;
    ChainEntry *e = &s->ce[s->nce++]; e->owner = m; e->handler = handler; e->next_var = next_var;
    site_patch_call(s, (DWORD)handler); clog("site %X: %s chained (%d handlers)", rva, m->id, s->nce); return 0;
}
static void hooks_remove_all(Mod *m) {
    for (int i = 0; i < g_ns; i++) {
        Site *s = &g_s[i];
        for (int k = 0; k < s->nre; k++) if (s->re[k].owner == m) s->re[k].active = 0;
        for (int k = s->nce - 1; k >= 0; k--) if (s->ce[k].owner == m) {
            void *below = k ? s->ce[k - 1].handler : (void*)s->target;
            if (k + 1 < s->nce) *s->ce[k + 1].next_var = below; else site_patch_call(s, (DWORD)below);
            memmove(&s->ce[k], &s->ce[k + 1], (s->nce - k - 1) * sizeof(ChainEntry)); s->nce--;
        }
        if (s->kind == 1 && s->thunk) {
            DWORD t0 = GetTickCount(); while (s->inflight > 0 && GetTickCount() - t0 < 2000) Sleep(5);
            int any = 0; for (int k = 0; k < s->nre; k++) if (s->re[k].active) any = 1;
            if (!any && s->nre) { mem_write((void*)s->addr, s->orig5, 5); s->nre = 0; s->thunk = NULL; clog("site %X restored", s->rva); dlog("site %X: %ld hook calls during this session", s->rva, (long)s->calls); }   /* thunk memory intentionally leaked (64 bytes) */
        }
    }
}

/* ---------------- per-mod api (every function receives the mod's own MHFCore, which is the first member of Mod) ---------------- */
#define MOD(c) ((Mod*)(c))
typedef char mod_api_must_be_first[(offsetof(Mod, api) == 0) ? 1 : -1];
static void __cdecl api_log(const MHFCore *c, const char *f, ...) { va_list a; va_start(a, f); char pf[80]; wsprintfA(pf, "[%s] ", MOD(c)->id); vlog(pf, f, a); va_end(a); }
static int __cdecl api_patch(const MHFCore *c, DWORD r, const void *e, const void *d, DWORD n) { return p_patch(MOD(c), r, e, d, n); }
static int __cdecl api_hr(const MHFCore *c, DWORD s, DWORD e, int ab, MHFRegsCb cb, void *u) { return p_hook_regs(MOD(c), s, e, ab, cb, u); }
static int __cdecl api_hc(const MHFCore *c, DWORD s, DWORD e, void *h, void **nx) { return p_hook_call(MOD(c), s, e, h, nx); }
static int __cdecl api_wm(void *a, const void *d, DWORD n) { return mem_write(a, d, n); }
static int __cdecl api_ci(const MHFCore *c, const char *k, int d) { return GetPrivateProfileIntA("mod", k, d, MOD(c)->cfg); }
static int __cdecl api_cs(const MHFCore *c, const char *k, char *o, int ol, const char *d) { return GetPrivateProfileStringA("mod", k, d, o, ol, MOD(c)->cfg); }

/* ---------------- load / unload ---------------- */
static void set_state(Mod *m, const char *st, const char *msg) { lstrcpynA(m->state, st, 16); lstrcpynA(m->msg, msg ? msg : "", 160); }
static void mod_unload(Mod *m) {
    dlog("%s: unloading (ModShutdown...)", m->id); ev_add("unload", 0, 0, m->id);
    if (m->loaded && m->shutdown) m->shutdown();
    dlog("%s: ModShutdown done, removing hooks/patches", m->id);
    hooks_remove_all(m); p_remove_all(m); Sleep(150);
    dlog("%s: FreeLibrary(%p)", m->id, (void*)m->h);
    if (m->h) { FreeLibrary(m->h); m->h = NULL; }
    m->loaded = 0; m->init = NULL; m->shutdown = NULL; clog("mod %s unloaded", m->id);
}
static void mod_load(Mod *m) {
    memset(&m->api, 0, sizeof m->api); m->api.size = sizeof(MHFCore); m->api.api_version = MHF_CORE_API_VERSION; m->api.game_base = g_base; m->api.game_version = g_ver;
    m->api.mod_id = m->id; m->api.mod_dir = m->dir; m->api.config_path = m->cfg;
    m->api.log = api_log; m->api.patch = api_patch; m->api.hook_regs = api_hr; m->api.hook_call = api_hc; m->api.write_mem = api_wm; m->api.cfg_int = api_ci; m->api.cfg_str = api_cs;
    m->h = LoadLibraryA(m->dll);
    if (!m->h) { char b[100]; wsprintfA(b, "LoadLibrary failed (%lu)", GetLastError()); set_state(m, "failed", b); clog("%s: %s [%s]", m->id, b, m->dll); return; }
    m->init = (int (__cdecl*)(const MHFCore*))GetProcAddress(m->h, "ModInit"); m->shutdown = (void (__cdecl*)(void))GetProcAddress(m->h, "ModShutdown");
    if (!m->init) { set_state(m, "failed", "no ModInit export"); FreeLibrary(m->h); m->h = NULL; return; }
    { DWORD t0 = GetTickCount(); dlog("%s: dll %s loaded at %p, calling ModInit (config %s)", m->id, m->dll, (void*)m->h, m->cfg); ev_add("modinit", (DWORD)m->h, 0, m->id);
    int r0 = m->init(&m->api); dlog("%s: ModInit returned %d after %lu ms", m->id, r0, (unsigned long)(GetTickCount() - t0)); m->initret = r0; }
    int r = m->initret;
    if (r != 0) { char b[80]; wsprintfA(b, "ModInit returned %d (see core.log)", r); hooks_remove_all(m); p_remove_all(m); FreeLibrary(m->h); m->h = NULL; m->init = NULL; m->shutdown = NULL;
        set_state(m, m->conflict ? "conflict" : "failed", b); clog("%s: %s", m->id, b); return; }
    m->loaded = 1; set_state(m, "ok", ""); clog("mod %s loaded", m->id);
}


/* ---------------- diagnostics: environment, address description, crash report ---------------- */
static void log_env(void) {
    char exe[MAX_PATH]; GetModuleFileNameA(NULL, exe, MAX_PATH); OSVERSIONINFOA v; memset(&v, 0, sizeof v); v.dwOSVersionInfoSize = sizeof v;
    clog("env: exe=%s pid=%lu game_base=%08X ver=%s core=%d", exe, (unsigned long)GetCurrentProcessId(), (unsigned)g_base, g_ver, CORE_VERSION);
    HANDLE sn = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, 0); if (sn == INVALID_HANDLE_VALUE) return;
    MODULEENTRY32 me; me.dwSize = sizeof me; int n = 0;
    if (Module32First(sn, &me)) do { n++; if (n <= 80) clog("env: module %-24s base %08X size %07X", me.szModule, (unsigned)(DWORD)me.modBaseAddr, (unsigned)me.modBaseSize); } while (Module32Next(sn, &me));
    clog("env: %d modules loaded", n); CloseHandle(sn);
}
static void describe_addr(DWORD a, char *out, int on) {
    for (int i = 0; i < g_ns; i++) if (g_s[i].thunk && a >= (DWORD)g_s[i].thunk && a < (DWORD)g_s[i].thunk + 64) { wsprintfA(out, "hook thunk of site %X", g_s[i].rva); return; }
    HMODULE hm = NULL;
    if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCSTR)a, &hm) && hm) {
        char path[MAX_PATH]; GetModuleFileNameA(hm, path, MAX_PATH); char *b = strrchr(path, '\\'); b = b ? b + 1 : path;
        for (int i = 0; i < g_nmods; i++) if (g_mods[i]->h == hm) { wsprintfA(out, "MOD '%s' (%s+%X)", g_mods[i]->id, b, (unsigned)(a - (DWORD)hm)); return; }
        if (hm == g_self) wsprintfA(out, "mhf_core.dll+%X", (unsigned)(a - (DWORD)hm));
        else if ((DWORD)hm == g_base) wsprintfA(out, "GAME %s RVA %X", b, (unsigned)(a - g_base));
        else wsprintfA(out, "%s+%X", b, (unsigned)(a - (DWORD)hm));
        return;
    }
    MEMORY_BASIC_INFORMATION mb; if (VirtualQuery((void*)a, &mb, sizeof mb)) wsprintfA(out, "outside any module (%s, protect %lX, region %p size %lX)", mb.State == MEM_FREE ? "FREE" : mb.State == MEM_COMMIT ? "committed" : "reserved", (unsigned long)mb.Protect, mb.BaseAddress, (unsigned long)mb.RegionSize);
    else lstrcpyA(out, "unknown");
}
static int is_ours(DWORD a) {
    for (int i = 0; i < g_ns; i++) if (g_s[i].thunk && a >= (DWORD)g_s[i].thunk && a < (DWORD)g_s[i].thunk + 64) return 1;
    HMODULE hm = NULL; if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCSTR)a, &hm) || !hm) return 0;
    if (hm == g_self) return 1; for (int i = 0; i < g_nmods; i++) if (g_mods[i]->h == hm) return 1; return 0;
}
static int looks_like_ret(DWORD v) {
    if (v < 0x10000 || IsBadReadPtr((void*)(v - 8), 8)) return 0; MEMORY_BASIC_INFORMATION mb; if (!VirtualQuery((void*)v, &mb, sizeof mb)) return 0;
    if (!(mb.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY))) return 0;
    const BYTE *p = (const BYTE*)v; return p[-5] == 0xE8 || p[-2] == 0xFF || p[-3] == 0xFF || p[-6] == 0xFF;
}
static void write_dump(EXCEPTION_POINTERS *ep) {
    static DWORD last; if (last && GetTickCount() - last < 60000) return; last = GetTickCount();
    HMODULE db = LoadLibraryA("dbghelp.dll"); if (!db) return; typedef BOOL (WINAPI *MDW)(HANDLE, DWORD, HANDLE, int, void*, void*, void*);
    MDW f = (MDW)GetProcAddress(db, "MiniDumpWriteDump"); if (!f) return; SYSTEMTIME t; GetLocalTime(&t); char p[MAX_PATH];
    wsprintfA(p, "%scrash_%04d%02d%02d_%02d%02d%02d.dmp", g_run, t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond);
    HANDLE h = CreateFileA(p, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL); if (h == INVALID_HANDLE_VALUE) return;
    struct { DWORD tid; EXCEPTION_POINTERS *ep; BOOL cl; } mei; mei.tid = GetCurrentThreadId(); mei.ep = ep; mei.cl = FALSE;
    BOOL ok = f(GetCurrentProcess(), GetCurrentProcessId(), h, 0x1000 | 0x40 | 1, ep ? &mei : NULL, NULL, NULL); CloseHandle(h); clog("crash dump %s: %s", ok ? "written" : "FAILED", p);
}
static void crash_report(EXCEPTION_POINTERS *ep, const char *tag) {
    EXCEPTION_RECORD *er = ep->ExceptionRecord; CONTEXT *cx = ep->ContextRecord; char w[300];
    describe_addr((DWORD)er->ExceptionAddress, w, 0);
    clog("==== %s: code %08lX at %08X = %s", tag, (unsigned long)er->ExceptionCode, (unsigned)(DWORD)er->ExceptionAddress, w);
    if (er->ExceptionCode == 0xC0000005 && er->NumberParameters >= 2) { char w2[300]; describe_addr((DWORD)er->ExceptionInformation[1], w2, 0);
        clog("     access violation: %s address %08lX  (%s)", er->ExceptionInformation[0] == 0 ? "READ" : er->ExceptionInformation[0] == 1 ? "WRITE" : "EXECUTE", (unsigned long)er->ExceptionInformation[1], w2); }
    clog("     EAX=%08lX EBX=%08lX ECX=%08lX EDX=%08lX ESI=%08lX EDI=%08lX EBP=%08lX ESP=%08lX EFL=%08lX", cx->Eax, cx->Ebx, cx->Ecx, cx->Edx, cx->Esi, cx->Edi, cx->Ebp, cx->Esp, cx->EFlags);
    if (!IsBadReadPtr((void*)cx->Eip, 16)) { char h[64]; hexs(h, (BYTE*)cx->Eip, 16); clog("     bytes at EIP: %s", h); }
    int n = 0; for (DWORD *sp = (DWORD*)cx->Esp, i = 0; i < 96 && !IsBadReadPtr(sp + i, 4) && n < 14; i++) if (looks_like_ret(sp[i])) { describe_addr(sp[i], w, 0); clog("     stack[esp+%02X] = %08lX  %s", (unsigned)(i * 4), (unsigned long)sp[i], w); n++; }
    DWORD bp = cx->Ebp; for (int i = 0; i < 12 && bp > 0x10000 && !IsBadReadPtr((void*)bp, 8); i++) { DWORD ra = ((DWORD*)bp)[1]; describe_addr(ra, w, 0); clog("     ebp-chain #%d ret %08lX  %s", i, (unsigned long)ra, w); DWORD nb = ((DWORD*)bp)[0]; if (nb <= bp) break; bp = nb; }
    for (int i = 0; i < g_ns; i++) if (g_s[i].inflight > 0) clog("     hook site %X has %ld call(s) in flight", g_s[i].rva, (long)g_s[i].inflight);
    for (int i = 0; i < g_nmods; i++) clog("     mod %-24s state=%s loaded=%d", g_mods[i]->id, g_mods[i]->state, g_mods[i]->loaded);
    LONG top = g_evi; DWORD now = GetTickCount(); clog("     --- last hook/patch events (newest last) ---");
    for (int k = 24; k >= 1; k--) { LONG idx = top - k; if (idx < 0) continue; Ev *e = &g_ev[idx & (NEV - 1)]; if (!e->what[0]) continue;
        clog("     -%5lu ms  T%04X  %-9s %-22s a=%08lX b=%08lX", (unsigned long)(now - e->t), (unsigned)e->tid, e->what, e->mod, (unsigned long)e->a, (unsigned long)e->b); }
}
static PVOID g_veh; static LPTOP_LEVEL_EXCEPTION_FILTER g_prevf; static LONG g_firstchance; static volatile DWORD g_rep_tid;   /* thread currently writing a crash report */
static LONG CALLBACK veh(EXCEPTION_POINTERS *ep) {
    DWORD c = ep->ExceptionRecord->ExceptionCode; if (!g_debug) return EXCEPTION_CONTINUE_SEARCH;
    if (g_rep_tid == GetCurrentThreadId()) return EXCEPTION_CONTINUE_SEARCH;           /* faults caused by our own memory probes while reporting */
    if (c != 0xC0000005 && c != 0xC000001D && c != 0xC0000094 && c != 0xC0000096 && c != 0xC00000FD && c != 0xC000008C && c != 0xC0000006) return EXCEPTION_CONTINUE_SEARCH;
    int ours = is_ours((DWORD)ep->ExceptionRecord->ExceptionAddress);
    if (!ours && InterlockedIncrement(&g_firstchance) > 25) return EXCEPTION_CONTINUE_SEARCH;       /* the game itself raises a few handled exceptions: do not flood */
    g_rep_tid = GetCurrentThreadId(); crash_report(ep, ours ? "EXCEPTION INSIDE MOD/CORE CODE (first chance)" : "exception (first chance, may be handled by the game)");
    if (ours && g_dump) write_dump(ep);
    g_rep_tid = 0;
    return EXCEPTION_CONTINUE_SEARCH;
}
static LONG WINAPI ufilter(EXCEPTION_POINTERS *ep) {
    g_rep_tid = GetCurrentThreadId();
    char w[300]; describe_addr((DWORD)ep->ExceptionRecord->ExceptionAddress, w, 0);
    clog("!!!! UNHANDLED EXCEPTION %08lX at %08X = %s  (the game is about to die)", (unsigned long)ep->ExceptionRecord->ExceptionCode, (unsigned)(DWORD)ep->ExceptionRecord->ExceptionAddress, w);
    if (g_debug) { crash_report(ep, "UNHANDLED (fatal)"); if (g_dump) write_dump(ep); }
    return g_prevf ? g_prevf(ep) : EXCEPTION_CONTINUE_SEARCH;
}

/* ---------------- control file ---------------- */
typedef struct { char id[64], dll[MAX_PATH], dir[MAX_PATH], cfg[MAX_PATH]; int rev; } Want;
static Want g_want[MAXMODS]; static int g_nwant;
static void parse_active(void) {
    char f[MAX_PATH]; lstrcpyA(f, g_run); lstrcatA(f, "active.txt"); FILE *fp = fopen(f, "r"); g_nwant = 0; if (!fp) return;
    char line[1400];
    while (fgets(line, sizeof line, fp) && g_nwant < MAXMODS) {
        size_t n = strlen(line); while (n && (line[n-1] == '\n' || line[n-1] == '\r')) line[--n] = 0;
        if (!strncmp(line, "#version=", 9)) { lstrcpynA(g_ver, line + 9, 16); continue; }
        if (!strncmp(line, "#debug=", 7)) { int on = atoi(line + 7); if (on != g_debug) { g_debug = on; clog("advanced log %s", on ? "ON" : "OFF"); if (on) log_env(); } continue; }
        if (!strncmp(line, "#dump=", 6)) { g_dump = atoi(line + 6); continue; }
        if (strncmp(line, "mod|", 4)) continue;
        char *f1 = line + 4, *f2 = strchr(f1, '|'); if (!f2) continue; *f2++ = 0; char *f3 = strchr(f2, '|'); if (!f3) continue; *f3++ = 0;
        char *f4 = strchr(f3, '|'); if (!f4) continue; *f4++ = 0; char *f5 = strchr(f4, '|'); if (!f5) continue; *f5++ = 0;
        Want *w = &g_want[g_nwant++]; lstrcpynA(w->id, f1, 64); lstrcpynA(w->dll, f2, MAX_PATH); lstrcpynA(w->dir, f3, MAX_PATH); lstrcpynA(w->cfg, f4, MAX_PATH); w->rev = atoi(f5);
    }
    fclose(fp);
}
static void write_status(void) {
    char f[MAX_PATH], t[MAX_PATH]; lstrcpyA(f, g_run); lstrcatA(f, "status.txt"); lstrcpyA(t, g_run); lstrcatA(t, "status.tmp");
    FILE *fp = fopen(t, "w"); if (!fp) return;
    fprintf(fp, "core|%d|%s|%08X\n", CORE_VERSION, g_ver, (unsigned)g_base);
    for (int i = 0; i < g_nmods; i++) fprintf(fp, "mod|%s|%s|%s\n", g_mods[i]->id, g_mods[i]->state, g_mods[i]->msg);
    fclose(fp); MoveFileExA(t, f, MOVEFILE_REPLACE_EXISTING);
}
static void reconcile(void) {
    parse_active();
    for (int i = g_nmods - 1; i >= 0; i--) {                       /* unload mods that are gone or changed, last loaded first */
        Mod *m = g_mods[i]; int keep = 0;
        for (int k = 0; k < g_nwant; k++) if (!strcmp(g_want[k].id, m->id) && g_want[k].rev == m->rev && !strcmp(g_want[k].dll, m->dll)) keep = 1;
        if (!keep) { if (m->loaded || m->h) mod_unload(m); free(m); memmove(&g_mods[i], &g_mods[i + 1], (g_nmods - i - 1) * sizeof(Mod*)); g_nmods--; }
    }
    for (int k = 0; k < g_nwant; k++) {
        int have = 0; for (int i = 0; i < g_nmods; i++) if (!strcmp(g_mods[i]->id, g_want[k].id)) have = 1;
        if (have || g_nmods >= MAXMODS) continue;
        Mod *m = (Mod*)calloc(1, sizeof(Mod)); g_mods[g_nmods++] = m;
        lstrcpyA(m->id, g_want[k].id); lstrcpyA(m->dll, g_want[k].dll); lstrcpyA(m->dir, g_want[k].dir); lstrcpyA(m->cfg, g_want[k].cfg); m->rev = g_want[k].rev;
        set_state(m, "loading", ""); mod_load(m);
    }
    write_status();
}
static FILETIME g_lastft;
static DWORD WINAPI worker(LPVOID x) {
    for (int i = 0; i < 1200 && !g_stop; i++) {                    /* wait for the game module (up to 5 min) */
        HMODULE m = GetModuleHandleA("mhfo.dll"); if (!m) m = GetModuleHandleA("mhfo-hd.dll"); if (m) { g_base = (DWORD)m; break; } Sleep(250);
    }
    if (!g_base) { clog("game module not found"); return 0; }
    clog("core %d started, game module at 0x%08X", CORE_VERSION, (unsigned)g_base);
    g_veh = AddVectoredExceptionHandler(1, veh); g_prevf = SetUnhandledExceptionFilter(ufilter); DWORD hb = GetTickCount();
    char f[MAX_PATH]; lstrcpyA(f, g_run); lstrcatA(f, "active.txt");
    while (!g_stop) {
        WIN32_FILE_ATTRIBUTE_DATA d;
        if (GetFileAttributesExA(f, GetFileExInfoStandard, &d)) { if (CompareFileTime(&d.ftLastWriteTime, &g_lastft) || !g_lastft.dwLowDateTime) { g_lastft = d.ftLastWriteTime; if (!g_lastft.dwLowDateTime) g_lastft.dwLowDateTime = 1; reconcile(); } }
        Sleep(200);
        if (g_debug && GetTickCount() - hb > 30000) { hb = GetTickCount(); char b[300]; int n = wsprintfA(b, "alive: %d mod(s)", g_nmods); for (int i = 0; i < g_ns && n < 250; i++) n += wsprintfA(b + n, " | site %X calls=%ld", g_s[i].rva, (long)g_s[i].calls); dlog("%s", b); }
    }
    return 0;
}
/* exported: called (remote thread) before the manager unloads the core: unload every mod, restore every patch, end the worker */
__declspec(dllexport) DWORD WINAPI CoreStop(LPVOID x) {
    InterlockedExchange(&g_stop, 1); if (g_thread) WaitForSingleObject(g_thread, 8000);
    for (int i = g_nmods - 1; i >= 0; i--) { Mod *m = g_mods[i]; if (m->loaded || m->h) mod_unload(m); free(m); } g_nmods = 0;
    if (g_veh) { RemoveVectoredExceptionHandler(g_veh); g_veh = NULL; }
    { LPTOP_LEVEL_EXCEPTION_FILTER cur = SetUnhandledExceptionFilter(g_prevf); if (cur != ufilter) SetUnhandledExceptionFilter(cur); }      /* only undo it if it is still ours */
    write_status(); clog("core stopped"); return 1;
}
BOOL WINAPI DllMain(HINSTANCE h, DWORD why, LPVOID r) {
    if (why == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(h); InitializeCriticalSection(&g_cs); g_self = h;
        GetModuleFileNameA(h, g_dir, MAX_PATH); char *s = strrchr(g_dir, '\\'); if (s) *s = 0;
        lstrcpyA(g_run, g_dir); s = strrchr(g_run, '\\'); if (s) *s = 0; lstrcatA(g_run, "\\runtime\\");     /* <root>\core\mhf_core.dll -> <root>\runtime\ */
        char lf[MAX_PATH]; lstrcpyA(lf, g_run); lstrcatA(lf, "core.log");
        { WIN32_FILE_ATTRIBUTE_DATA fa; if (GetFileAttributesExA(lf, GetFileExInfoStandard, &fa) && fa.nFileSizeLow > 6 * 1024 * 1024) { char o[MAX_PATH]; lstrcpyA(o, g_run); lstrcatA(o, "core.old.log"); MoveFileExA(lf, o, MOVEFILE_REPLACE_EXISTING); } }
        g_hlog = CreateFileA(lf, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS, 0, NULL);
        g_thread = CreateThread(NULL, 0, worker, NULL, 0, NULL);
    }
    return TRUE;
}
