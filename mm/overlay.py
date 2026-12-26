"""Overlay window: a small always-on-top panel that opens over the game window with a hotkey (like the hit-zone viewer's).
It lives in the manager process (no hooks, nothing injected), follows the game window, and lets you switch mods on/off and change their options.
Works with a windowed / borderless game; a game in exclusive fullscreen draws over every other window."""
import os, time
from PySide6.QtCore import Qt, QTimer, QPoint, QRect, QSize, QEvent
from PySide6.QtGui import QPainter, QColor, QPen, QCursor, QGuiApplication
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel, QCheckBox, QSpinBox, QComboBox, QLineEdit, QPushButton, QFrame, QSizePolicy, QApplication)
from . import store, winproc, theme, res
from .theme import C

IS_WIN = os.name == "nt"
if IS_WIN:
    import ctypes, ctypes.wintypes as wt
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.GetForegroundWindow.restype = wt.HWND
    u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u32.IsWindowVisible.argtypes = [wt.HWND]; u32.IsIconic.argtypes = [wt.HWND]
    u32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    u32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
    u32.SetForegroundWindow.argtypes = [wt.HWND]
    u32.GetAncestor.argtypes = [wt.HWND, wt.UINT]; u32.GetAncestor.restype = wt.HWND
    u32.GetAsyncKeyState.argtypes = [ctypes.c_int]; u32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    WNDENUM = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    u32.EnumWindows.argtypes = [WNDENUM, wt.LPARAM]

def game_windows(pids):
    """[(hwnd, client rect in screen pixels)] of the visible top-level windows of the game, biggest first"""
    out = []
    if not IS_WIN or not pids: return out
    want = set(pids)
    def cb(h, _):
        try:
            pid = wt.DWORD(0); u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in want and u32.IsWindowVisible(h) and not u32.IsIconic(h):
                r = wt.RECT(); u32.GetClientRect(h, ctypes.byref(r)); p = wt.POINT(0, 0); u32.ClientToScreen(h, ctypes.byref(p))
                if r.right - r.left >= 320 and r.bottom - r.top >= 200: out.append((int(h or 0), QRect(p.x, p.y, r.right - r.left, r.bottom - r.top)))
        except Exception: pass
        return True
    u32.EnumWindows(WNDENUM(cb), 0)
    out.sort(key=lambda t: -(t[1].width() * t[1].height())); return out

def to_qt(r):
    """a rectangle in physical screen pixels (what Windows reports for the game) -> Qt's coordinates, which shrink by the display scaling (125 %, 150 % ...)"""
    for s in QGuiApplication.screens():
        g = s.geometry(); f = s.devicePixelRatio()
        if QRect(g.topLeft(), QSize(round(g.width() * f), round(g.height() * f))).contains(r.center()):
            return QRect(g.x() + round((r.x() - g.x()) / f), g.y() + round((r.y() - g.y()) / f), round(r.width() / f), round(r.height() / f))
    return r

def foreground_pid():
    if not IS_WIN: return 0
    pid = wt.DWORD(0); u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid)); return pid.value

def foreground_owned_by(hwnd, but=()):
    """is the window in front `hwnd` itself or something that belongs to it (its dialogs, file pickers, drop-down lists)?"""
    if not IS_WIN or not hwnd: return False
    h = u32.GetForegroundWindow()
    return bool(h) and int(h) not in but and int(u32.GetAncestor(h, 3) or 0) == hwnd       # 3 = GA_ROOTOWNER

# the taskbar with its thumbnails and tray pop-ups. Nothing else of Windows counts: Explorer folders, the desktop, Settings and other apps must not be covered
TASKBAR_CLASSES = {"shell_traywnd", "shell_secondarytraywnd", "tasklistthumbnailwnd", "tasklistoverlaywnd", "notifyiconoverflowwindow", "trayshowdesktopbutton",
                   "xamlexplorerhostislandwindow", "toplevelwindowforoverflowxamlisland"}
def foreground_is_taskbar():
    if not IS_WIN: return False
    buf = ctypes.create_unicode_buffer(256); u32.GetClassNameW(u32.GetForegroundWindow(), buf, 256)
    return buf.value.lower() in TASKBAR_CLASSES

def key_down(vk):
    return bool(IS_WIN and (u32.GetAsyncKeyState(int(vk)) & 0x8000))

