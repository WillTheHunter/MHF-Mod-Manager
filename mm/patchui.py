"""Panel for a mod's config page: apply the mod's changes permanently to the game DLL (backup kept) or restore the original."""
import os
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from .theme import Panel, Btn, C
from . import filepatch

def _nm(p):
    d = os.path.basename(os.path.dirname(p)); b = os.path.basename(p)
    return (d + "\\" + b) if d == "localize-dat" else b

class PatchPanel(Panel):
    def __init__(self, plan_fn, parent=None, extra="", on_change=None, data_plans=None, options=None):
        super().__init__(corners=True, radius=6); self.plan_fn = plan_fn; self.on_change = on_change; self.data_plans = data_plans or {}; self.opts = {}
        v = QVBoxLayout(self); v.setContentsMargins(24, 14, 24, 14); v.setSpacing(8)
        a = QLabel("PERMANENT PATCH - NO LOADER NEEDED"); a.setStyleSheet("color:%s;font-size:17px;font-weight:700;letter-spacing:1px;background:transparent;" % C["text"]); v.addWidget(a)
        b = QLabel("Writes the options switched on above into the game's files on disk, so they stay in effect without the Mod Manager. The original is saved next to it (.mhfmm.bak) and "
                   "'Restore original' puts it back. Close the game first. Press the button again after changing a switch.%s" % extra); b.setWordWrap(True); b.setStyleSheet("color:%s;font-size:13px;background:transparent;" % C["sub"]); v.addWidget(b)
        self.st = QLabel(""); self.st.setWordWrap(True); self.st.setMinimumHeight(34); self.st.setStyleSheet("color:%s;font-size:13px;background:transparent;" % C["gold"]); v.addWidget(self.st)
        if options:
            orow = QHBoxLayout(); orow.addWidget(QLabel("Patch:"))
            from PySide6.QtWidgets import QCheckBox
            for key, label in options:
                cb = QCheckBox(label); cb.setChecked(True); cb.toggled.connect(lambda *_: self.refresh_status()); self.opts[key] = cb; orow.addWidget(cb)
            orow.addStretch(); v.addLayout(orow)
        row = QHBoxLayout(); self.ba = Btn("Apply permanent patch", "green", font_px=14, pad=22, height=38); self.br = Btn("Restore original", "slate", font_px=14, pad=22, height=38)
        self.ba.clicked.connect(self.do_apply); self.br.clicked.connect(self.do_restore); row.addWidget(self.ba); row.addWidget(self.br); row.addStretch(); v.addLayout(row)
        QTimer.singleShot(0, self.refresh_status)
    def optvals(self):
        """{option key: '1'/'0'} from the 'Patch:' checkboxes"""
        return {k: "1" if cb.isChecked() else "0" for k, cb in self.opts.items()}
    def mgr(self):
        d = self.window(); a = getattr(d, "app", None) if d is not self else None
        return a if hasattr(a, "game_path") else None
    def paths(self):
        app = self.mgr(); return filepatch.module_paths(app) if app else []
    def path(self):
        p = self.paths(); return p[0] if p else None
    def targets(self):
        """[(path, kind, plan function)] - the game DLLs plus the data files (mhfpac.bin / mhfdat.bin) a mod wants to patch"""
        out = [(p, None, self.plan_fn) for p in self.paths()]
        app = self.mgr(); gp = app.game_path() if app else None
        if gp and self.data_plans:
            from . import store
            d = os.path.dirname(store.game_exe_of(gp) or gp)
            for name, fn in self.data_plans.items():
                # the game loads  localize-dat\\localize-<lang>-<name>  for its language and falls back to <name>: patch every one that exists
                for rel in [name] + [os.path.join("localize-dat", "localize-%s-%s" % (lg, name)) for lg in ("usa", "kor", "twn")]:
                    f = os.path.join(d, rel)
                    if os.path.isfile(f): out.append((f, "ecd", fn))
        return out
    def plan(self, path): return self.plan_fn(open(path, "rb").read())
    def notify(self):
        self.refresh_status()
        if self.on_change: self.on_change()
    def refresh_status(self):
        ts = self.targets()
        if not ts: self.st.setText("Game DLL not found - set the game exe in Settings."); return
        names = {"original": "original (not patched)", "patched": "patched with the current options", "mixed": "partly patched (press Apply to finish)", "modified": "different from this patch (backup exists)",
                 "unknown": "not what this patch expects - it will not be changed", "none": "nothing to patch (every option is off)"}; out = []
        for p, kind, fn in ts:
            try:
                if kind == "ecd": out.append("%s: %s" % (_nm(p), "patched by the manager (backup present)" if os.path.isfile(p + filepatch.BAK) else "original (not patched)")); continue   # decoding big data files is left for the buttons
                s, bak = filepatch.status(p, fn(filepatch.load(p)), None); out.append("%s: %s%s" % (_nm(p), names[s], ", backup present" if bak else ""))
            except Exception as ex: out.append("%s: %s" % (_nm(p), ex))
        self.st.setText("Status - " + "; ".join(out))
    def busy(self, on):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        if on: QApplication.setOverrideCursor(Qt.WaitCursor); QApplication.processEvents()
        else: QApplication.restoreOverrideCursor()
    def do_apply(self):
        from .app import ask, info
        ts = self.targets()
        if not ts: return info(self.window(), "Permanent patch", "Game DLL not found: set the game executable in Settings first.")
        if not ask(self.window(), "Permanent patch", "Write these options into\n%s\n\nThe original is kept as a backup next to each file. Make sure the game is closed. Big data files take a few seconds." % "\n".join(t[0] for t in ts), "Patch the files", "Cancel"): return
        msgs = []; self.busy(True)
        try:
            for p, kind, fn in ts:
                try:
                    plan = fn(filepatch.load(p, kind))
                    if kind == "ecd" and not plan: continue                            # this data file has nothing for the current options
                    ok, msg = filepatch.apply(p, plan, kind)
                except Exception as ex: ok, msg = False, "Could not build the patch: %s" % ex
                msgs.append("%s: %s" % (_nm(p), msg))
        finally: self.busy(False)
        info(self.window(), "Permanent patch", "\n\n".join(msgs) or "Nothing to patch."); self.notify()
    def do_restore(self):
        from .app import ask, info
        ts = self.targets()
        if not ts: return
        if not ask(self.window(), "Restore original", "Put the original files back from their backups?", "Restore", "Cancel"): return
        info(self.window(), "Restore original", "\n".join("%s: %s" % (_nm(p), filepatch.restore(p)[1]) for p, k, f in ts if os.path.isfile(p + filepatch.BAK)) or "No backups found - nothing to restore."); self.notify()


