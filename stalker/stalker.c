/* MHF Mod Manager - game stalker.  Placed in the game folder as dinput8.dll (the game loads it instead of the system one).
   It does nothing but: when the game starts, start the Mod Manager hidden (if it is not running), then forward every DirectInput8 call to the real dinput8.dll.
   It is not a service and does not run when the game is not started.  Remove it from Settings (untick "Stalk the game window").  MHFMM-STALKER-MARK */
#include <windows.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
static HMODULE real;
static char logp[MAX_PATH];
static void LOGF(const char *fmt, ...) { if (!logp[0]) return; FILE *f = fopen(logp, "a"); if (!f) return; SYSTEMTIME t; GetLocalTime(&t); fprintf(f, "%02d:%02d:%02d ", t.wHour, t.wMinute, t.wSecond); va_list a; va_start(a, fmt); vfprintf(f, fmt, a); va_end(a); fputc('\n', f); fclose(f); }
__attribute__((used)) const char MHFMM_MARK[] = "MHFMM-STALKER-MARK";
static HMODULE R(void) {
    if (!real) {
        char p[MAX_PATH]; HMODULE self = NULL;                                  /* a dinput8.dll that was in the game folder before ours is kept as dinput8_next.dll: use that one, else the system's */
        GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCSTR)R, &self);
        if (GetModuleFileNameA(self, p, MAX_PATH)) { char *s = strrchr(p, '\\'); if (s) { lstrcpyA(s + 1, "dinput8_next.dll"); if (GetFileAttributesA(p) != INVALID_FILE_ATTRIBUTES) real = LoadLibraryA(p); } }
        if (!real) { GetSystemDirectoryA(p, MAX_PATH); lstrcatA(p, "\\dinput8.dll"); real = LoadLibraryA(p); }
    }
    return real;
}
/* G5.2 only: the weapon-class raw multiplier table is loaded from the game data at run time; set it to 100 (true raw) in memory.  Checks the stock values first, so another build is left alone. */
static int rd(void *a, void *b, SIZE_T n) { SIZE_T g = 0; return ReadProcessMemory(GetCurrentProcess(), a, b, n, &g) && g == n; }
static DWORD WINAPI rawfix(LPVOID u) {
    static const DWORD EX[12] = {480, 120, 520, 230, 140, 120, 140, 480, 520, 230, 120, 180}; DWORD last = 0, lastobj = 1, lastst = 99; HMODULE lastm = NULL; (void)u;
    Sleep(8000);                                                   /* let the game finish starting (it unpacks itself) before looking at anything */
    int same = 0; DWORD prev = 0;
    for (;; Sleep(500)) {
        static const char *nm[] = {"mhfo.dll", "mhfo-hd.dll"}; HMODULE m = NULL; int k;
        for (k = 0; k < 2 && !m; k++) m = GetModuleHandleA(nm[k]); if (!m) continue;
        if (m != lastm) { LOGF("true raw: game module %s at %p", nm[k - 1], (void*)m); lastm = m; }
        DWORD obj = 0, t = 0, cur[12]; int st;
        if (!rd((BYTE*)m + 0x510F6DC, &obj, 4) || obj < 0x10000) st = 1;
        else if (!rd((void*)(obj + 0xB0), &t, 4) || t < 0x10000) st = 2;
        else if (!rd((void*)t, cur, sizeof cur)) st = 3;
        else st = 0;
        if (st != lastst || (st == 0 && t != lastobj)) { if (st) LOGF("true raw: waiting for the table (state %d, object %08lX)", st, (unsigned long)obj); lastst = st; }
        if (st) continue;
        if (t == last) continue;
        if (t != prev) { prev = t; same = 0; continue; } if (++same < 4) continue;      /* same table address for ~2 s: the game has finished loading it */                                   /* once per table: a mod (bloated raw) may put the stock numbers back afterwards */
        lastobj = t;
        if (!memcmp(cur, EX, sizeof EX)) {
            MEMORY_BASIC_INFORMATION mb; if (!VirtualQuery((void*)t, &mb, sizeof mb) || mb.State != MEM_COMMIT || mb.Type != MEM_PRIVATE || (mb.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY | PAGE_READONLY | PAGE_NOACCESS)) || (char*)t + 48 > (char*)mb.BaseAddress + mb.RegionSize) { LOGF("true raw: table at %08lX is not ordinary game memory (type %lx, protect %lx) - left alone", (unsigned long)t, (unsigned long)mb.Type, (unsigned long)mb.Protect); last = t; continue; }
            DWORD nw[12]; for (int i = 0; i < 12; i++) nw[i] = 100; SIZE_T g = 0;
            if (WriteProcessMemory(GetCurrentProcess(), (void*)t, nw, sizeof nw, &g) && g == sizeof nw) { LOGF("true raw: multiplier table at %08lX set to 100", (unsigned long)t); last = t; }
            else LOGF("true raw: could not write the table at %08lX (error %lu)", (unsigned long)t, GetLastError());
        } else { int all = 1; for (int i = 0; i < 12; i++) if (cur[i] != 100) all = 0; if (all) last = t; LOGF("true raw: table at %08lX has %s values (%lu,%lu,%lu..)", (unsigned long)t, all ? "true" : "other", (unsigned long)cur[0], (unsigned long)cur[1], (unsigned long)cur[2]); }
    }
    return 0;
}
static DWORD WINAPI start_manager(LPVOID u) {
    (void)u; char dll[MAX_PATH], cfg[MAX_PATH], cmd[2048], dir[MAX_PATH]; HMODULE self = NULL;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCSTR)start_manager, &self);
    GetModuleFileNameA(self, dll, MAX_PATH); lstrcpyA(cfg, dll); char *s = strrchr(cfg, '\\'); if (!s) return 0; lstrcpyA(s + 1, "mhfmm_stalker.txt");
    /* no log until the Mod Manager folder is known (never write into the game folder) */
    FILE *f = fopen(cfg, "r"); if (!f) return 0;
    char flags[256] = ""; if (!fgets(cmd, sizeof cmd, f)) { fclose(f); return 0; }
    if (!fgets(dir, sizeof dir, f)) dir[0] = 0;
    if (!fgets(flags, sizeof flags, f)) flags[0] = 0;
    fclose(f);
    for (char *p = cmd + lstrlenA(cmd); p > cmd && (p[-1] == '\n' || p[-1] == '\r'); ) *--p = 0;
    for (char *p = dir + lstrlenA(dir); p > dir && (p[-1] == '\n' || p[-1] == '\r'); ) *--p = 0;
    if (dir[0] && GetFileAttributesA(dir) != INVALID_FILE_ATTRIBUTES) { lstrcpyA(logp, dir); lstrcatA(logp, "\\mhfmm_stalker.log"); }          /* the log lives in the Mod Manager folder, not in the game folder */
    LOGF("game loaded the stalker (%s)", dll);
    if (strstr(flags, "rawg5")) { HANDLE t = CreateThread(NULL, 0, rawfix, NULL, 0, NULL); if (t) { CloseHandle(t); LOGF("standalone true raw (G5.2) is on"); } }
    if (!cmd[0]) return 0;                                                                /* no manager wanted */
    HANDLE h = OpenMutexA(SYNCHRONIZE, FALSE, "Local\\MHFModManagerRunning");
    if (h || GetLastError() == ERROR_ACCESS_DENIED) { LOGF("manager already running (mutex %s)", h ? "found" : "access denied"); if (h) CloseHandle(h); return 0; }          /* manager already running */
    STARTUPINFOA si = {sizeof si}; PROCESS_INFORMATION pi;
    if (CreateProcessA(NULL, cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, dir[0] ? dir : NULL, &si, &pi)) { LOGF("started: %s", cmd); CloseHandle(pi.hThread); CloseHandle(pi.hProcess); }
    else LOGF("CreateProcess failed (%lu): %s  (dir %s)", GetLastError(), cmd, dir);
    return 0;
}
BOOL WINAPI DllMain(HINSTANCE inst, DWORD why, LPVOID r) {
    (void)r; if (why == DLL_PROCESS_ATTACH) { DisableThreadLibraryCalls(inst); HANDLE t = CreateThread(NULL, 0, start_manager, NULL, 0, NULL); if (t) CloseHandle(t); (void)MHFMM_MARK; }
    return TRUE;
}
HRESULT WINAPI DirectInput8Create(HINSTANCE h, DWORD v, REFIID id, LPVOID *out, LPVOID u) {
    typedef HRESULT (WINAPI *F)(HINSTANCE, DWORD, REFIID, LPVOID *, LPVOID); F f = R() ? (F)GetProcAddress(real, "DirectInput8Create") : NULL; return f ? f(h, v, id, out, u) : E_FAIL; }
HRESULT WINAPI DllCanUnloadNow(void) { return S_FALSE; }
HRESULT WINAPI DllGetClassObject(REFCLSID c, REFIID i, LPVOID *o) {
    typedef HRESULT (WINAPI *F)(REFCLSID, REFIID, LPVOID *); F f = R() ? (F)GetProcAddress(real, "DllGetClassObject") : NULL; return f ? f(c, i, o) : E_FAIL; }
HRESULT WINAPI DllRegisterServer(void) { return E_FAIL; }
HRESULT WINAPI DllUnregisterServer(void) { return E_FAIL; }