def qss(scale):
    fs = max(9, int(round(13 * scale / 100.0)))
    return """
#ovroot { background:%(bg0)s; border:1px solid %(bronze)s; }
#ovbar { background:%(panel0)s; border-bottom:1px solid %(bronze)s; }
QLabel { color:%(text)s; background:transparent; font-size:%(fs)dpx; }
#ovtitle { color:%(gold)s; font-weight:bold; font-size:%(fs2)dpx; }
#ovsub { color:%(sub)s; font-size:%(fs1)dpx; }
QCheckBox { color:%(text)s; spacing:8px; font-size:%(fs)dpx; }
QCheckBox::indicator { width:16px; height:16px; border:1px solid %(slate_hi)s; border-radius:3px; background:%(inner)s; }
QCheckBox::indicator:checked { image:url(%(chk)s); border:1px solid %(bronze_hi)s; }
QLineEdit, QSpinBox, QComboBox { background:%(inner)s; color:%(text)s; border:1px solid %(line)s; border-radius:3px; padding:2px 6px; font-size:%(fs)dpx; min-height:20px; }
QComboBox QAbstractItemView { background:%(inner)s; color:%(text)s; selection-background-color:%(slate0)s; }
QPushButton { background:%(slate0)s; color:%(text)s; border:1px solid %(slate_hi)s; border-radius:3px; padding:3px 10px; font-size:%(fs)dpx; }
QPushButton:hover { border:1px solid %(bronze_hi)s; }
#ovclose { font-weight:bold; padding:0 8px; }
QScrollArea { border:none; background:transparent; } QScrollArea > QWidget > QWidget { background:transparent; }
QScrollBar:vertical { background:transparent; width:10px; margin:2px; } QScrollBar::handle:vertical { background:%(line)s; border-radius:4px; min-height:24px; }
QScrollBar::add-line, QScrollBar::sub-line { height:0; }
#ovmod { background:%(panel1)s; border:1px solid %(line)s; border-radius:4px; }
""" % dict(C, fs=fs, fs1=max(8, fs - 2), fs2=fs + 2, chk=res.asset("check_ok.png").replace("\\", "/"))