class StandalonePanel(Panel):
    """G5.2: its mhfo.dll is packed and the raw table is read from the game data at run time, so there is nothing to patch on disk.  A tiny dinput8.dll in the game folder sets
    the table to true raw in memory every time the game runs - no Mod Manager needed.  Nothing in the game data or the save is written."""
    def __init__(self, parent=None, on_change=None):
        super().__init__(corners=True, radius=6); self.on_change = on_change
        v = QVBoxLayout(self); v.setContentsMargins(24, 14, 24, 14); v.setSpacing(8)
        a = QLabel("PERMANENT TRUE RAW - NO MANAGER NEEDED"); a.setStyleSheet("color:%s;font-size:17px;font-weight:700;letter-spacing:1px;background:transparent;" % C["text"]); v.addWidget(a)
        b = QLabel("This game's mhfo.dll is packed and its raw table is loaded from the game data when the game runs, so it cannot be changed inside the files. Instead a small dinput8.dll is "
                   "placed in the game folder: every time the game starts it sets the table to true raw in memory, with or without the Mod Manager. No game data or save is changed. "
                   "'Restore original' takes it away (and puts back any file this manager patched in earlier versions). Close the game first. Element / status is shown by the running mod.")
        b.setWordWrap(True); b.setStyleSheet("color:%s;font-size:13px;background:transparent;" % C["sub"]); v.addWidget(b)
        self.st = QLabel(""); self.st.setWordWrap(True); self.st.setMinimumHeight(34); self.st.setStyleSheet("color:%s;font-size:13px;background:transparent;" % C["gold"]); v.addWidget(self.st)
        row = QHBoxLayout(); self.ba = Btn("Apply permanent patch", "green", font_px=14, pad=22, height=38); self.br = Btn("Restore original", "slate", font_px=14, pad=22, height=38)
        self.ba.clicked.connect(self.do_apply); self.br.clicked.connect(self.do_remove); row.addWidget(self.ba); row.addWidget(self.br); row.addStretch(); v.addLayout(row)
        QTimer.singleShot(0, self.refresh_status)
    def mgr(self):
        d = self.window(); a = getattr(d, "app", None) if d is not self else None
        return a if hasattr(a, "game_path") else None
    def gdir(self):
        from . import store
        app = self.mgr(); gp = app.game_path() if app else None
        return os.path.dirname(store.game_exe_of(gp) or gp) if gp else None
    def is_on(self):
        from . import stalk
        d = self.gdir()
        try: return bool(d) and stalk.installed(d) and "rawg5" in stalk.flags(d)
        except Exception: return False
    def refresh_status(self):
        from . import stalk
        d = self.gdir()
        if not d: self.st.setText("Game not found - set the game executable in Settings."); return
        on = stalk.installed(d) and "rawg5" in stalk.flags(d)
        self.st.setText("Status - " + ("ON: true raw is set every time the game starts (%s)." % d if on else "not applied."))
    def legacy_restore(self, d):
        out = []
        for rel in ("mhfo.dll", "mhfo-hd.dll", "mhfdat.bin", "mhfpac.bin") + tuple(os.path.join("localize-dat", "localize-%s-%s" % (lg, n)) for lg in ("usa", "kor", "twn") for n in ("mhfdat.bin", "mhfpac.bin")):
            f = os.path.join(d, rel)
            if os.path.isfile(f + filepatch.BAK): out.append("%s: %s" % (_nm(f), filepatch.restore(f)[1]))
        return out
    def do_apply(self):
        from .app import info
        from .app import ask
        from . import store, stalk
        app = self.mgr(); d = self.gdir()
        if not d: return info(self.window(), "Permanent true raw", "Game executable not found: set it in Settings first.")
        if not ask(self.window(), "Permanent true raw", "Put the true raw loader (dinput8.dll) into\n%s\n\nA dinput8.dll that is already there is kept and still loaded. No game data or save is changed. Make sure the game is closed." % d, "Apply", "Cancel"): return
        s = app.settings; s["raw_dirs"] = [x for x in s.get("raw_dirs", []) if stalk.norm(x) != stalk.norm(d)] + [d]; store.save_settings(s)
        bad = stalk.sync(s)
        info(self.window(), "Permanent true raw", "\n".join(bad) if bad else "Done. Start the game: the raw multipliers are set to true raw while it runs.\n\nElement / status is shown by the running mod (Settings > Games > Stalk the game window).")
        self.refresh_status(); self.on_change and self.on_change()
    def do_remove(self):
        from .app import info
        from . import store, stalk
        app = self.mgr(); d = self.gdir()
        if not d: return
        from .app import ask
        if not ask(self.window(), "Remove", "Remove the permanent true raw loader from\n%s ?" % d, "Remove", "Cancel"): return
        s = app.settings; s["raw_dirs"] = [x for x in s.get("raw_dirs", []) if stalk.norm(x) != stalk.norm(d)]; store.save_settings(s)
        msgs = stalk.sync(s) + self.legacy_restore(d)
        info(self.window(), "Permanent true raw", "\n".join(msgs) or "Removed."); self.refresh_status(); self.on_change and self.on_change()