class ModRow(QFrame):
    """one mod: enable checkbox, name, and (folded) its options; every change is written straight to the mod's config and reloaded in the game"""
    def __init__(self, ov, mod, enabled):
        super().__init__(); self.setObjectName("ovmod"); self.ov = ov; self.mod = mod; self.getters = {}; self.opened = False
        v = QVBoxLayout(self); v.setContentsMargins(8, 6, 8, 6); v.setSpacing(6)
        h = QHBoxLayout(); v.addLayout(h)
        self.chk = QCheckBox(mod.name); self.chk.setChecked(enabled); self.chk.toggled.connect(lambda on: ov.app.set_enabled(mod, on)); h.addWidget(self.chk, 1)
        has = bool(mod.schema) or bool(mod.ui)
        self.more = QPushButton("Options"); self.more.setVisible(has); self.more.setCursor(Qt.PointingHandCursor); self.more.clicked.connect(self.toggle); h.addWidget(self.more)
        self.box = QWidget(); self.box.setVisible(False); v.addWidget(self.box)
    def toggle(self):
        self.opened = not self.opened
        if self.opened and self.mod.ui and not getattr(self, "page", None): self.build_page()
        elif self.opened and not self.mod.ui and not self.getters: self.build()
        if self.opened: self.ov.mod = self.mod
        self.box.setVisible(self.opened); self.more.setText("Hide" if self.opened else "Options"); self.ov.remember_open(self)
    def build_page(self):
        """the mod's own config page (the same one the manager shows), embedded in the overlay: nothing opens, nothing blocks, the game stays clickable"""
        import importlib.util, traceback
        v = QVBoxLayout(self.box); v.setContentsMargins(0, 0, 0, 0)
        try:
            path = os.path.join(self.mod.dir, self.mod.ui); spec = importlib.util.spec_from_file_location("modui_ov_" + self.mod.id, path); m = importlib.util.module_from_spec(spec)
            import sys
            sys.path.insert(0, store.ROOT); sys.path.insert(0, self.mod.dir); spec.loader.exec_module(m)
            self.ov.mod = self.mod
            try: self.page = m.create_widget(self.mod.dir, self.ov.app.ver, self.box, compact=True)          # the small overlay version of the page
            except TypeError: self.page = m.create_widget(self.mod.dir, self.ov.app.ver, self.box)
            v.addWidget(self.page)
        except Exception:
            self.page = QLabel("Could not load the page:\n" + traceback.format_exc(limit=3)); self.page.setWordWrap(True); v.addWidget(self.page)
    def build(self):
        from PySide6.QtWidgets import QGridLayout
        g = QGridLayout(self.box); g.setContentsMargins(0, 0, 0, 0); g.setVerticalSpacing(6); g.setColumnStretch(1, 1); vals = store.load_cfg(self.mod)
        for i, f in enumerate(self.mod.schema):
            t = f.get("type", "bool"); key = f["key"]; lb = QLabel(f.get("label", key)); lb.setWordWrap(True); g.addWidget(lb, i, 0)
            if t == "bool":
                w = QCheckBox(); w.setChecked(str(vals.get(key, f.get("default", 0))) not in ("0", "False", "false", "")); get = lambda w=w: int(w.isChecked()); w.toggled.connect(self.save)
            elif t == "int":
                w = QSpinBox(); w.setRange(f.get("min", 0), f.get("max", 9999)); w.setValue(int(vals.get(key, f.get("default", 0)))); get = lambda w=w: w.value(); w.editingFinished.connect(self.save); w.valueChanged.connect(lambda *_: self.later())
            elif t == "choice":
                w = QComboBox(); w.addItems([str(o) for o in f.get("options", [])]); w.setCurrentText(str(vals.get(key, f.get("default", "")))); get = lambda w=w: w.currentText(); w.currentTextChanged.connect(lambda *_: self.save())
            else:
                w = QLineEdit(str(vals.get(key, f.get("default", "")))); get = lambda w=w: w.text(); w.editingFinished.connect(self.save)
            if f.get("help"): w.setToolTip(f["help"])
            g.addWidget(w, i, 1); self.getters[key] = get
    def later(self):
        if not hasattr(self, "_t"): self._t = QTimer(self); self._t.setSingleShot(True); self._t.timeout.connect(self.save)
        self._t.start(600)
    def save(self):
        vals = {k: g() for k, g in self.getters.items()}
        if vals == getattr(self, "_last", None): return
        self._last = vals; store.save_cfg(self.mod, vals); self.ov.app.bump(self.mod)

class OverlayWindow(QWidget):
    M = 6                                                                                           # resize margin
    def __init__(self, app):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.app = app; self.setObjectName("ovroot"); self.setAttribute(Qt.WA_ShowWithoutActivating, False); self.setMouseTracking(True); self.setMinimumSize(300, 180)
        self.setWindowTitle("MHF Mod Manager overlay"); self._origin = QPoint(0, 0); self._prev_down = False; self._hidden_by_focus = False; self._game_hwnd = 0; self._rows = {}; self._sig = None; self._stamps = {}; self._scroll_at = None
        self._user_moved = False; self._anchored = False      # only a drag by the user is remembered, and a position only while the game window is known
        root = QVBoxLayout(self); root.setContentsMargins(self.M, self.M, self.M, self.M); root.setSpacing(0)
        inner = QFrame(); inner.setObjectName("ovinner"); inner.setMouseTracking(True); root.addWidget(inner); il = QVBoxLayout(inner); il.setContentsMargins(0, 0, 0, 0); il.setSpacing(0)
        self.bar = QFrame(); self.bar.setObjectName("ovbar"); self.bar.setFixedHeight(32); bl = QHBoxLayout(self.bar); bl.setContentsMargins(10, 0, 4, 0)
        self.title = QLabel("Mods"); self.title.setObjectName("ovtitle"); bl.addWidget(self.title, 1)
        self.sub = QLabel(""); self.sub.setObjectName("ovsub"); bl.addWidget(self.sub)
        x = QPushButton("X"); x.setObjectName("ovclose"); x.setFixedSize(26, 22); x.clicked.connect(self.close_overlay); bl.addWidget(x); il.addWidget(self.bar)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.host = QWidget(); self.hl = QVBoxLayout(self.host); self.hl.setContentsMargins(8, 8, 8, 8); self.hl.setSpacing(8); self.hl.addStretch(); self.scroll.setWidget(self.host); il.addWidget(self.scroll, 1)
        install_drag(self.bar, self); self.apply_look()
        self.mod = None; QApplication.instance().installEventFilter(self)
        self.timer = QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(40); self._slow = 0
        self.save_t = QTimer(self); self.save_t.setSingleShot(True); self.save_t.timeout.connect(self.save_geometry)
    # ---- look
    def cfg(self): return self.app.settings["overlay"]
    def apply_look(self):
        o = self.cfg(); self.setStyleSheet(qss(int(o["scale"]))); self.setWindowOpacity(max(0.2, min(1.0, int(o["opacity"]) / 100.0)))
    def paintEvent(self, e):
        p = QPainter(self); p.fillRect(self.rect(), QColor(C["bg0"])); p.setPen(QPen(QColor(C["bronze"]), 2)); p.drawRect(self.rect().adjusted(1, 1, -1, -1))
    # ---- game window tracking
    def find_game(self):
        pids = winproc.find_pids(self.app.game_names()) if IS_WIN else []
        wins = game_windows(pids); self._pids = set(pids)
        if wins: self._game_hwnd, rect = wins[0]; return to_qt(rect)
        self._game_hwnd = 0; return None
    def rect_from_cfg(self, origin):
        o = self.cfg(); return QRect(origin.x() + int(o["x"]), origin.y() + int(o["y"]), int(o["w"]), int(o["h"]))
    def clamp_to_screen(self, r):
        scr = QGuiApplication.screenAt(r.center()) or QGuiApplication.primaryScreen(); a = scr.availableGeometry()
        w = min(r.width(), a.width()); h = min(r.height(), a.height()); x = max(a.left(), min(r.x(), a.right() - w + 1)); y = max(a.top(), min(r.y(), a.bottom() - h + 1)); return QRect(x, y, w, h)
    def open_overlay(self):
        first = not self._rows; self.drop_stale(); self.refresh_rows(); gr = self.find_game(); self._origin = gr.topLeft() if gr else QPoint(0, 0); self._anchored = gr is not None; self._user_moved = False
        self.setGeometry(self.clamp_to_screen(self.rect_from_cfg(self._origin))); self.show(); self.raise_(); self.activateWindow(); self._hidden_by_focus = False
        at = int(self.cfg().get("scroll", 0)) if first else self._scroll_at
        if at is not None: QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(at))     # after the panels got their size
    def open_page(self, mod):
        """a mod's own config page: a separate, non-modal window floating above the game. The manager window is neither shown nor raised and nothing is blocked,
        so the game and the overlay stay clickable."""
        from .app import ConfigDialog
        pages = self.__dict__.setdefault("_pages", {}); d = pages.get(mod.id)
        try:
            if d is not None and d.isVisible(): d.raise_(); d.activateWindow(); return
        except RuntimeError: pass
        d = ConfigDialog(self.app, mod); pages[mod.id] = d
        d.setParent(None, d.windowFlags() | Qt.WindowStaysOnTopHint | Qt.Tool); d.setWindowModality(Qt.NonModal)
        def back(*_):
            if self._game_hwnd and IS_WIN and self.isVisible() is not None: u32.SetForegroundWindow(self._game_hwnd)
        d.finished.connect(back); d.show(); d.raise_(); d.activateWindow()
    # ---- what was open: the panels stay alive while the overlay is closed; which mods were unfolded and the scroll position are also saved for the next start
    def remember_open(self, row):
        o = self.cfg(); opened = [i for i in o.get("open", []) if i != row.mod.id]
        if row.opened: opened.append(row.mod.id)
        if opened != o.get("open", []): o["open"] = opened; store.save_settings(self.app.settings)
    def remember_view(self):
        self._scroll_at = self.scroll.verticalScrollBar().value(); self.cfg()["scroll"] = self._scroll_at
        self._stamps = {i: data_stamp(r.mod) for i, r in self._rows.items()}
    def drop_stale(self):
        """mods whose saved files were changed elsewhere (the manager's own config window) get a fresh panel; all others are kept as they were"""
        for i, r in list(self._rows.items()):
            if i in self._stamps and self._stamps[i] != data_stamp(r.mod): self.drop_row(i); self._sig = None
        self._stamps = {}
    def drop_row(self, mod_id):
        r = self._rows.pop(mod_id); self.hl.removeWidget(r); r.hide(); r.setParent(None); r.deleteLater()
    def own_windows(self):
        """the overlay and the pages opened from it: never counted as the manager's main window"""
        ids = [int(self.winId())]
        for d in self.__dict__.get("_pages", {}).values():
            try:
                if d.isVisible(): ids.append(int(d.winId()))
            except RuntimeError: pass
        return ids
    def hide_pages(self):
        """the mods' own config windows opened from the overlay are always-on-top too: they step aside together with it"""
        for d in self.__dict__.get("_pages", {}).values():
            try:
                if d.isVisible(): d.hide(); self.__dict__.setdefault("_tucked", []).append(d)
            except RuntimeError: pass
    def show_pages(self):
        for d in self.__dict__.pop("_tucked", []):
            try: d.setAttribute(Qt.WA_ShowWithoutActivating); d.show()
            except RuntimeError: pass
    def close_overlay(self):
        if self.isVisible(): self.remember_view()
        was = self.isVisible(); self.hide()
        if was and self._game_hwnd and IS_WIN: u32.SetForegroundWindow(self._game_hwnd)      # give the keyboard back to the game
    def toggle(self):
        if self.isVisible(): self.close_overlay()
        else: self.open_overlay()
    def save_geometry(self):
        if not self._user_moved: return      # placed by the program (opening, following the game, fitting the screen): keep what the user chose
        o = self.cfg(); g = self.geometry(); o["w"] = g.width(); o["h"] = g.height()
        if self._anchored: o["x"] = g.x() - self._origin.x(); o["y"] = g.y() - self._origin.y()
        store.save_settings(self.app.settings)
    # ---- polling: hotkey, follow the game, hide when something else is in front
    def poll(self):
        o = self.cfg()
        if not o.get("enabled"):
            if self.isVisible(): self.hide()
            return
        fg = foreground_pid(); mine = os.getpid()
        if not fg: return                                            # no window in front for a moment (switching): leave things as they are
        on_manager = foreground_owned_by(int(self.app.winId()), self.own_windows())    # the Mod Manager's window is in front: do not cover it
        inside = not on_manager and (fg == mine or fg in getattr(self, "_pids", ()) or foreground_is_taskbar())
        vk = int(o["vk"]); down = key_down(vk) if vk else False
        if down and not self._prev_down and inside and not self._capturing(): self.toggle()
        self._prev_down = down
        self._slow += 1
        if self._slow % 4: return
        if inside: self.show_pages()
        else: self.hide_pages()
        if not self.isVisible() and not self._hidden_by_focus:
            if self._slow % 20 == 0: self.find_game()                                                # keep the pid set fresh for the hotkey check
            return
        gr = self.find_game()
        if self.isVisible():
            if not inside:      # any window other than the game, the taskbar or the overlay's own: do not cover it
                self._hidden_by_focus = True; self.hide(); self.hide_pages(); return
            if gr is not None and (gr.topLeft() != self._origin or not self._anchored):
                if self.save_t.isActive(): self.save_t.stop(); self.save_geometry()      # a drag that was not written yet
                self._user_moved = False; self._origin = gr.topLeft(); self._anchored = True      # the game window moved (or just appeared): go to its place
                self.setGeometry(self.clamp_to_screen(self.rect_from_cfg(self._origin)))
            if int(time.time() * 2) % 2 == 0: self.refresh_rows()
        elif self._hidden_by_focus and inside and (self._game_hwnd or fg == mine):
            self._hidden_by_focus = False; self.show()
    def _capturing(self):
        w = QGuiApplication.focusWindow(); return False if w is None else bool(getattr(self.app, "_capturing_key", False))
    # ---- mod rows
    def refresh_rows(self):
        g = self.app.g; ver = g["version"]; en = self.app.settings["enabled"].get(g["id"], []); every = [m for m in self.app.good_mods() if m.supports(ver)]
        show_hidden = self.app.settings.get("show_hidden", False); mods = [m for m in every if show_hidden or not self.app.is_hidden(m)]      # as in the main window
        sig = (g["id"], ver, bool(every), tuple((m.id, mod_key(m)) for m in mods))
        if sig != self._sig:
            self._sig = sig; want = {m.id: (g["id"], ver, mod_key(m)) for m in mods}
            for i in [i for i, r in self._rows.items() if want.get(i) != r.key]: self.drop_row(i)     # removed, updated, or another game
            while self.hl.count() > 1:                                                                  # take everything out of the layout (not the stretch)
                w = self.hl.takeAt(0).widget()
                if w is not None and not isinstance(w, ModRow): w.hide(); w.deleteLater()
            opened = list(self.cfg().get("open", []))
            for n, m in enumerate(mods):
                r = self._rows.get(m.id); new = r is None
                if new: r = ModRow(self, m, m.id in en); r.key = want[m.id]; self._rows[m.id] = r
                r.mod = m; self.hl.insertWidget(n, r)
                if new and m.id in opened and r.more.isVisibleTo(r): r.toggle()
            self.title.setText("Mods - " + g["name"])
            if not mods: self.hl.insertWidget(0, QLabel("All mods are hidden." if every else "No mods for this game version."))
        for m in mods:
            r = self._rows.get(m.id)
            if r is not None and r.chk.isChecked() != (m.id in en) and not r.chk.hasFocus(): r.chk.blockSignals(True); r.chk.setChecked(m.id in en); r.chk.blockSignals(False)
        st = "attached" if self.app.state.get("attached") else "not attached"; self.sub.setText(st)
    # ---- moving / resizing with the mouse
    def edges(self, pos):
        m = self.M + 2; r = self.rect(); ed = Qt.Edges()
        if pos.x() < m: ed |= Qt.LeftEdge
        if pos.x() > r.width() - m: ed |= Qt.RightEdge
        if pos.y() < m: ed |= Qt.TopEdge
        if pos.y() > r.height() - m: ed |= Qt.BottomEdge
        return ed
    def cursor_for(self, ed):
        L, R, T, B = bool(ed & Qt.LeftEdge), bool(ed & Qt.RightEdge), bool(ed & Qt.TopEdge), bool(ed & Qt.BottomEdge)
        if (L and T) or (R and B): return Qt.SizeFDiagCursor
        if (R and T) or (L and B): return Qt.SizeBDiagCursor
        if L or R: return Qt.SizeHorCursor
        if T or B: return Qt.SizeVerCursor
        return Qt.ArrowCursor
    def mouseMoveEvent(self, e):
        self.setCursor(self.cursor_for(self.edges(e.position().toPoint()))); super().mouseMoveEvent(e)
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton: return super().mousePressEvent(e)
        ed = self.edges(e.position().toPoint()); wh = self.windowHandle()
        if ed and wh: self._user_moved = True; wh.startSystemResize(ed); return
        super().mousePressEvent(e)
    def moveEvent(self, e): self.save_t.start(400); super().moveEvent(e)
    def resizeEvent(self, e): self.save_t.start(400); super().resizeEvent(e)
    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.MouseButtonPress, QEvent.FocusIn) and isinstance(obj, QWidget) and self.isVisible():      # which mod's page is the user working in? (pages reload their mod through window().mod)
            p = obj
            while p is not None:
                if isinstance(p, ModRow): self.mod = p.mod; break
                p = p.parentWidget()
        return False
    def hideEvent(self, e):
        if not self._hidden_by_focus: self.save_geometry()      # (also saves the scroll position noted above)
        super().hideEvent(e)

def mtime(path):
    try: return os.stat(path).st_mtime_ns
    except OSError: return 0

def mod_key(mod):
    """changes when the mod itself was updated or reinstalled: its panel has to be built again"""
    return (mod.dir, mtime(os.path.join(mod.dir, "mod.json")), mtime(os.path.join(mod.dir, mod.ui)) if mod.ui else 0)

def data_stamp(mod):
    """the files a config page saves; if they change while the overlay is closed, the page is out of date"""
    return (mtime(mod.cfg_path), mtime(os.path.join(mod.dir, "edits.txt")))

def install_drag(widget, win):
    """dragging a header widget moves the whole overlay window"""
    def press(e):
        if e.button() == Qt.LeftButton and win.windowHandle(): win._user_moved = True; win.windowHandle().startSystemMove()
    widget.mousePressEvent = press
