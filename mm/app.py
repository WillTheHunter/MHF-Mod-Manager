import traceback, os, sys, time, json, subprocess, importlib.util, traceback
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QPoint, QSize, QUrl, Signal, QFileInfo, QEvent
from PySide6.QtGui import QAction, QIcon, QPixmap, QPainter, QColor, QLinearGradient, QPen, QFont, QImage, QFontMetrics, QDesktopServices, QCursor, QRadialGradient, QGuiApplication
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QScrollArea, QFileDialog, QDialog, QStackedWidget, QFontComboBox, QPlainTextEdit, QComboBox,
                               QListWidget, QListWidgetItem, QCompleter, QFileIconProvider, QCheckBox, QLineEdit, QSpinBox, QFrame, QMenu, QSizePolicy, QStackedLayout, QSystemTrayIcon)
from . import store, winproc, theme, res, stalk
from . import filepatch, patchui, gamedata        # (only the mods' config pages use these: importing them here makes the exe build bundle them)
from .overlay import OverlayWindow
from .theme import *

def make_qss():
    c = C; fam = theme.FAMILY or "Segoe UI"
    return """
QWidget { color: %(text)s; font-family: "%(fam)s","Segoe UI","Roboto","Open Sans","DejaVu Sans"; font-size: %(fs)dpx; }
QToolTip { background:%(panel0)s; color:%(text)s; border:1px solid %(bronze)s; padding:4px; }
QLineEdit, QSpinBox, QComboBox { background:%(inner)s; border:1px solid %(line)s; border-radius:4px; padding:5px 8px; selection-background-color:#d9791a; selection-color:#ffffff; min-height:22px; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border:1px solid %(bronze_hi)s; }
QComboBox::drop-down { border:none; width:26px; } QComboBox QAbstractItemView { background:%(inner)s; border:1px solid %(bronze)s; selection-background-color:%(slate0)s; selection-color:%(text)s; outline:0; }
QListWidget { background:%(inner)s; border:1px solid %(line)s; border-radius:4px; outline:0; } QListWidget::item { padding:6px 8px; } QListWidget::item:selected { background:%(slate0)s; color:%(text)s; }
QCheckBox { spacing:8px; } QCheckBox::indicator { width:18px; height:18px; border:1px solid %(slate_hi)s; border-radius:3px; background:%(inner)s; } QCheckBox::indicator:checked { image:url(%(chk)s); }
QScrollArea { border:none; background:transparent; } QScrollArea > QWidget > QWidget { background:transparent; }
QScrollBar:vertical { background:transparent; width:12px; margin:2px; } QScrollBar::handle:vertical { background:%(line)s; border-radius:4px; min-height:30px; } QScrollBar::handle:vertical:hover { background:%(bronze)s; }
QScrollBar::add-line, QScrollBar::sub-line { height:0; } QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QSlider::groove:horizontal { height:6px; background:%(line)s; border-radius:3px; } QSlider::sub-page:horizontal { background:#d9791a; border-radius:3px; } QSlider::handle:horizontal { width:16px; margin:-6px 0; border-radius:8px; background:#f5a431; border:1px solid #ffd48a; }
QPlainTextEdit { background:%(inner)s; border:1px solid %(line)s; border-radius:4px; selection-background-color:#d9791a; selection-color:#ffffff; }
QDialog { background:%(bg1)s; } QLabel { background:transparent; }
QPushButton { background:%(slate0)s; color:%(text)s; border:1px solid %(slate_hi)s; border-radius:4px; padding:6px 14px; }
""" % dict(c, fam=fam, fs=int(round(14 * theme.FS)), chk=res.asset("check_x.png").replace("\\", "/"))
SANS_B = None

def lab(text, px, color, weight=QFont.Normal, spacing=0.0, caps=False, serif=False, parent=None):
    px = int(round(px * theme.FS)); l = QLabel(text, parent); f = pick_font(SERIF if serif else SANS, px, weight, spacing, caps, scale=False); l.setFont(f)
    l.setStyleSheet("color:%s;background:transparent;font-size:%dpx;font-weight:%d;font-family:'%s';%s%s" % (C[color], px, int(weight), f.family(), ("letter-spacing:%.1fpx;" % spacing) if spacing else "", "text-transform:uppercase;" if caps else "")); return l

class Backdrop(QWidget):
    """window background + bronze outer frame (+ ornaments in textured mode)"""
    TOP = 58; BOT = 42
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform); r = QRectF(self.rect())
        g = QLinearGradient(r.topLeft(), r.bottomLeft()); g.setColorAt(0, col("bg1")); g.setColorAt(1, col("bg0")); p.fillRect(self.rect(), g)
        if not theme.light():
            vg = QRadialGradient(r.center(), r.width() * 0.75); vg.setColorAt(0, QColor(30, 60, 80, 40)); vg.setColorAt(1, QColor(0, 0, 0, 90)); p.fillRect(self.rect(), vg)
        p.setPen(QPen(col("bronze"), 2)); p.setBrush(Qt.NoBrush); p.drawRect(r.adjusted(1, 1, -1, -1)); p.setPen(QPen(col("bronze_hi", 0.25), 1)); p.drawRect(r.adjusted(5, 5, -5, -5))
        if theme.textured():
            cp = tex("ornamental_corner"); sz = 62; ox, oy = 7, self.TOP + 2
            for (x, y, fx, fy) in ((ox, oy, 1, 1), (r.width() - ox, oy, -1, 1), (ox, r.height() - self.BOT - 4, 1, -1), (r.width() - ox, r.height() - self.BOT - 4, -1, -1)):
                p.save(); p.translate(x, y); p.scale(fx, fy); p.drawPixmap(QRectF(0, 0, sz, sz), cp, QRectF(cp.rect())); p.restore()
            fl = tex("ornament_flourish"); fw = 150; fh = fw * fl.height() / fl.width(); p.setOpacity(0.9); p.drawPixmap(QRectF(r.center().x() - fw / 2, self.TOP - 10, fw, fh), fl, QRectF(fl.rect())); p.setOpacity(1)

class TitleBar(QWidget):
    def __init__(self, win, title):
        super().__init__(win); self.win = win; self.setFixedHeight(56); self.title = title; self.pix = None
        h = QHBoxLayout(self); h.setContentsMargins(18, 0, 10, 0); h.setSpacing(0); h.addStretch()
        self.bmin = IconBtn("min"); self.bmax = IconBtn("max"); self.bclose = IconBtn("close", danger=True)
        self.bmin.clicked.connect(win.minimize_clicked); self.bmax.clicked.connect(win.toggle_max); self.bclose.clicked.connect(win.close)
        for b in (self.bmin, self.bmax, self.bclose): h.addWidget(b)
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform); r = QRectF(self.rect()); g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor("#2a2a26") if theme.textured() else col("panel0")); g.setColorAt(1, QColor("#1b1d1c") if theme.textured() else col("panel1")); p.fillRect(self.rect(), g)
        p.setPen(QPen(col("bronze"), 2)); p.drawLine(QPointF(0, r.bottom() - 1), QPointF(r.right(), r.bottom() - 1)); p.setPen(QPen(col("bronze_hi", 0.3), 1)); p.drawLine(QPointF(0, r.bottom() - 4), QPointF(r.right(), r.bottom() - 4))
        em = tex("emblem")
        if self.pix: p.drawPixmap(QRectF(14, 10, 36, 36), self.pix, QRectF(self.pix.rect()))
        elif not em.isNull() and not theme.light(): p.drawPixmap(QRectF(12, 8, 40, 40), em, QRectF(em.rect()))
        else: ef = QFont("Segoe UI Emoji"); ef.setPixelSize(30); p.setFont(ef); p.setPen(col("gold")); p.drawText(QRectF(10, 4, 44, 46), Qt.AlignCenter, "\U0001F409")
        p.setFont(pick_font(SANS, 20, QFont.Bold, 0.5)); p.setPen(QColor("#ece3cf") if not theme.light() else col("gold")); p.drawText(QRectF(62, 0, r.width() - 200, r.height() - 3), Qt.AlignVCenter | Qt.AlignLeft, self.title)
    def mouseDoubleClickEvent(self, e): self.win.toggle_max()
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle(): self.win.windowHandle().startSystemMove()

def emoji_icon(px=64):
    pm = QPixmap(px, px); pm.fill(Qt.transparent); p = QPainter(pm); f = QFont("Segoe UI Emoji"); f.setPixelSize(int(px * .8)); p.setFont(f); p.drawText(QRectF(0, 0, px, px), Qt.AlignCenter, "\U0001F409"); p.end(); return QIcon(pm)

_icache = {}
def _fit_pixmap(img, px=64):
    """crop the transparent margin, then scale the picture up/down smoothly so it fills a px x px square (small exe icons become big enough)"""
    img = img.convertToFormat(QImage.Format_ARGB32)
    if img.isNull() or img.width() < 1: return None
    w, h = img.width(), img.height(); bpl = img.bytesPerLine(); raw = bytes(img.constBits()); x0, y0, x1, y1 = w, h, -1, -1
    for y in range(h):
        row = raw[y * bpl:y * bpl + w * 4]; xs = [x for x in range(w) if row[x * 4 + 3] > 12]
        if xs: y0 = min(y0, y); y1 = max(y1, y); x0 = min(x0, xs[0]); x1 = max(x1, xs[-1])
    if x1 >= 0 and (x1 - x0 + 1 < w or y1 - y0 + 1 < h): img = img.copy(x0, y0, x1 - x0 + 1, y1 - y0 + 1)
    return QPixmap.fromImage(img.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation))
def _win_exe_image(path, size=256):
    """largest icon of an exe through Windows (PrivateExtractIconsW + GDI), as QImage; None elsewhere / on failure"""
    if os.name != "nt": return None
    import ctypes
    from ctypes import wintypes as wt
    u32 = ctypes.windll.user32; g32 = ctypes.windll.gdi32; hic = wt.HICON(); V = ctypes.c_void_p
    u32.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wt.HICON), ctypes.POINTER(wt.UINT), wt.UINT, wt.UINT]
    u32.DrawIconEx.argtypes = [V, ctypes.c_int, ctypes.c_int, V, ctypes.c_int, ctypes.c_int, wt.UINT, V, wt.UINT]; u32.DestroyIcon.argtypes = [V]
    g32.CreateCompatibleDC.argtypes = [V]; g32.CreateCompatibleDC.restype = V; g32.SelectObject.argtypes = [V, V]; g32.SelectObject.restype = V
    g32.DeleteObject.argtypes = [V]; g32.DeleteDC.argtypes = [V]
    g32.CreateDIBSection.argtypes = [V, V, wt.UINT, ctypes.POINTER(V), V, wt.DWORD]; g32.CreateDIBSection.restype = V
    for sz in (size, 128, 64, 48, 32):
        iid = wt.UINT(); n = u32.PrivateExtractIconsW(path, 0, sz, sz, ctypes.byref(hic), ctypes.byref(iid), 1, 0)
        if n and n != 0xFFFFFFFF and hic.value: break
        hic = wt.HICON()
    else: return None
    class BIH(ctypes.Structure): _fields_ = [("s", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("pl", wt.WORD), ("bc", wt.WORD), ("c", wt.DWORD), ("si", wt.DWORD), ("x", wt.LONG), ("y", wt.LONG), ("u", wt.DWORD), ("i", wt.DWORD)]
    try:
        dc = g32.CreateCompatibleDC(None); bi = BIH(ctypes.sizeof(BIH), sz, -sz, 1, 32, 0, 0, 0, 0, 0, 0); bits = ctypes.c_void_p()
        bm = g32.CreateDIBSection(dc, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0); old = g32.SelectObject(dc, bm); nb = sz * sz * 4; res_ = []
        for fill in (0x00, 0xFF):
            ctypes.memset(bits.value, fill, nb)
            u32.DrawIconEx(dc, 0, 0, hic.value, sz, sz, 0, None, 3); res_.append(ctypes.string_at(bits.value, nb))
        g32.SelectObject(dc, old); g32.DeleteObject(bm); g32.DeleteDC(dc)
    finally: u32.DestroyIcon(hic.value)
    blk, wht = res_; out = bytearray(nb)
    for i in range(0, nb, 4):                                           # colour on black / on white -> alpha
        a = max(0, min(255, 255 - max(wht[i] - blk[i], wht[i + 1] - blk[i + 1], wht[i + 2] - blk[i + 2])))
        if a: out[i] = min(255, blk[i] * 255 // a); out[i + 1] = min(255, blk[i + 1] * 255 // a); out[i + 2] = min(255, blk[i + 2] * 255 // a)
        out[i + 3] = a
    return QImage(bytes(out), sz, sz, sz * 4, QImage.Format_ARGB32).copy()
def game_pixmap(g, px=64):
    """custom icon -> the game exe's own icon (largest size, cropped and enlarged to fit) -> None"""
    try:
        gp = g["paths"][g["selected"]] if g["paths"] and 0 <= g["selected"] < len(g["paths"]) else None
        ex = store.game_exe_of(gp) if gp else None
        src = g.get("icon") if g.get("icon") and os.path.isfile(g["icon"]) else (ex if ex and os.path.isfile(ex) else (gp if gp and os.path.isfile(gp) else None))
        if not src: return None
        key = (src, os.path.getmtime(src), px)
        if key in _icache: return _icache[key]
        img = None
        if src == g.get("icon"):
            pm = QIcon(src).pixmap(256, 256); img = pm.toImage() if not pm.isNull() else None
        else:
            try: img = _win_exe_image(src)
            except Exception: store.log_exception("exe icon"); img = None
            if img is None:
                ic = QFileIconProvider().icon(QFileInfo(src)); szs = ic.availableSizes(); best = max(szs, key=lambda s: s.width()) if szs else None
                img = ic.pixmap(best if best else QSize(64, 64)).toImage() if not ic.isNull() else None
        out = _fit_pixmap(img, px) if img is not None else None
        _icache[key] = out; return out
    except Exception: store.log_exception("game icon"); return None

# ---------------------------------------------------------------- mod card
class ModCard(Panel):
    """mode: list (big card) | compact (one row) | grid (small card for 2-3 columns)"""
    def __init__(self, app, mod, mode="list"):
        super().__init__(corners=True, radius=6, tex_name="card_frame", caps=(22, 22, 22, 22)); self.app = app; self.mod = mod; self.mode = mode
        big = mode == "list"; tp, sp, bp = (25, 16, 17) if big else ((20, 14, 14) if mode == "grid" else (19, 13, 14)); bh = 42 if big else 34
        self.setMinimumHeight({"list": 150, "grid": 150, "compact": 84}[mode])
        self.title = lab(mod.name.upper(), tp, "text", QFont.Bold, 0.8 if big else 0.4)
        sub = "v%s • %s by %s" % (mod.version, mod.description, mod.author) if getattr(mod, "description", None) else "v%s by %s" % (mod.version, mod.author)
        self.sub = lab(sub, sp, "sub"); self.sub.setWordWrap(mode != "compact"); self.sub.setToolTip(sub)
        if mode != "list": self.title.setToolTip(mod.name); self.title.setMinimumWidth(10); self.sub.setMinimumWidth(10); self.sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.tog = Toggle(); self.badges = QHBoxLayout(); self.badges.setSpacing(8)
        px, pd = (bp, 20) if big else (bp - 1, 12)
        self.bcfg = Btn("Config", "slate", "gear", font_px=px, pad=pd, height=bh); self.bedit = Btn("Edit", "slate", "pencil", font_px=px, pad=pd, height=bh); self.brem = Btn("Remove", "redtext", "trash", font_px=px, pad=pd, height=bh)
        if mode == "compact":
            h = QHBoxLayout(self); h.setContentsMargins(22, 10, 22, 10); h.setSpacing(12); h.addWidget(self.tog)
            col_ = QVBoxLayout(); col_.setSpacing(0); col_.addWidget(self.title); col_.addWidget(self.sub); h.addLayout(col_, 1); h.addLayout(self.badges)
            for b in (self.bcfg, self.bedit, self.brem): h.addWidget(b)
        else:
            v = QVBoxLayout(self); v.setContentsMargins(26 if big else 20, 18 if big else 14, 26 if big else 20, 18 if big else 14); v.setSpacing(4); v.addWidget(self.title); v.addWidget(self.sub); v.addSpacing(8 if big else 4)
            if big:
                row = QHBoxLayout(); row.setSpacing(14); v.addLayout(row); row.addWidget(self.tog)
                for b in (self.bcfg, self.bedit, self.brem): row.addWidget(b)
                row.addLayout(self.badges); row.addStretch()
            else:
                r1 = QHBoxLayout(); r1.setSpacing(10); r1.addWidget(self.tog); r1.addLayout(self.badges); r1.addStretch(); v.addLayout(r1)
                r2 = QHBoxLayout(); r2.setSpacing(8); v.addLayout(r2)
                for b in (self.bcfg, self.bedit, self.brem): r2.addWidget(b)
                r2.addStretch(); v.addStretch()
        self.tog.toggledUser.connect(lambda on: app.set_enabled(mod, on)); self.bcfg.clicked.connect(lambda: app.open_config(mod)); self.brem.clicked.connect(lambda: app.remove_one(mod)); self.bedit.clicked.connect(lambda: app.edit_mod(mod))
    def refresh(self, ver, enabled, state, hidden=False):
        m = self.mod; broken = isinstance(m, store.BrokenMod); small = self.mode != "list"
        while self.badges.count():
            w = self.badges.takeAt(0).widget()
            if w: w.setParent(None); w.deleteLater()
        compat = m.supports(ver); self.tog.setEnabled(compat and not broken); self.tog.setCheckedInstant(bool(enabled and compat))
        self.bcfg.setVisible(m.configurable and not broken); self.bedit.setVisible(not broken)
        if broken: self.badges.addWidget(Badge("Broken: " + getattr(m, "err", "")[:60], "red"))
        elif not compat: self.badges.addWidget(Badge("Not for " + ver, "dim"))
        elif enabled:
            st = state[0] if state else None
            if st in ("failed",): self.badges.addWidget(Badge("Error", "red"))
            elif st == "conflict": self.badges.addWidget(Badge("Conflict", "orange"))
            else: self.badges.addWidget(Badge("Active", "green"))
        else: self.badges.addWidget(Badge("Disabled", "dim"))
        if m.configurable and not broken and not small: self.badges.addWidget(Badge("Configurable", "grey"))
        if hidden: self.badges.addWidget(Badge("Hidden", "orange"))
        for c in m.categories[:(3 if not small else 1)]: self.badges.addWidget(Badge(c, "dim"))
        if state and state[0] in ("failed", "conflict") and state[1]: self.setToolTip(state[1])
        else: self.setToolTip("")

class GroupHeader(QWidget):
    clicked = Signal()
    def __init__(self, name, count, collapsed):
        super().__init__(); self.setFixedHeight(int(34 * theme.FS)); self.setCursor(Qt.PointingHandCursor); self.txt = "%s %s   (%d)" % ("▸" if collapsed else "▾", name.upper(), count)
    def mousePressEvent(self, e): self.clicked.emit()
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setFont(pick_font(SANS, 16, QFont.Bold, 0.8)); p.setPen(col("gold")); p.drawText(QRectF(4, 0, self.width() - 8, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.txt)
        w = QFontMetrics(p.font()).horizontalAdvance(self.txt) + 16; p.setPen(QPen(col("bronze", 0.6), 1)); p.drawLine(QPointF(w, self.height() / 2), QPointF(self.width() - 4, self.height() / 2))

# ---------------------------------------------------------------- dialogs
class ThemedDialog(QDialog):
    def __init__(self, parent, title, w=640, h=480):
        super().__init__(parent); self.setWindowFlag(Qt.FramelessWindowHint); self.resize(w, h); self.setModal(True)
        self.root = QVBoxLayout(self); self.root.setContentsMargins(8, 8, 8, 8); self.root.setSpacing(0)
        bar = QWidget(); bar.setFixedHeight(46); hb = QHBoxLayout(bar); hb.setContentsMargins(16, 0, 6, 0); hb.addWidget(lab(title, 18, "gold", QFont.Bold, 0.5, serif=True)); hb.addStretch()
        c = IconBtn("close", size=32, danger=True); c.clicked.connect(self.reject); hb.addWidget(c); self.root.addWidget(bar); self._bar = bar
        self.body = QVBoxLayout(); self.body.setContentsMargins(18, 8, 18, 16); self.root.addLayout(self.body, 1)
    def place(self):
        """centre over the main window, then keep the whole dialog (title bar + X button) inside the screen it is on"""
        par = self.parentWidget(); par = par.window() if par else None
        w, h = self.width(), self.height()
        if par is not None and par.isVisible() and not par.isMinimized(): c = par.frameGeometry().center()
        else: c = (QGuiApplication.primaryScreen().availableGeometry().center())
        scr = QGuiApplication.screenAt(c) or QGuiApplication.primaryScreen(); a = scr.availableGeometry()
        w = min(w, a.width()); h = min(h, a.height())
        if (w, h) != (self.width(), self.height()): self.resize(w, h)
        x = max(a.left(), min(c.x() - w // 2, a.right() - w + 1)); y = max(a.top(), min(c.y() - h // 2, a.bottom() - h + 1))
        self.move(x, y)
    def keep_inside(self):
        """pull the dialog back inside the usable screen area (never above the top edge, never under the task bar)"""
        scr = self.screen() or QGuiApplication.primaryScreen(); a = scr.availableGeometry(); g = self.frameGeometry()
        w = min(g.width(), a.width()); h = min(g.height(), a.height())
        if h < g.height() or w < g.width(): self.resize(max(200, self.width() - (g.width() - w)), max(120, self.height() - (g.height() - h))); g = self.frameGeometry()
        x = max(a.left(), min(g.x(), a.right() - g.width() + 1)); y = max(a.top(), min(g.y(), a.bottom() - g.height() + 1))
        if (x, y) != (g.x(), g.y()): self.move(self.x() + x - g.x(), self.y() + y - g.y())
    def showEvent(self, e):
        if not getattr(self, "_placed", False):
            self._placed = True; self.place()
            for ms in (30, 150, 500): QTimer.singleShot(ms, self.keep_inside)           # the window manager / late resizes may shift it after the first show
        super().showEvent(e)
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_placed", False): QTimer.singleShot(0, self.keep_inside)
    def paintEvent(self, e):
        p = QPainter(self); r = QRectF(self.rect()); g = QLinearGradient(r.topLeft(), r.bottomLeft()); g.setColorAt(0, col("bg1")); g.setColorAt(1, col("bg0")); p.fillRect(self.rect(), g)
        p.setPen(QPen(col("bronze"), 2)); p.drawRect(r.adjusted(1, 1, -1, -1)); p.setPen(QPen(col("bronze_hi", 0.3), 1)); p.drawLine(QPointF(8, 54), QPointF(r.right() - 8, 54))
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 56 and self.windowHandle(): self.windowHandle().startSystemMove()

class MsgDialog(ThemedDialog):
    def __init__(self, parent, title, text, buttons):
        super().__init__(parent, title, 500, 200); self.key = None
        t = lab(text, 15, "text"); t.setWordWrap(True); t.setTextInteractionFlags(Qt.TextSelectableByMouse); self.body.addWidget(t, 1); self.body.addSpacing(10)
        row = QHBoxLayout(); row.addStretch()
        for key, label, style in buttons:
            b = Btn(label, style, font_px=14, pad=26, height=40); b.clicked.connect(lambda _=False, k=key: self.done_with(k)); row.addWidget(b)
        self.body.addLayout(row); self.adjustSize(); self.setFixedSize(500, max(190, self.sizeHint().height()))
    def done_with(self, k): self.key = k; self.accept()

def ask(parent, title, text, yes="Yes", no="No", yes_style="green"):
    d = MsgDialog(parent, title, text, [("no", no, "slate"), ("yes", yes, yes_style)]); d.exec(); return d.key == "yes"
def info(parent, title, text): MsgDialog(parent, title, text, [("ok", "OK", "orange")]).exec()
warn = info

def sbtn(text, style="slate", icon=None, h=36, px=13, pad=12): return Btn(text, style, icon, font_px=px, pad=pad, height=h)

def vk_name(vk):
    vk = int(vk)
    if 0x70 <= vk <= 0x87: return "F%d" % (vk - 0x6F)
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A: return chr(vk)
    if 0x60 <= vk <= 0x69: return "Num %d" % (vk - 0x60)
    return {0x2D: "Insert", 0x2E: "Delete", 0x24: "Home", 0x23: "End", 0x21: "Page Up", 0x22: "Page Down", 0x13: "Pause", 0x91: "Scroll Lock", 0xC0: "~ (tilde)", 0x09: "Tab"}.get(vk, "Key 0x%02X" % vk)

def qt_to_vk(k):
    """fallback when Qt gives no native virtual-key code"""
    if Qt.Key_F1 <= k <= Qt.Key_F12: return 0x70 + (k - Qt.Key_F1)
    if Qt.Key_0 <= k <= Qt.Key_9 or Qt.Key_A <= k <= Qt.Key_Z: return int(k)
    return {Qt.Key_Insert: 0x2D, Qt.Key_Delete: 0x2E, Qt.Key_Home: 0x24, Qt.Key_End: 0x23, Qt.Key_PageUp: 0x21, Qt.Key_PageDown: 0x22, Qt.Key_Pause: 0x13, Qt.Key_ScrollLock: 0x91, Qt.Key_Tab: 0x09}.get(k, 0)

class SettingsDialog(ThemedDialog):
    def __init__(self, app):
        super().__init__(app, "Settings", 900, 700); self.app = app; self.s = app.settings; self._fill = False; self.display_changed = False
        real = self.body; page = QWidget(); self.body = QVBoxLayout(page); self.body.setContentsMargins(0, 0, 0, 0)
        intro = lab("Each game instance has its own executables, its own mods folder (mods\\<game>\\) and its own enabled mods. Add a game for every version / server client you use; a mod only loads into the game version it was made for.", 14, "sub", parent=self); intro.setWordWrap(True); self.body.addWidget(intro)
        row = QHBoxLayout(); self.body.addLayout(row, 1); self.body.setSpacing(10)
        left = QVBoxLayout(); row.addLayout(left); self.glist = QListWidget(); self.glist.setFixedWidth(220); left.addWidget(self.glist, 1)
        lb = QHBoxLayout(); lb.setSpacing(6); self.bnew = sbtn("Add game", "green", None, h=34, px=12, pad=6); self.bdel = sbtn("Delete", "redtext", None, h=34, px=12, pad=6)
        for b in (self.bnew, self.bdel): b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); b.setMinimumWidth(0); b.setMaximumWidth(107); lb.addWidget(b)
        left.addLayout(lb)
        right = QVBoxLayout(); right.setSpacing(8); row.addLayout(right, 1)
        g = QGridLayout(); g.setHorizontalSpacing(10); g.setVerticalSpacing(8); right.addLayout(g)
        self.ename = QLineEdit(); self.ever = QComboBox(); self.ever.setEditable(True); self.ever.addItems([k for k, _, _ in store.DEFAULT_GAMES]); self.ever.setToolTip("Game version key: must match a target key in the mod packages (F5, G5, ZZ, Z or any new one)")
        self.emod = QLineEdit(); self.emod.setPlaceholderText("optional - auto: mhfo.dll / mhfo-hd.dll"); self.efold = lab("", 13, "muted"); self.efold.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for i, (t, w) in enumerate((("Name", self.ename), ("Version key", self.ever), ("Game DLL", self.emod))): g.addWidget(lab(t, 14, "text"), i, 0); g.addWidget(w, i, 1)
        g.addWidget(lab("Mods folder", 14, "text"), 3, 0); fr = QHBoxLayout(); fr.addWidget(self.efold, 1); self.bfolder = sbtn("Open", "slate", "folder", h=30, px=12, pad=10); fr.addWidget(self.bfolder); g.addLayout(fr, 3, 1); g.setColumnStretch(1, 1)
        g.addWidget(lab("Icon", 14, "text"), 4, 0); ir = QHBoxLayout(); self.iconlab = lab("game exe icon", 13, "muted"); ir.addWidget(self.iconlab, 1); self.bicon = sbtn("Choose...", h=30, px=12, pad=10); self.biconr = sbtn("Reset", "slate", h=30, px=12, pad=10); ir.addWidget(self.bicon); ir.addWidget(self.biconr); g.addLayout(ir, 4, 1)
        self.vl = lab("Executables", 16, "text", QFont.DemiBold); right.addWidget(self.vl); er = QHBoxLayout(); er.setSpacing(10); right.addLayout(er, 1)
        self.paths = QListWidget(); er.addWidget(self.paths, 1)
        br = QVBoxLayout(); br.setSpacing(8); er.addLayout(br)
        self.badd = sbtn("Add exe...", "green", "plus"); self.brem = sbtn("Remove", "redtext", "trash"); self.bdef = sbtn("Set as active", "slate")
        for b in (self.badd, self.brem, self.bdef): b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed); b.setFixedWidth(150); br.addWidget(b)
        br.addStretch()
        self.auto = QCheckBox("Attach automatically when the game is running"); self.auto.setChecked(self.s.get("auto_attach", True)); self.body.addWidget(self.auto)
        self.autoadd = QCheckBox("Detect the game when it starts and add its executable automatically"); self.autoadd.setChecked(bool(self.s.get("auto_add", True))); self.body.addWidget(self.autoadd)
        self.autoadd.toggled.connect(lambda on: (self.s.__setitem__("auto_add", on), store.save_settings(self.s)))
        self.tray = QCheckBox("Minimize to the system tray instead of the taskbar"); self.tray.setChecked(bool(self.s.get("tray", False))); self.body.addWidget(self.tray)
        self.tray.toggled.connect(self.traychg)
        self.stalk = QCheckBox("Stalk the game window  (starts hidden in the tray with the game, closes when the game closes)"); self.stalk.setChecked(bool(self.s.get("stalk", False))); self.body.addWidget(self.stalk)
        self.stalk.setToolTip("Puts a small dinput8.dll in the game folder. When the game starts it starts the Mod Manager hidden in the tray (the overlay works); when the game closes the manager closes.\nNothing runs in the background when the game is not started. Unticking removes the file."); self.stalk.toggled.connect(self.stalkchg)
        if os.name == "nt" and not winproc.is_wine():
            self.adm = QCheckBox("Always run as administrator  (only needed if your game is started as administrator)"); self.adm.setChecked(bool(self.s.get("run_as_admin", False))); self.body.addWidget(self.adm)
            self.adm.toggled.connect(lambda on: (self.s.__setitem__("run_as_admin", on), store.save_settings(self.s), info(self, "Administrator", "Takes effect the next time the Mod Manager starts.")))
        bot = QHBoxLayout(); self.body.addLayout(bot)
        b1 = sbtn("Open mods folder"); b2 = sbtn("Detach loader from game"); b3 = sbtn("Open core log")
        b1.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(store.MODS_DIR))); b2.clicked.connect(app.detach_core)
        b3.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(store.RUN_DIR, "core.log"))))
        for b in (b1, b2, b3): bot.addWidget(b)
        if os.name == "nt":
            b4 = sbtn("Create desktop shortcut"); b4.setToolTip("A desktop shortcut that starts the game with your mods, keeps the manager hidden in the tray and closes it when the game closes"); b4.clicked.connect(self.make_shortcut); bot.addWidget(b4)
        bot.addStretch()
        self.badd.clicked.connect(self.add); self.brem.clicked.connect(self.rem); self.bdef.clicked.connect(self.setdef); self.bnew.clicked.connect(self.new_game); self.bdel.clicked.connect(self.del_game)
        self.auto.toggled.connect(self.autochg); self.bfolder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(store.game_mods_dir(self.cur()))))
        self.bicon.clicked.connect(self.pick_icon); self.biconr.clicked.connect(lambda: self.setfield("icon", ""))
        self.ename.editingFinished.connect(self.name_done); self.ever.lineEdit().editingFinished.connect(self.ver_done); self.emod.editingFinished.connect(lambda: self.setfield("module", self.emod.text().strip().lower()))
        self.glist.currentRowChanged.connect(self.fill); self.reload_list(self.s["current"])
        self.body = real; tabs = QHBoxLayout(); tabs.setSpacing(8); self.tab_btns = [sbtn("Games", "orange", h=38, px=14, pad=22), sbtn("Display", "slate", h=38, px=14, pad=22), sbtn("Overlay", "slate", h=38, px=14, pad=22), sbtn("Logs", "slate", h=38, px=14, pad=22)]
        for i, b in enumerate(self.tab_btns): b.clicked.connect(lambda _=False, i=i: self.show_tab(i)); tabs.addWidget(b)
        tabs.addStretch(); self.body.addLayout(tabs); self.stack = QStackedWidget(); self.stack.addWidget(page); self.stack.addWidget(self.build_display()); self.stack.addWidget(self.build_overlay()); self.stack.addWidget(self.build_logs()); self.body.addWidget(self.stack, 1)
    def show_tab(self, i):
        self.stack.setCurrentIndex(i)
        for j, b in enumerate(self.tab_btns): b.style_name = "orange" if j == i else "slate"; b.update()
    def build_display(self):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 6, 0, 0); v.setSpacing(12); s = self.s
        t = lab("Appearance of the manager. Theme, font, text size and layout apply when you press Apply; UI scale needs a restart.", 14, "sub"); t.setWordWrap(True); v.addWidget(t)
        g = QGridLayout(); g.setHorizontalSpacing(14); g.setVerticalSpacing(12); g.setColumnStretch(1, 1); v.addLayout(g)
        self.d_theme = QComboBox(); [self.d_theme.addItem(n, k) for n, k in (("Dark - textured (default)", "tex"), ("Dark - flat", "flat"), ("Light", "light"))]; self.d_theme.setCurrentIndex(max(0, self.d_theme.findData(s.get("theme", "tex"))))
        self.d_font = QFontComboBox(); self.d_font.setEditable(False); self.d_fdef = QCheckBox("Default font"); self.d_fdef.setChecked(not s.get("font")); self.d_font.setEnabled(bool(s.get("font")))
        if s.get("font"): self.d_font.setCurrentFont(QFont(s["font"]))
        self.d_fdef.toggled.connect(lambda on: self.d_font.setEnabled(not on))
        fr = QHBoxLayout(); fr.addWidget(self.d_font, 1); fr.addWidget(self.d_fdef)
        self.d_fs = QComboBox(); [self.d_fs.addItem("%d%%" % p, p) for p in (80, 90, 100, 110, 120, 135, 150)]; self.d_fs.setCurrentIndex(max(0, self.d_fs.findData(int(s.get("font_scale", 100)))))
        self.d_ui = QComboBox(); [self.d_ui.addItem("%d%%" % p, p) for p in (75, 90, 100, 110, 125, 150, 175, 200)]; self.d_ui.setCurrentIndex(max(0, self.d_ui.findData(int(s.get("ui_scale", 100)))))
        self.d_layout = QComboBox(); [self.d_layout.addItem(n, k) for n, k in (("List (large cards)", "list"), ("Compact list", "compact"), ("Grid - 2 columns", "grid2"), ("Grid - 3 columns", "grid3"))]; self.d_layout.setCurrentIndex(max(0, self.d_layout.findData(s.get("layout", "list"))))
        self.d_size = QComboBox(); [self.d_size.addItem(n, k) for n, k in START_SIZES]; self.d_size.setCurrentIndex(max(0, self.d_size.findData(s.get("start_size", "1280x720"))))
        for i, (n, wd) in enumerate((("Theme", self.d_theme), ("Font", fr), ("Text size", self.d_fs), ("UI scale (restart)", self.d_ui), ("Mod list layout", self.d_layout), ("Window size at startup", self.d_size))):
            g.addWidget(lab(n, 15, "text"), i, 0)
            if isinstance(wd, QHBoxLayout): g.addLayout(wd, i, 1)
            else: g.addWidget(wd, i, 1)
        v.addStretch(); bt = QHBoxLayout(); rs = sbtn("Reset to defaults", h=38, px=14, pad=20); ap = Btn("Apply", "green", font_px=14, pad=28, height=38); rs.clicked.connect(self.reset_display); ap.clicked.connect(self.apply_display); bt.addWidget(rs); bt.addStretch(); bt.addWidget(ap); v.addLayout(bt)
        return w
    def build_overlay(self):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 6, 0, 0); v.setSpacing(12); o = self.s["overlay"]; self._capturing = False
        t = lab("Overlay: press the key while the game is in front to open a small panel on top of the game window with your mods. Switch them on/off and change their options without leaving the game; press the key again (or the X) to close it. "
                "Drag its title bar to move it, drag its edges or corners to resize it. The game must run windowed or borderless (a game in exclusive fullscreen hides every other window).", 14, "sub", parent=self); t.setWordWrap(True); v.addWidget(t)
        self.o_on = QCheckBox("Enable the overlay"); self.o_on.setChecked(bool(o["enabled"])); v.addWidget(self.o_on)
        g = QGridLayout(); g.setHorizontalSpacing(14); g.setVerticalSpacing(10); g.setColumnStretch(2, 1); v.addLayout(g)
        self.o_key = sbtn(vk_name(o["vk"]), "slate", h=34, px=13, pad=14); self.o_key.setFixedWidth(200); kr = QHBoxLayout(); kr.addWidget(self.o_key); khint = lab("click, then press the key you want  (Esc cancels)", 13, "muted"); kr.addWidget(khint, 1)
        def spin(lo, hi, val, suf=""):
            b = QSpinBox(); b.setRange(lo, hi); b.setValue(int(val)); b.setSuffix(suf); b.setFixedWidth(130); return b
        self.o_x = spin(-8000, 8000, o["x"], " px"); self.o_y = spin(-8000, 8000, o["y"], " px"); self.o_w = spin(300, 8000, o["w"], " px"); self.o_h = spin(180, 8000, o["h"], " px")
        self.o_op = spin(20, 100, o["opacity"], " %"); self.o_sc = spin(70, 250, o["scale"], " %")
        rows = (("Toggle key", kr), ("Position X (from the game window's left)", self.o_x), ("Position Y (from its top)", self.o_y), ("Width", self.o_w), ("Height", self.o_h), ("Opacity", self.o_op), ("Text size", self.o_sc))
        for i, (n, wd) in enumerate(rows):
            g.addWidget(lab(n, 15, "text"), i, 0)
            if isinstance(wd, QHBoxLayout): g.addLayout(wd, i, 1, 1, 2)
            else: g.addWidget(wd, i, 1)
        br = QHBoxLayout(); rs = sbtn("Reset position and size", h=36, px=13, pad=16); tst = sbtn("Show / hide the overlay now", "green", h=36, px=13, pad=16); br.addWidget(tst); br.addWidget(rs); br.addStretch(); v.addLayout(br)
        note = lab("Position and size are relative to the game window, so the panel stays in place when you move the game. The values here follow when you move or resize the panel by dragging. "
                   "The overlay is part of the Mod Manager (nothing is injected into the game for it), so the Mod Manager has to stay open. Under Wine/Proton run the manager in the same prefix as the game.", 13, "muted", parent=self); note.setWordWrap(True); v.addWidget(note); v.addStretch()
        self.o_on.toggled.connect(lambda *_: self.ov_apply())
        for b in (self.o_op, self.o_sc): b.editingFinished.connect(self.ov_apply)
        for k, b in (("x", self.o_x), ("y", self.o_y), ("w", self.o_w), ("h", self.o_h)):      # written only when changed by hand, so an old value in a box never replaces a dragged position
            b.setKeyboardTracking(False); b.valueChanged.connect(lambda v, k=k: (self.s["overlay"].__setitem__(k, v), self.ov_apply()))
        self.o_key.clicked.connect(self.ov_capture); rs.clicked.connect(self.ov_reset); tst.clicked.connect(self.ov_test)
        self.ov_timer = QTimer(self); self.ov_timer.timeout.connect(self.ov_sync); self.ov_timer.start(700)
        return w
    def ov_sync(self):
        """position/size changed by dragging the panel -> show it here (unless the user is typing in a field)"""
        o = self.s["overlay"]
        for b, k in ((self.o_x, "x"), (self.o_y, "y"), (self.o_w, "w"), (self.o_h, "h")):
            if not b.hasFocus() and b.value() != int(o[k]): b.blockSignals(True); b.setValue(int(o[k])); b.blockSignals(False)
    def ov_apply(self):
        o = self.s["overlay"]; o["enabled"] = self.o_on.isChecked()
        for k, b in (("opacity", self.o_op), ("scale", self.o_sc)): o[k] = b.value()
        store.save_settings(self.s); self.app.overlay.apply_look()
        if self.app.overlay.isVisible(): self.app.overlay._user_moved = False; self.app.overlay.setGeometry(self.app.overlay.clamp_to_screen(self.app.overlay.rect_from_cfg(self.app.overlay._origin)))
    def ov_reset(self):
        d = store.OVERLAY_DEFAULTS
        for k in ("x", "y", "w", "h"): self.s["overlay"][k] = d[k]
        self.ov_sync(); self.ov_apply()
    def ov_test(self):
        self.o_on.setChecked(True); self.ov_apply(); self.app.overlay.toggle()
    def ov_capture(self):
        self._capturing = True; self.app._capturing_key = True; self.o_key.setText("Press a key..."); self.grabKeyboard()
    def keyPressEvent(self, e):
        if getattr(self, "_capturing", False):
            if e.key() in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta): return
            self._capturing = False; self.app._capturing_key = False; self.releaseKeyboard()
            if e.key() != Qt.Key_Escape:
                vk = e.nativeVirtualKey() or qt_to_vk(e.key())
                if 0 < vk < 255 and vk not in (0x1B, 0x01, 0x02): self.s["overlay"]["vk"] = int(vk); store.save_settings(self.s)
            self.o_key.setText(vk_name(self.s["overlay"]["vk"])); return
        super().keyPressEvent(e)
    def build_logs(self):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 6, 0, 0); v.setSpacing(8); s = self.s
        self.c_adv = QCheckBox("Advanced log  (detailed: every patch / hook, timings, thread ids, loaded modules, full crash report)"); self.c_adv.setChecked(bool(s.get("adv_log")))
        self.c_dump = QCheckBox("Write a crash dump (.dmp) when a mod or the loader crashes inside the game"); self.c_dump.setChecked(bool(s.get("crash_dump", True)))
        v.addWidget(self.c_adv); v.addWidget(self.c_dump)
        t = lab("Turn Advanced log on BEFORE starting the game, reproduce the crash, then press \"Export diagnostics\" and send me the zip. It is applied live (also to a running game).", 13, "sub"); t.setWordWrap(True); v.addWidget(t)
        self.c_adv.toggled.connect(self.log_opts); self.c_dump.toggled.connect(self.log_opts)
        top = QHBoxLayout(); top.setSpacing(8); v.addLayout(top)
        self.l_src = QComboBox(); [self.l_src.addItem(n, f) for n, f in (("Core log (inside the game)", "core.log"), ("Manager log", "manager.log"), ("Core log - previous", "core.old.log"), ("Manager log - previous", "manager.old.log"))]
        self.l_filter = QLineEdit(); self.l_filter.setPlaceholderText("filter (text or mod id)..."); self.l_warn = QCheckBox("Only problems"); self.l_follow = QCheckBox("Follow"); self.l_follow.setChecked(True)
        top.addWidget(self.l_src); top.addWidget(self.l_filter, 1); top.addWidget(self.l_warn); top.addWidget(self.l_follow)
        self.l_view = QPlainTextEdit(); self.l_view.setReadOnly(True); self.l_view.setLineWrapMode(QPlainTextEdit.NoWrap); self.l_view.setMaximumBlockCount(6000)
        f = QFont("Consolas"); f.setStyleHint(QFont.Monospace); f.setPixelSize(int(12 * theme.FS)); self.l_view.setFont(f); v.addWidget(self.l_view, 1)
        bt = QHBoxLayout(); v.addLayout(bt)
        b1 = sbtn("Open file", "slate", "folder", h=34, px=12); b2 = sbtn("Open folder", h=34, px=12); b3 = sbtn("Clear this log", h=34, px=12); b4 = sbtn("Copy", h=34, px=12); b5 = Btn("Export diagnostics...", "orange", font_px=13, pad=16, height=36)
        b1.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.l_path()))); b2.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(store.RUN_DIR)))
        b3.clicked.connect(self.log_clear); b4.clicked.connect(lambda: QApplication.clipboard().setText(self.l_view.toPlainText())); b5.clicked.connect(self.log_export)
        for b in (b1, b2, b3, b4): bt.addWidget(b)
        bt.addStretch(); bt.addWidget(b5)
        self._lsig = None; self.l_timer = QTimer(self); self.l_timer.timeout.connect(self.log_refresh); self.l_timer.start(800)
        for sg in (self.l_src.currentIndexChanged, self.l_filter.textChanged, self.l_warn.toggled): sg.connect(lambda *_: self.log_refresh(True))
        return w
    def l_path(self): return os.path.join(store.RUN_DIR, self.l_src.currentData())
    def log_opts(self, *_):
        self.s["adv_log"] = self.c_adv.isChecked(); self.s["crash_dump"] = self.c_dump.isChecked(); store.set_adv(self.s["adv_log"]); store.save_settings(self.s)
        store.mlog("advanced log %s, crash dump %s" % ("ON" if self.s["adv_log"] else "OFF", "ON" if self.s["crash_dump"] else "OFF"), force=True); self.app.refresh()
    def log_refresh(self, force=False):
        if self.stack.currentIndex() != 2: return
        p = self.l_path()
        try: st = os.stat(p); sig = (p, st.st_size, st.st_mtime, self.l_filter.text(), self.l_warn.isChecked())
        except OSError: sig = (p, None, None, "", False)
        if sig == self._lsig and not force: return
        self._lsig = sig
        if sig[1] is None: self.l_view.setPlainText("(no such log yet: %s)" % p); return
        with open(p, "rb") as f:
            f.seek(max(0, st.st_size - 400 * 1024)); txt = f.read().decode("utf-8", "replace")
        lines = txt.splitlines(); fl = self.l_filter.text().strip().lower()
        if fl: lines = [l for l in lines if fl in l.lower()]
        if self.l_warn.isChecked(): lines = [l for l in lines if any(k in l.lower() for k in ("fail", "error", "conflict", "crash", "exception", "unhandled", "differ", "invalid", "warn", "cannot", "!!!!", "===="))]
        bar = self.l_view.verticalScrollBar(); keep = bar.value()
        self.l_view.setPlainText("\n".join(lines[-4000:]))
        bar.setValue(bar.maximum() if self.l_follow.isChecked() else keep)
    def log_clear(self):
        if ask(self, "Clear log", "Empty %s?" % os.path.basename(self.l_path()), "Clear", "Cancel", "red"):
            try: open(self.l_path(), "w").close()
            except OSError as e: info(self, "Clear log", "Could not clear the file (the game keeps it open?):\n%s" % e)
            self.log_refresh(True)
    def log_export(self):
        name = "MHFModManager_diag_%s.zip" % time.strftime("%Y%m%d_%H%M%S"); f, _ = QFileDialog.getSaveFileName(self, "Export diagnostics", os.path.join(os.path.expanduser("~"), "Desktop", name), "Zip (*.zip)")
        if not f: return
        try: store.export_diag(f, self.s); info(self, "Export diagnostics", "Saved:\n%s\n\nIt contains the logs, the mod list with file hashes, your settings and the latest crash dump." % f)
        except Exception as e: store.log_exception("export_diag"); info(self, "Export diagnostics", "Failed: %s" % e)
    def reset_display(self):
        d = store.default_settings()
        for k in ("theme", "font", "font_scale", "ui_scale", "layout", "start_size"): self.s[k] = d[k]
        self.display_changed = True; store.save_settings(self.s); self.accept()
    def apply_display(self):
        s = self.s; old_ui = int(s.get("ui_scale", 100))
        s["theme"] = self.d_theme.currentData(); s["font"] = "" if self.d_fdef.isChecked() else self.d_font.currentFont().family(); s["font_scale"] = self.d_fs.currentData()
        s["ui_scale"] = self.d_ui.currentData(); s["layout"] = self.d_layout.currentData(); s["start_size"] = self.d_size.currentData()
        store.save_settings(s); self.display_changed = True; self.restart = (old_ui != s["ui_scale"]); self.accept()
    def cur(self): return self.s["games"][max(0, self.glist.currentRow())]
    def reload_list(self, select=None):
        self._fill = True; self.glist.clear()
        for g in self.s["games"]: self.glist.addItem(g["name"] + ("   ●" if g["id"] == self.s["current"] else ""))
        idx = next((i for i, g in enumerate(self.s["games"]) if g["id"] == select), 0); self._fill = False; self.glist.setCurrentRow(idx); self.fill()
    def fill(self, *_):
        if self._fill or not self.s["games"]: return
        g = self.cur(); self._fill = True
        self.ename.setText(g["name"]); self.ever.setEditText(g["version"]); self.emod.setText(g.get("module", "")); self.efold.setText("mods\\" + g["folder"]); self.iconlab.setText(os.path.basename(g.get("icon", "")) or "game exe icon")
        self.vl.setText("%s executables" % g["name"]); self.paths.clear(); self.bdel.setEnabled(len(self.s["games"]) > 1)
        for i, p in enumerate(g["paths"]): self.paths.addItem(("★ " if i == g["selected"] else "    ") + p)
        self._fill = False
    def commit(self, relist=False):
        store.save_settings(self.s)
        if relist: self.reload_list(self.cur()["id"])
        else: self.fill()
        self.app.games_changed()
    def setfield(self, k, v):
        if self._fill: return
        self.cur()[k] = v; self.commit()
    def name_done(self):
        if self._fill: return
        g = self.cur(); n = self.ename.text().strip()
        if n and n != g["name"]: store.rename_game_folder(self.s, g, n); self.commit(True)
    def ver_done(self):
        if self._fill: return
        g = self.cur(); v = self.ever.currentText().strip()
        if store.KEY_RE.fullmatch(v) and v != g["version"]: g["version"] = v; self.commit()
        else: self._fill = True; self.ever.setEditText(g["version"]); self._fill = False
    def new_game(self):
        g = store.new_game("New game", "F5"); g["folder"] = store.unique_folder(self.s, g["name"], g); self.s["games"].append(g); store.game_mods_dir(g); self.commit(True)
        self.glist.setCurrentRow(len(self.s["games"]) - 1); self.ename.setFocus(); self.ename.selectAll()
    def del_game(self):
        if len(self.s["games"]) < 2: return
        g = self.cur()
        if not ask(self, "Delete game", "Delete the game '%s' from the manager?" % g["name"], "Delete", "Cancel", "red"): return
        d = os.path.join(store.MODS_DIR, g["folder"]); wipe = False
        if os.path.isdir(d) and os.listdir(d): wipe = ask(self, "Delete game", "Also delete its mods folder with all installed mods?\n%s\n\n(Keep = the files stay on disk.)" % d, "Delete folder", "Keep files", "red")
        i = self.s["games"].index(g); self.s["games"].remove(g); self.s["enabled"].pop(g["id"], None)
        if wipe: store.shutil.rmtree(d, ignore_errors=True)
        if self.s["current"] == g["id"]: self.s["current"] = self.s["games"][0]["id"]
        nxt = self.s["games"][min(i, len(self.s["games"]) - 1)]["id"]
        store.save_settings(self.s); self.reload_list(nxt); self.app.games_changed()
    def pick_icon(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose an icon", "", "Images (*.png *.ico *.jpg *.bmp *.svg);;All files (*)")
        if f: self.setfield("icon", f)
    def add(self):
        f, _ = QFileDialog.getOpenFileName(self, "Select the game executable or a shortcut to it", "", "Game or shortcut (*.exe *.lnk);;Executables (*.exe);;Shortcuts (*.lnk);;All files (*)", options=QFileDialog.DontResolveSymlinks)
        if f:
            g = self.cur()
            if f not in g["paths"]: g["paths"].append(f)
            self.s["auto_ignored"] = [x for x in self.s.get("auto_ignored", []) if x != f.lower()]
            g["selected"] = g["paths"].index(f) if len(g["paths"]) == 1 else g["selected"]; self.commit()
    def rem(self):
        i = self.paths.currentRow(); g = self.cur()
        if 0 <= i < len(g["paths"]): self.s.setdefault("auto_ignored", []).append(g["paths"][i].lower()); g["paths"].pop(i); g["selected"] = min(g["selected"], max(0, len(g["paths"]) - 1)); self.commit()
    def setdef(self):
        i = self.paths.currentRow(); g = self.cur()
        if 0 <= i < len(g["paths"]): g["selected"] = i; self.commit()
    def stalkchg(self, on):
        self.s["stalk"] = on; store.save_settings(self.s); self.app.sync_tray()
        msgs = stalk.sync(self.s)
        if not stalk.game_dirs(self.s) and on: msgs.append("No game executable is set yet - the file is placed as soon as one is added.")
        extra = ("\n\nUnder Wine/Proton add  WINEDLLOVERRIDES=\"dinput8=n,b\"  to the game's launch options so the game loads it." if on and winproc.is_wine() else "")
        if msgs or (on and winproc.is_wine()): info(self, "Stalk the game window", "\n".join(msgs) + extra)
    def make_shortcut(self):
        try:
            import subprocess
            desk = os.path.join(os.path.expanduser("~"), "Desktop"); lnk = os.path.join(desk, "Monster Hunter Frontier (with mods).lnk")
            if res.FROZEN: target, args = sys.executable, "--launch"
            else:
                pw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe"); target = pw if os.path.isfile(pw) else sys.executable; args = '\"%s\" --launch' % os.path.abspath(sys.argv[0])
            gp = self.app.game_path(); icon = (gp if gp and gp.lower().endswith(".exe") else target) + ",0"
            ps = "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');$s.TargetPath='%s';$s.Arguments='%s';$s.WorkingDirectory='%s';$s.IconLocation='%s';$s.Save()" % tuple(x.replace("'", "''") for x in (lnk, target, args, store.ROOT, icon))
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, creationflags=0x08000000, timeout=30)
            if r.returncode == 0 and os.path.isfile(lnk): info(self, "Shortcut", "Created on your desktop:\n%s\n\nIt starts the game with your mods; with the options above it hides the manager and closes it with the game." % lnk)
            else: info(self, "Shortcut", "Could not create the shortcut:\n%s" % (r.stderr or r.stdout)[:400])
        except Exception as ex: info(self, "Shortcut", "Could not create the shortcut: %s" % ex)
    def autochg(self, on): self.s["auto_attach"] = on; store.save_settings(self.s)
    def traychg(self, on):
        self.s["tray"] = on; store.save_settings(self.s)
        if on and not QSystemTrayIcon.isSystemTrayAvailable(): info(self, "System tray", "No system tray was found on this desktop; the window will be minimized to the taskbar as usual.")

class CategoriesDialog(ThemedDialog):
    def __init__(self, app):
        super().__init__(app, "Categories", 520, 560); self.app = app; hid = {c.lower() for c in app.settings["hidden_categories"]}
        t = lab("Tick a category to show it in the launcher. Unticked categories (and every mod inside them) are hidden from the list - hidden mods that are enabled still load into the game.", 14, "sub"); t.setWordWrap(True); self.body.addWidget(t)
        self.lst = QListWidget(); self.body.addWidget(self.lst, 1); cnt = {}
        for m in app.mods:
            for c in m.categories: cnt[c] = cnt.get(c, 0) + 1
        for c in sorted(set(cnt) | set(app.settings["hidden_categories"]), key=str.lower):
            it = QListWidgetItem("%s   (%d)" % (c, cnt.get(c, 0))); it.setData(Qt.UserRole, c); it.setFlags(it.flags() | Qt.ItemIsUserCheckable); it.setCheckState(Qt.Unchecked if c.lower() in hid else Qt.Checked); self.lst.addItem(it)
        bt = QHBoxLayout(); a = sbtn("Show all"); b = sbtn("Hide all"); a.clicked.connect(lambda: self.setall(Qt.Checked)); b.clicked.connect(lambda: self.setall(Qt.Unchecked)); bt.addWidget(a); bt.addWidget(b); bt.addStretch()
        cn = sbtn("Cancel", h=38, px=14, pad=22); ok = Btn("Apply", "green", font_px=14, pad=24, height=38); cn.clicked.connect(self.reject); ok.clicked.connect(self.apply); bt.addWidget(cn); bt.addWidget(ok); self.body.addLayout(bt)
    def setall(self, st):
        for i in range(self.lst.count()): self.lst.item(i).setCheckState(st)
    def apply(self):
        self.app.settings["hidden_categories"] = [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count()) if self.lst.item(i).checkState() != Qt.Checked]
        store.save_settings(self.app.settings); self.accept()

class ModInfoDialog(ThemedDialog):
    """edit config.txt from inside the manager: [manager] info + every [mod] option"""
    def __init__(self, app, mod):
        super().__init__(app, "%s - Edit" % mod.name, 680, 700); self.app = app; self.mod = mod; self.fields = {}
        c = store.read_cfg_file(mod.cfg_path); mg = c["manager"] if c.has_section("manager") else {}
        g = QGridLayout(); g.setHorizontalSpacing(12); g.setVerticalSpacing(10); g.setColumnStretch(1, 1); self.body.addLayout(g)
        self.name = QLineEdit(mod.name); self.author = QLineEdit(mod.author); self.desc = QLineEdit(mod.description or ""); self.cats = QLineEdit(", ".join(mod.categories)); self.cats.setPlaceholderText("comma separated, e.g. Party, Display")
        allc = sorted({x for m in app.mods for x in m.categories}, key=str.lower); cp = QCompleter(allc, self); cp.setCaseSensitivity(Qt.CaseInsensitive); self.cats.setCompleter(cp)
        self.vis = QCheckBox("Show this mod in the launcher list"); self.vis.setChecked(mod.visible)
        for i, (t, w) in enumerate((("Mod name", self.name), ("Author", self.author), ("Description", self.desc), ("Categories", self.cats))): g.addWidget(lab(t, 15, "text"), i, 0); g.addWidget(w, i, 1)
        g.addWidget(self.vis, 4, 1)
        self.body.addSpacing(6); self.body.addWidget(lab("OPTIONS  ([mod] section of config.txt)", 14, "gold", QFont.DemiBold, 1.0))
        sc = QScrollArea(); sc.setWidgetResizable(True); inner = QWidget(); og = QGridLayout(inner); og.setVerticalSpacing(10); og.setColumnStretch(1, 1); self.body.addWidget(sc, 1)
        vals = store.load_cfg(mod); schema = {f["key"]: f for f in mod.schema}; keys = [f["key"] for f in mod.schema] + [k for k in vals if k not in schema]
        for i, key in enumerate(keys):
            f = schema.get(key, {}); t = f.get("type", "text" if key not in schema else "bool"); v = vals.get(key, f.get("default", "")); og.addWidget(lab(f.get("label", key), 15, "text"), i, 0)
            if key in schema and t == "bool": w = QCheckBox(); w.setChecked(str(v).strip().lower() not in ("0", "false", "no", "")); get = lambda w=w: int(w.isChecked())
            elif key in schema and t == "int": w = QSpinBox(); w.setRange(f.get("min", -2**31), f.get("max", 2**31 - 1)); w.setValue(int(v or 0)); get = lambda w=w: w.value()
            elif key in schema and t == "choice": w = QComboBox(); w.addItems([str(o) for o in f.get("options", [])]); w.setCurrentText(str(v)); get = lambda w=w: w.currentText()
            else: w = QLineEdit(str(v)); get = lambda w=w: w.text()
            if f.get("help"): w.setToolTip(f["help"])
            og.addWidget(w, i, 1); self.fields[key] = get
        if not keys: og.addWidget(lab("This mod has no options in its config.txt.", 14, "muted"), 0, 0, 1, 2)
        og.setRowStretch(len(keys) + 1, 1); sc.setWidget(inner)
        bt = QHBoxLayout(); self.body.addLayout(bt)
        bo = sbtn("Open config.txt", "slate", "folder"); br = sbtn("Reset to package defaults"); bo.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(mod.cfg_path))); br.clicked.connect(self.reset); bt.addWidget(bo); bt.addWidget(br); bt.addStretch()
        cn = sbtn("Cancel", h=38, px=14, pad=22); sv = Btn("Save", "green", font_px=14, pad=24, height=38); cn.clicked.connect(self.reject); sv.clicked.connect(self.save); bt.addWidget(cn); bt.addWidget(sv)
    def save(self):
        info = {"name": self.name.text().strip() or self.mod.meta.get("name", self.mod.id), "author": self.author.text().strip(), "description": self.desc.text().strip(), "visible": int(self.vis.isChecked()), "categories": ", ".join(store.split_cats(self.cats.text()))}
        store.save_cfg(self.mod, {k: g() for k, g in self.fields.items()}, info); self.app.bump(self.mod); self.app.reload(); self.accept()
    def reset(self):
        if not ask(self, "Reset", "Replace config.txt with the defaults from the mod package?"): return
        try: os.remove(self.mod.cfg_path)
        except OSError: pass
        store.ensure_cfg(self.mod); self.mod.reload_info(); self.app.bump(self.mod); self.app.reload(); self.accept()

class ConfigDialog(ThemedDialog):
    def __init__(self, app, mod):
        sz = mod.meta.get("ui_size") if getattr(mod, "ui", None) else None
        super().__init__(app, "%s - Config" % mod.name, (sz or [720, 760])[0] if mod.ui else 560, (sz or [720, 760])[1] if mod.ui else 520); self.app = app; self.mod = mod; self.fields = {}; self.custom = None
        if mod.ui:
            try:
                path = os.path.join(mod.dir, mod.ui); spec = importlib.util.spec_from_file_location("modui_" + mod.id, path); m = importlib.util.module_from_spec(spec)
                sys.path.insert(0, store.ROOT); sys.path.insert(0, mod.dir); spec.loader.exec_module(m)
                self.custom = m.create_widget(mod.dir, app.ver, self); self.body.addWidget(self.custom, 1)
            except Exception:
                self.body.addWidget(lab("Could not load the mod's config page:\n" + traceback.format_exc(limit=3), 12, "red_hi"))
        else:
            vals = store.load_cfg(mod); sc = QScrollArea(); sc.setWidgetResizable(True); inner = QWidget(); g = QGridLayout(inner); g.setVerticalSpacing(12); g.setColumnStretch(1, 1)
            for i, f in enumerate(mod.schema):
                t = f.get("type", "bool"); key = f["key"]; g.addWidget(lab(f.get("label", key), 15, "text"), i, 0)
                if t == "bool": w = QCheckBox(); w.setChecked(str(vals.get(key, f.get("default", 0))) not in ("0", "False", "false", "")); get = lambda w=w: int(w.isChecked())
                elif t == "int": w = QSpinBox(); w.setRange(f.get("min", 0), f.get("max", 9999)); w.setValue(int(vals.get(key, f.get("default", 0)))); get = lambda w=w: w.value()
                elif t == "choice": w = QComboBox(); w.addItems([str(o) for o in f.get("options", [])]); w.setCurrentText(str(vals.get(key, f.get("default", "")))); get = lambda w=w: w.currentText()
                else: w = QLineEdit(str(vals.get(key, f.get("default", "")))); get = lambda w=w: w.text()
                if f.get("help"): w.setToolTip(f["help"])
                g.addWidget(w, i, 1); self.fields[key] = get
            g.setRowStretch(len(mod.schema), 1); sc.setWidget(inner); self.body.addWidget(sc, 1)
            bt = QHBoxLayout(); bt.addStretch(); sv = Btn("Save", "green", font_px=14, pad=24, height=38); cn = Btn("Cancel", "slate", font_px=14, pad=24, height=38); sv.clicked.connect(self.save); cn.clicked.connect(self.reject); bt.addWidget(cn); bt.addWidget(sv); self.body.addLayout(bt)
    def save(self):
        store.save_cfg(self.mod, {k: g() for k, g in self.fields.items()}); self.app.bump(self.mod); self.accept()

# ---------------------------------------------------------------- main window
START_SIZES = [("1280 x 720 (default)", "1280x720"), ("1024 x 576", "1024x576"), ("1366 x 768", "1366x768"), ("1600 x 900", "1600x900"), ("1920 x 1080", "1920x1080"), ("Remember last size", "remember")]
def apply_display(s): theme.set_theme(s.get("theme", "tex"), s.get("font_scale", 100) / 100.0, s.get("font", ""))
def start_size(s):
    v = s.get("start_size", "1280x720")
    try: w, h = (int(s.get("win_w", 1280)), int(s.get("win_h", 720))) if v == "remember" else map(int, v.split("x"))
    except Exception: w, h = 1280, 720
    try:
        sc = QApplication.primaryScreen().availableGeometry(); w, h = min(w, sc.width()), min(h, sc.height())
    except Exception: pass
    return max(900, w), max(560, h)
def combo_qss():
    if theme.textured(): return "QComboBox{background:transparent;border:none;} QComboBox::drop-down{border:none;width:0px;} QComboBox::down-arrow{image:none;}"
    return "QComboBox{background:%s;border:2px solid %s;border-radius:5px;font-size:%dpx;padding-left:12px;color:%s;} QComboBox::down-arrow{image:none;}" % (C["panel0"], C["slate_hi"], int(17 * theme.FS), C["text"])

class ThemedCombo(QComboBox):
    """version dropdown drawn from the supplied art (falls back to normal painting)"""
    def paintEvent(self, e):
        if not theme.textured(): return super().paintEvent(e)
        p = QPainter(self); p.setRenderHint(QPainter.SmoothPixmapTransform); r = QRectF(self.rect()); draw3h(p, tex("dropdown"), r, 8, 40)
        p.setFont(pick_font(SANS, 17)); p.setPen(QColor("#e6edf1")); p.drawText(QRectF(14, 0, r.width() - 58, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.currentText())

class MainWindow(QWidget):
    def __init__(self, settings=None):
        super().__init__(); self.setWindowFlag(Qt.FramelessWindowHint); self.setAttribute(Qt.WA_TranslucentBackground, False); self.setAcceptDrops(True)
        self.settings = settings or store.load_settings(); apply_display(self.settings); self._ovr = False; self._rebuilding = False
        self.setWindowTitle("Monster Hunter Frontier - Mod Manager & Loader"); self.setMinimumSize(900, 560); self.setStyleSheet(make_qss()); self.resize(*start_size(self.settings))
        store.set_adv(self.settings.get("adv_log", False)); store.rotate_logs(); self._laststat = {}; self._tickerr = 0
        for l in store.system_report(self.settings): store.mlog("start: " + l)
        store.ensure_game_folders(self.settings)
        if os.name == "nt" and not winproc.is_wine() and winproc.is_admin() and not self.settings.get("perm_fixed"):      # one-time repair of folders made by an older build
            store.fix_permissions(); self.settings["perm_fixed"] = True; store.save_settings(self.settings)
        self.mods = []; self.cards = {}; self._cfgm = {}; self._hdrs = []; self.state = {"msg": "", "attached": False}; self.launch_until = 0; self._pid = None; self._last_attach = 0
        self._t_start = time.time(); self._bg_mode = False; self._hid_by_me = False; QApplication.instance().installEventFilter(self)
        if os.name != "nt":
            self._edge_timer = QTimer(self); self._edge_timer.timeout.connect(self.poll_edge); self._edge_timer.start(40)
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        self.bg = Backdrop(self); bl = QVBoxLayout(self.bg); bl.setContentsMargins(0, 0, 0, 0); bl.setSpacing(0); outer.addWidget(self.bg)
        self.titlebar = TitleBar(self, "MONSTER HUNTER FRONTIER - MOD MANAGER & LOADER"); bl.addWidget(self.titlebar)
        body = QVBoxLayout(); body.setContentsMargins(34, 14, 34, 12); body.setSpacing(10); bl.addLayout(body, 1)
        # search / category row
        rf = QHBoxLayout(); rf.setSpacing(12); body.addLayout(rf)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search mods by name, author or category..."); self.search.setClearButtonEnabled(True); self.search.setFixedHeight(44); self.search.setMinimumWidth(160); self.search.textChanged.connect(self.layout_cards); rf.addWidget(self.search, 1)
        self.catbox = QComboBox(); self.catbox.setFixedHeight(44); self.catbox.setMinimumWidth(200); self.catbox.currentIndexChanged.connect(self.layout_cards); rf.addWidget(self.catbox)
        self.chk_group = QCheckBox("Group by category"); self.chk_group.setChecked(self.settings.get("group", True)); self.chk_hidden = QCheckBox("Show hidden"); self.chk_hidden.setChecked(self.settings.get("show_hidden", False))
        self.chk_group.toggled.connect(self.filters_changed); self.chk_hidden.toggled.connect(self.filters_changed); rf.addWidget(self.chk_group); rf.addWidget(self.chk_hidden)
        self.bcats = Btn("Categories", "slate", "folder", font_px=14, pad=14, height=44); self.bcats.clicked.connect(self.open_categories); rf.addWidget(self.bcats); self.bset = Btn("Settings", "slate", "gear", font_px=17, pad=20, height=44); self.bset.clicked.connect(self.open_settings); rf.addWidget(self.bset)
        # toolbar
        r1 = QHBoxLayout(); r1.setSpacing(18); body.addLayout(r1)
        self.badd = Btn("Add Mod", "green", "plus", font_px=20, pad=26, height=54, spacing=0.4); self.brall = Btn("Remove All Mods", "red", "trash", font_px=20, pad=26, height=54, spacing=0.4)
        self.badd.clicked.connect(self.add_mod); self.brall.clicked.connect(self.remove_all); r1.addWidget(self.badd); r1.addWidget(self.brall); r1.addStretch()
        vb = QVBoxLayout(); vb.setSpacing(3); vb.addWidget(lab("GAME MOD VERSION", 15, "gold", QFont.DemiBold, 1.0))
        self.combo = ThemedCombo(); self.combo.setFixedSize(230, 44); self.combo.setStyleSheet(combo_qss())
        vb.addWidget(self.combo); self.chev = IconBtn("chev", self.combo, size=30); self.chev.move(196, 7); self.chev.setAttribute(Qt.WA_TransparentForMouseEvents, True); self.chev.setVisible(not theme.textured()); self.vlabel = lab("", 13, "muted"); self.vlabel.setMaximumWidth(260); vb.addWidget(self.vlabel); r1.addLayout(vb)
        sep = QFrame(); sep.setFixedWidth(1); sep.setFixedHeight(76); sep.setStyleSheet("background:%s;" % C["line"]); r1.addSpacing(8); r1.addWidget(sep); r1.addSpacing(8)
        sb = QVBoxLayout(); sb.setSpacing(6); self.pathlab = lab("", 17, "sub"); self.pathlab.setTextFormat(Qt.RichText); self.pathlab.setCursor(Qt.PointingHandCursor); self.pathlab.mousePressEvent = self.pick_path
        self.statlab = lab("", 17, "sub"); self.statlab.setTextFormat(Qt.RichText); sb.addWidget(self.pathlab); sb.addWidget(self.statlab); r1.addLayout(sb)
        # mod list frame
        self.listframe = Panel(corners=True, radius=4, fill=("inner", "inner"), tex_name="panel_frame", caps=(18, 18, 18, 18)); lf = QVBoxLayout(self.listframe); lf.setContentsMargins(16, 16, 16, 16)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.inner = QWidget(); self.il = QVBoxLayout(self.inner); self.il.setContentsMargins(12, 4, 12, 4); self.il.setSpacing(14); self.il.addStretch()
        self.scroll.setWidget(self.inner); lf.addWidget(self.scroll); body.addWidget(self.listframe, 1)
        self.empty = lab("No mods installed yet. Click \"Add Mod\" or drop a .zip / .7z / .rar mod package onto this window.", 17, "muted"); self.empty.setAlignment(Qt.AlignCenter); self.empty.setWordWrap(True)
        # launch row
        r2 = QHBoxLayout(); r2.addStretch(); self.blaunch = LaunchBtn("Launch Monster Hunter Frontier", "orange", font_px=24, pad=58, height=68, spacing=0.8); self.blaunch.clicked.connect(self.launch)
        self.bdetach = Btn("Detach from game", "slate", font_px=16, pad=24, height=68, spacing=0.6); self.bdetach.clicked.connect(self.toggle_attach); self.bdetach.setEnabled(False)
        self.bdetach.setToolTip("Removes the loader and all mods from the running game, so their files are no longer in use (you can delete or replace them). Press again to attach."); self.manual_off = False; self._game_running = False
        r2.insertWidget(0, self.bdetach); r2.addWidget(self.blaunch); body.addLayout(r2)
        # footer
        self.footer = QWidget(); self.footer.setFixedHeight(40); fl = QHBoxLayout(self.footer); fl.setContentsMargins(26, 0, 26, 0); self.footlab = lab("", 14, "sub"); fl.addWidget(self.footlab); fl.addStretch(); bl.addWidget(self.footer)
        self.footer.paintEvent = self._footer_paint
        self.overlay = OverlayWindow(self); self.sync_stalker(); self.fill_combo(); self.reload(); self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(1000)
    # system tray (Settings > "Minimize to the system tray")
    def tray_wanted(self): return bool(self.settings.get("tray", False)) and QSystemTrayIcon.isSystemTrayAvailable()
    def minimize_clicked(self):
        if self.tray_wanted(): self.to_tray()
        else: self.showMinimized()
    def ensure_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable(): return None
        if getattr(self, "_tray", None) is None:
            t = QSystemTrayIcon(self.windowIcon(), self); t.setToolTip("MHF Mod Manager"); m = QMenu()
            a2 = QAction("Quit", m); a2.triggered.connect(self.quit_all)
            m.addAction(a2); t.setContextMenu(m); t._menu = m; t._acts = (None, a2)
            t.activated.connect(lambda r: self.from_tray() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None); self._tray = t
        self._tray.setIcon(self.windowIcon()); self._tray.show(); return self._tray
    def sync_tray(self):
        """with 'Stalk the game window' on, the manager always has a tray icon; otherwise it only shows while the window is in the tray"""
        if self.settings.get("stalk"): self.ensure_tray()
        elif getattr(self, "_tray", None) is not None and self.isVisible(): self._tray.hide()
    def to_tray(self):
        if self.ensure_tray() is None: self.showMinimized(); return
        self.hide()
    def from_tray(self):
        self._hid_by_me = False; self._bg_mode = False                                      # the user took over: from now on the manager stays open until he quits it
        self.showNormal(); self.raise_(); self.activateWindow()
        if getattr(self, "_tray", None) is not None and not self.settings.get("stalk"): self._tray.hide()
    def show_main(self):
        self._bg_mode = False                                      # asked to show it (second start, tray): it is the user's now
        if self.isMinimized() or not self.isVisible(): self.from_tray()
        else: self.raise_(); self.activateWindow()
    def quit_all(self):
        """tray 'Quit': every Mod Manager process ends; the 'Stalk the game window' setting and its file stay, so the next game start brings the manager back"""
        self._quitting = True; store.mlog("quit from tray")
        if os.name == "nt" and not winproc.is_wine(): winproc.kill_other_managers()
        self.close(); QApplication.instance().quit()
    def changeEvent(self, e):
        if e.type() == QEvent.WindowStateChange and self.isMinimized() and self.tray_wanted() and not getattr(self, "_rebuilding", False): QTimer.singleShot(0, self.to_tray)
        super().changeEvent(e)
    def _footer_paint(self, e):
        p = QPainter(self.footer); p.fillRect(self.footer.rect(), QColor("#0c1923") if not theme.light() else col("bg0")); p.setPen(QPen(col("bronze"), 1.5)); p.drawLine(0, 1, self.footer.width(), 1)
    # window plumbing
    def toggle_max(self):
        if self.isMaximized(): self.showNormal()
        else: self.showMaximized()
    EDGE = 8; CORNER = 16
    def _edges(self, pos):
        m = self.EDGE; r = self.rect(); ed = Qt.Edges(); x, y, w, h = pos.x(), pos.y(), r.width(), r.height()
        if x < m: ed |= Qt.LeftEdge
        if x > w - m: ed |= Qt.RightEdge
        if y < m: ed |= Qt.TopEdge
        if y > h - m: ed |= Qt.BottomEdge
        c = self.CORNER                                         # generous corner zones
        if (x < c or x > w - c) and (y < c or y > h - c):
            ed = (Qt.LeftEdge if x < c else Qt.RightEdge) | (Qt.TopEdge if y < c else Qt.BottomEdge)
        return ed
    @staticmethod
    def _edge_shape(ed):
        if ed in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge): return Qt.SizeFDiagCursor
        if ed in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge): return Qt.SizeBDiagCursor
        if ed in (Qt.LeftEdge, Qt.RightEdge): return Qt.SizeHorCursor
        if ed in (Qt.TopEdge, Qt.BottomEdge): return Qt.SizeVerCursor
        return None
    def nativeEvent(self, eventType, message):
        """Windows: let the OS do the border hit-testing -> real resize cursors, no flicker"""
        if os.name == "nt" and eventType == b"windows_generic_MSG" and not self.isMaximized():
            try:
                import ctypes, ctypes.wintypes as wt
                msg = wt.MSG.from_address(int(message))
                if msg.message == 0x0084:                          # WM_NCHITTEST
                    x = ctypes.c_short(msg.lParam & 0xFFFF).value; y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value; dpr = self.devicePixelRatioF() or 1.0
                    r = wt.RECT(); ctypes.windll.user32.GetWindowRect(int(self.winId()), ctypes.byref(r))          # physical pixels of THIS window: correct on any monitor / DPI
                    if not (r.left <= x < r.right and r.top <= y < r.bottom): return super().nativeEvent(eventType, message)
                    pt = QPoint(int(round((x - r.left) / dpr)), int(round((y - r.top) / dpr))); ed = self._edges(pt)
                    L, R, T, B = bool(ed & Qt.LeftEdge), bool(ed & Qt.RightEdge), bool(ed & Qt.TopEdge), bool(ed & Qt.BottomEdge)
                    ht = {(1, 0, 1, 0): 13, (0, 1, 1, 0): 14, (1, 0, 0, 1): 16, (0, 1, 0, 1): 17, (1, 0, 0, 0): 10, (0, 1, 0, 0): 11, (0, 0, 1, 0): 12, (0, 0, 0, 1): 15}.get((int(L), int(R), int(T), int(B)))
                    if ht: return True, ht
            except Exception: pass
        return super().nativeEvent(eventType, message)
    def poll_edge(self):
        if self.isMaximized() or not self.isVisible() or QApplication.mouseButtons() & Qt.LeftButton: return
        pos = self.mapFromGlobal(QCursor.pos()); inside = self.rect().contains(pos); sh = self._edge_shape(self._edges(pos)) if inside else None
        if sh is not None:
            if self._ovr: QApplication.changeOverrideCursor(sh)
            else: QApplication.setOverrideCursor(sh); self._ovr = True
        elif self._ovr: QApplication.restoreOverrideCursor(); self._ovr = False
    def eventFilter(self, obj, ev):                                # (1) any user input ends background mode  (2) non-Windows edge resizing fallback
        try:
            if getattr(self, "_bg_mode", False) and ev.type() in (QEvent.MouseButtonPress, QEvent.KeyPress, QEvent.Wheel) and time.time() - getattr(self, "_t_start", 0) > 1.5:
                self._bg_mode = False; store.mlog("user is using the manager - it stays open", force=True)
        except Exception: pass
        if os.name == "nt": return False
        try:
            if isinstance(obj, QWidget) and obj.window() is self and not self.isMaximized():
                t = ev.type()
                if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
                    ed = self._edges(self.mapFromGlobal(QCursor.pos()))
                    if self._edge_shape(ed) is not None and self.windowHandle():
                        self.windowHandle().startSystemResize(ed); return True
                elif t == QEvent.Leave and obj is self and self._ovr: QApplication.restoreOverrideCursor(); self._ovr = False
        except Exception: pass
        return False
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self, e): self.install_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_placed", False):
            self._placed = True
            def fit():
                if self.isMaximized() or self.isMinimized(): return
                a = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry(); g = self.frameGeometry()
                if g.height() > a.height() or g.width() > a.width(): self.resize(min(self.width(), a.width() - 16), min(self.height(), a.height() - 40)); g = self.frameGeometry()
                x = max(a.left(), min(g.x(), a.right() - g.width() + 1)); y = max(a.top(), min(g.y(), a.bottom() - g.height() + 1))
                if (x, y) != (g.x(), g.y()): self.move(self.x() + x - g.x(), self.y() + y - g.y())
            for ms in (30, 200, 600): QTimer.singleShot(ms, fit)
    def closeEvent(self, e):
        if self.settings.get("stalk") and (self.tray_wanted() or getattr(self, "_game_running", False)) and not getattr(self, "_quitting", False) and not self._rebuilding and QSystemTrayIcon.isSystemTrayAvailable() and "--selftest" not in sys.argv:
            e.ignore(); self.settings["win_w"], self.settings["win_h"] = self.width(), self.height(); store.save_settings(self.settings); self.to_tray(); return      # X hides it when 'minimize to tray' is ticked, or while the game runs (it then closes with the game); otherwise X quits completely
        if self._ovr: QApplication.restoreOverrideCursor(); self._ovr = False
        if not self.isMaximized() and not self._rebuilding: self.settings["win_w"], self.settings["win_h"] = self.width(), self.height()
        if getattr(self, "_tray", None) is not None: self._tray.hide()
        store.save_settings(self.settings); self.timer.stop(); super().closeEvent(e)
        if not self._rebuilding: QTimer.singleShot(0, QApplication.instance().quit)           # never leave a hidden process behind (it would keep the 'manager is running' flag)

    # model
    @property
    def g(self): return store.game_by_id(self.settings, self.settings["current"])
    @property
    def ver(self): return self.g["version"]
    def game_path(self):
        g = self.g
        return g["paths"][g["selected"]] if g["paths"] and 0 <= g["selected"] < len(g["paths"]) else None
    def fill_combo(self):
        self.combo.blockSignals(True); self.combo.clear()
        for g in self.settings["games"]: self.combo.addItem(g["name"], g["id"])
        self.combo.setCurrentIndex(max(0, self.combo.findData(self.settings["current"]))); self.combo.blockSignals(False)
        if not getattr(self, "_cc", False): self.combo.currentIndexChanged.connect(self.version_changed); self._cc = True
        self.vlabel.setText("  |  ".join(g["name"] for g in self.settings["games"])); self.vlabel.setToolTip(self.vlabel.text()); self.update_icon()
    def update_icon(self):
        pm = game_pixmap(self.g, 96); ic = QIcon(pm) if pm else None; self.titlebar.pix = pm; self.titlebar.update()
        fb = QIcon(res.asset("app.ico")) if os.path.isfile(res.asset("app.ico")) else emoji_icon(); QApplication.setWindowIcon(ic or fb); self.setWindowIcon(ic or fb)
    def games_changed(self):
        self.fill_combo(); self.reload()
    def reload(self):
        store.game_mods_dir(self.g); self.mods = store.list_mods(self.g)
        for c in self.cards.values(): c.setParent(None); c.deleteLater()
        self.cards = {m.folder: ModCard(self, m, self.card_mode()) for m in self.mods}
        self._cfgm = {m.folder: self.cfg_mtime(m) for m in self.mods}
        cur = self.catbox.currentData(); self.catbox.blockSignals(True); self.catbox.clear(); self.catbox.addItem("All categories", "*")
        for c in sorted({c for m in self.mods for c in m.categories}, key=str.lower): self.catbox.addItem(c, c)
        if any(not m.categories for m in self.mods): self.catbox.addItem("Uncategorized", "")
        i = self.catbox.findData(cur); self.catbox.setCurrentIndex(max(0, i)); self.catbox.blockSignals(False)
        self.layout_cards(); self.refresh()
    def card_mode(self): return {"list": "list", "compact": "compact", "grid2": "grid", "grid3": "grid"}.get(self.settings.get("layout", "list"), "list")
    def cols(self): return {"grid2": 2, "grid3": 3}.get(self.settings.get("layout", "list"), 1)
    def cfg_mtime(self, m):
        try: return os.path.getmtime(m.cfg_path)
        except Exception: return 0
    def is_hidden(self, m):
        hc = {c.lower() for c in self.settings["hidden_categories"]}
        return (not m.visible) or any(c.lower() in hc for c in m.categories)
    def filters_changed(self):
        self.settings["group"] = self.chk_group.isChecked(); self.settings["show_hidden"] = self.chk_hidden.isChecked(); store.save_settings(self.settings); self.layout_cards(); self.refresh()
    def open_categories(self): CategoriesDialog(self).exec(); self.layout_cards(); self.refresh()
    def visible_mods(self):
        q = self.search.text().strip().lower(); cf = self.catbox.currentData(); sh = self.chk_hidden.isChecked(); out = []
        for m in self.mods:
            if not sh and self.is_hidden(m): continue
            if cf not in ("*", None) and not (not m.categories if cf == "" else any(c.lower() == cf.lower() for c in m.categories)): continue
            if q and q not in (m.name + " " + m.author + " " + " ".join(m.categories) + " " + (m.description or "")).lower(): continue
            out.append(m)
        return sorted(out, key=lambda m: m.name.lower())
    def add_cards(self, mods):
        n = self.cols()
        if n == 1:
            for m in mods: self.il.addWidget(self.cards[m.folder]); self.cards[m.folder].show()
            return
        box = QWidget(); gl = QGridLayout(box); gl.setContentsMargins(0, 0, 0, 0); gl.setSpacing(14)
        for i in range(n): gl.setColumnStretch(i, 1)
        for i, m in enumerate(mods): gl.addWidget(self.cards[m.folder], i // n, i % n); self.cards[m.folder].show()
        for r in range((len(mods) + n - 1) // n): gl.setRowStretch(r, 0)
        self.il.addWidget(box)
    def layout_cards(self, *_):
        for c in self.cards.values(): c.hide(); c.setParent(self.inner)       # detach from any old grid container before it is deleted
        while self.il.count():
            it = self.il.takeAt(0); w = it.widget()
            if w is None: continue
            if isinstance(w, ModCard): continue                     # cards are kept (already re-parented above)
            if w is self.empty: w.setParent(None)
            else: w.hide(); w.setParent(None); w.deleteLater()
        vm = self.visible_mods(); col_ = set(self.settings.get("collapsed", []))
        if not vm:
            self.empty.setText("No mods installed yet. Click \"Add Mod\" or drop a .zip / .7z / .rar mod package onto this window." if not self.mods else "No mods match the current search / category / visibility filter.")
            self.il.addWidget(self.empty); self.empty.show()
        elif self.chk_group.isChecked():
            groups = {}
            for m in vm: groups.setdefault(m.categories[0] if m.categories else "Uncategorized", []).append(m)
            for name in sorted(groups, key=lambda n: (n == "Uncategorized", n.lower())):
                h = GroupHeader(name, len(groups[name]), name in col_); h.clicked.connect(lambda n=name: self.toggle_group(n)); self.il.addWidget(h)
                if name not in col_: self.add_cards(groups[name])
        else: self.add_cards(vm)
        self.il.addStretch()
    def toggle_group(self, n):
        c = self.settings.setdefault("collapsed", [])
        if n in c: c.remove(n)
        else: c.append(n)
        store.save_settings(self.settings); self.layout_cards()
    def good_mods(self): return [m for m in self.mods if not isinstance(m, store.BrokenMod)]
    def active_count(self):
        en = self.settings["enabled"].get(self.g["id"], []); return sum(1 for m in self.good_mods() if m.id in en and m.supports(self.ver))
    def refresh(self):
        st = store.read_status(); en = self.settings["enabled"].get(self.g["id"], [])
        for m in self.mods:
            c = self.cards.get(m.folder)
            if c: c.refresh(self.ver, m.id in en, st["mods"].get(getattr(m, "id", None)) if self.state["attached"] else None, self.is_hidden(m))
        gp = self.game_path(); n = self.active_count()
        tcl = C["text"]; gc = "#2b6e31" if theme.light() else "#7ee08c"; oc = "#9a5a10" if theme.light() else "#e0a050"; wc = "#9a5a10" if theme.light() else "#f5c36a"
        self.pathlab.setText('Game Path: <span style="color:%s">%s</span>' % (tcl, os.path.basename(gp) if gp else '<i>not set</i>'))
        self.pathlab.setToolTip(gp or "Open Settings and add the game executable")
        if not gp: msg = '<span style="color:%s">Set the game path in Settings</span>' % oc
        elif getattr(self, "manual_off", False) and getattr(self, "_game_running", False): msg = '<span style="color:%s">Detached</span> (mods are off, files are free - press Attach)' % wc
        elif self.state["attached"]: msg = '<span style="color:%s">Attached</span> (%d Mod%s Active)' % (gc, n, "" if n == 1 else "s")
        elif self.launch_until > time.time(): msg = '<span style="color:%s">Waiting for the game...</span>' % wc
        else: msg = '<span style="color:%s">Ready</span> (%d Mod%s Active)' % (gc, n, "" if n == 1 else "s")
        self.statlab.setText("Status: " + msg)
        self.footlab.setText("Total Mods: %d   |   Active: %d   |   Loader Version: %s" % (len(self.mods), n, store.LOADER_VERSION))
        rg = store.game_by_id(self.settings, self._run_gid) if getattr(self, "_run_gid", None) and getattr(self, "_any_running", False) else None
        store.write_active(self.settings, rg or self.g, self.good_mods()); self.log_status(st)       # while a game runs the loader keeps describing THAT game, whatever profile is being looked at
    def log_status(self, st):
        """record every change of what the injected core reports (loading/ok/failed/conflict + message)"""
        try:
            cur = {k: tuple(v) for k, v in st.get("mods", {}).items()}
            if cur != self._laststat:
                for k, v in cur.items():
                    if self._laststat.get(k) != v: store.mlog("core reports mod '%s': %s %s" % (k, v[0], v[1] if len(v) > 1 else ""), "WARN" if v[0] in ("failed", "conflict") else "INFO")
                for k in self._laststat:
                    if k not in cur: store.mlog("core no longer reports mod '%s'" % k)
                self._laststat = cur
        except Exception: pass

    # actions
    def version_changed(self, i):
        self.settings["current"] = self.combo.itemData(i); store.save_settings(self.settings); self.update_icon(); self.reload()
    def set_enabled(self, mod, on):
        en = self.settings["enabled"].setdefault(self.g["id"], [])
        if on and mod.id not in en: en.append(mod.id)
        if not on and mod.id in en: en.remove(mod.id)
        store.save_settings(self.settings); store.mlog("%s mod '%s' for game %s" % ("enabled" if on else "disabled", mod.id, self.g["name"])); self.refresh()
    def bump(self, mod):
        k = self.g["id"] + "/" + mod.id; self.settings["rev"][k] = self.settings["rev"].get(k, 0) + 1; store.mlog("reload request for mod '%s' (rev %d)" % (mod.id, self.settings["rev"][k])); store.save_settings(self.settings); self._cfgm[mod.folder] = self.cfg_mtime(mod); self.refresh()
    def open_config(self, mod): ConfigDialog(self, mod).exec()
    def edit_mod(self, mod): ModInfoDialog(self, mod).exec()
    def open_settings(self):
        d = SettingsDialog(self); d.exec()
        if d.display_changed:
            if getattr(d, "restart", False) and ask(self, "UI scale", "The new UI scale applies after a restart.\nRestart the Mod Manager now?", "Restart now", "Later"): return restart_app()
            return QTimer.singleShot(0, self.rebuild)
        self.fill_combo(); self.reload()
    def rebuild(self):
        """re-create the window so theme / font / layout changes take effect everywhere"""
        self._rebuilding = True; geo = self.geometry(); mx = self.isMaximized(); self.timer.stop(); store.save_settings(self.settings)
        w = MainWindow(self.settings); app = QApplication.instance(); app._main = w
        if not mx: w.setGeometry(geo)
        w.show()
        if mx: w.showMaximized()
        self.overlay.timer.stop(); self.overlay.hide(); self.overlay.deleteLater()
        self.close(); self.deleteLater()
    def pick_path(self, e):
        g = self.g
        if len(g["paths"]) < 2: return self.open_settings() if not g["paths"] else None
        m = QMenu(self)
        for i, p in enumerate(g["paths"]): a = m.addAction(("★ " if i == g["selected"] else "    ") + p); a.setData(i)
        a = m.exec(QCursor.pos())
        if a: g["selected"] = a.data(); store.save_settings(self.settings); self.update_icon(); self.refresh()
    def add_mod(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Select mod package(s)", "", "Mod packages (*.zip *.7z *.rar *.tar *.gz *.tgz *.bz2 *.xz);;All files (*)")
        if fs: self.install_files(fs)
    def install_files(self, files):
        done, errs = [], []; gd = store.game_mods_dir(self.g)
        for f in files:
            try: done.append(store.install(f, gd)); store.mlog("installed %s -> %s" % (f, gd))
            except Exception as e: errs.append("%s: %s" % (os.path.basename(f), e)); store.log_exception("install " + f)
        self.reload()
        if errs: info(self, "Add Mod", "\n".join(errs))
        elif done: self.statlab.setText("Status: installed " + ", ".join(done) + " into " + self.g["name"])
    def remove_one(self, mod):
        if ask(self, "Remove mod", "Remove '%s' and its files?" % mod.name, "Remove", "Cancel", "red"):
            if getattr(mod, "id", None) in self.settings["enabled"].get(self.g["id"], []): self.set_enabled(mod, False); time.sleep(0.6)
            store.mlog("removing mod %s (%s)" % (mod.id, mod.dir)); store.remove_mod(mod); self.reload()
    def remove_all(self):
        if not self.mods: return
        if ask(self, "Remove All Mods", "Delete all %d mods installed for %s and their files?" % (len(self.mods), self.g["name"]), "Delete all", "Cancel", "red"):
            self.settings["enabled"][self.g["id"]] = []
            store.save_settings(self.settings); self.refresh(); time.sleep(0.6)
            for m in self.mods: store.remove_mod(m)
            self.reload()
    def game_names(self):
        gp = self.game_path(); ex = store.game_exe_of(gp) if gp else ""
        return {os.path.basename(ex.replace("\\", "/")).lower() if ex else "mhf.exe", "mhf.exe"}
    def launch(self):
        gp = self.game_path()
        if not gp or not os.path.isfile(gp):
            info(self, "Launch", "Set the game executable for %s in Settings first." % self.g["name"]); return self.open_settings()
        self.refresh()
        store.mlog("launch %s (game %s)" % (gp, self.g["name"]))
        ok, err = self.start_game(gp)
        if not ok: return info(self, "Launch", "Could not start the game:\n%s\n\nDetails are in the manager log (Settings > Logs)." % err)
        self.launch_until = time.time() + 300; self.refresh()
    def start_game(self, gp):
        """start the game exe / shortcut; several ways are tried (plain start, then the shell's own start, then cmd start - the last two are what Wine/Proton understands best)"""
        wd = os.path.dirname(gp) or None; errs = []; wine = winproc.is_wine()
        store.mlog("start_game: path=%r cwd=%r wine=%s exists=%s size=%s" % (gp, wd, wine, os.path.exists(gp), os.path.getsize(gp) if os.path.isfile(gp) else "-"), force=True)
        tries = []
        if not store.is_lnk(gp) and not wine: tries.append(("Popen", lambda: subprocess.Popen([gp], cwd=wd)))
        if hasattr(os, "startfile"): tries.append(("startfile", lambda: os.startfile(gp, cwd=wd) if sys.version_info >= (3, 10) else os.startfile(gp)))
        tries.append(("cmd start", lambda: subprocess.Popen(["cmd.exe", "/c", "start", "", "/D", wd or ".", gp], cwd=wd, creationflags=0x08000000 if os.name == "nt" else 0)))
        if not store.is_lnk(gp) and wine: tries.append(("Popen", lambda: subprocess.Popen([gp], cwd=wd)))
        for name, fn in tries:
            try: fn(); store.mlog("start_game: %s ok" % name, force=True); return True, ""
            except Exception as e:
                if getattr(e, "winerror", None) == 740: self._game_needs_admin = True
                errs.append("%s: %s" % (name, e)); store.mlog("start_game: %s failed: %r (errno=%s winerror=%s)" % (name, e, getattr(e, "errno", None), getattr(e, "winerror", None)), "ERROR", force=True)
        return False, "\n".join(errs)
    def offer_admin(self):
        """the game runs as administrator (its exe asks for it): a normal program cannot attach to it, so offer to restart the manager elevated - once per session"""
        if getattr(self, "_asked_admin", False) or os.name != "nt" or winproc.is_wine() or winproc.is_admin(): return
        self._asked_admin = True
        if ask(self, "Administrator rights needed", "This game runs as administrator, and Windows only lets an administrator program attach to it.\n\nRestart the Mod Manager as administrator now, and keep doing so from now on? (you can switch it off again in Settings > Games)", "Restart as administrator", "Not now"):
            self.settings["run_as_admin"] = True; store.save_settings(self.settings); restart_app(elevate=True)
    def attach(self, pid):
        store.mlog("attach: injecting %s into pid %d (core md5 %s)" % (store.CORE_DLL, pid, store.md5(store.CORE_DLL)), force=store.ADV)
        try: ok, msg = winproc.inject(pid, store.CORE_DLL)
        except Exception: store.log_exception("inject"); return False
        store.mlog("attach result: %s %s" % (ok, msg), "INFO" if ok else "ERROR")
        if not ok: self.statlab.setText("Status: " + msg)
        if not ok and winproc.NEED_ADMIN: self.offer_admin()
        return ok
    def toggle_attach(self):
        if self.state["attached"]: self.detach_core(); self.statlab.setText("Status: detached - the mods are off and their files are free")
        else: self.manual_off = False; self._last_attach = 0; self.statlab.setText("Status: attaching..."); QTimer.singleShot(50, self.tick)
    def detach_core(self):
        self.manual_off = True
        pids = winproc.find_pids(self.game_names())
        for pid in pids:
            try: r = winproc.detach(pid, store.CORE_DLL); store.mlog("detach pid %d: %s" % (pid, r))
            except Exception: store.log_exception("detach")
        self.state["attached"] = False; self.refresh()
    def watch_cfg(self):
        """config.txt edited by hand while the manager is open -> pick it up"""
        ch = [m for m in self.mods if not isinstance(m, store.BrokenMod) and self.cfg_mtime(m) != self._cfgm.get(m.folder)]
        if not ch: return
        sig = lambda m: (m.name, getattr(m, "author", ""), getattr(m, "description", ""), getattr(m, "visible", True), tuple(getattr(m, "categories", []) or []))
        rebuild = False
        for m in ch:
            before = sig(m); self._cfgm[m.folder] = self.cfg_mtime(m); m.reload_info(); self.bump(m); rebuild |= sig(m) != before
        if rebuild: self.reload()       # only a changed [manager] section (name, categories...) needs the cards rebuilt
    def sync_stalker(self):
        if self.settings.get("stalk") or self.settings.get("raw_dirs"):
            for m in stalk.sync(self.settings): store.mlog("stalker: " + m, "WARN")
    def hide_for_game(self):
        self._hid_by_me = True
        if QSystemTrayIcon.isSystemTrayAvailable(): self.to_tray()
        else: self.showMinimized()
    def game_session(self, running):
        """Stalk mode (Settings > Games).  Game starts: a manager nobody has touched hides in the tray.  Game closes: the manager quits completely, from the tray too -
        unless 'minimize to the system tray' is ticked, or the window is open in the taskbar (visible or minimized), or a dialog is open, or stalking is off."""
        was = getattr(self, "_seen_game", False); self._seen_game = running
        if running and not was and getattr(self, "_bg_mode", False): store.mlog("game started"); self.hide_for_game()
        elif was and not running:
            if not self.settings.get("stalk") or self.tray_wanted(): return
            mine = getattr(self, "_hid_by_me", False) and getattr(self, "_bg_mode", False)          # hidden by the stalk mode itself and untouched since
            if ((self.isVisible() or self.isMinimized()) and not mine) or QApplication.activeModalWidget() is not None: self._bg_mode = False; return
            store.mlog("game closed - closing the manager (stalk mode, not open in the taskbar)", force=True); self._quitting = True; self.close(); QApplication.instance().quit()
    def auto_add_game(self):
        """a running game (any exe with mhfo.dll next to it: F5, G5.2 ...) -> make sure it is in the exe list of the matching game profile, and select that profile"""
        if not self.settings.get("auto_add", True) or time.time() - getattr(self, "_aa_t", 0) < 3: return
        self._aa_t = time.time(); norm = lambda p: os.path.normcase(os.path.abspath(p.replace("\\", "/")))
        owner = {}                                                         # exe path -> game profile that lists it
        for g in self.settings["games"]:
            for p in g["paths"]:
                try: owner.setdefault(norm(store.game_exe_of(p) or p), g)
                except Exception: owner.setdefault(norm(p), g)
                owner.setdefault(norm(p), g)
        ignored = {norm(p) for p in self.settings.get("auto_ignored", [])}
        found = winproc.find_game_exes()
        if [p for _, p in found] != getattr(self, "_aa_seen", None): self._aa_seen = [p for _, p in found]; store.mlog("auto-add: running game candidates: %s" % (self._aa_seen or "none"), force=True)
        for pid, path in found:
            key = norm(path)
            if key in owner:
                g = owner[key]; self._run_gid = g["id"]                       # the profile of the game that is running (what the loader must keep describing)
                fol = self.__dict__.setdefault("_aa_followed", set())
                if (pid, key) not in fol:                                      # follow a game only once, when it starts: afterwards the user may look at any other profile
                    fol.add((pid, key))
                    if g["id"] != self.settings["current"] and self.settings.get("auto_switch", True):          # the game that runs belongs to another profile: follow it
                        store.mlog("running game %s belongs to %s - switching to it" % (path, g["name"]), force=True)
                        self.combo.setCurrentIndex(max(0, self.combo.findData(g["id"])))
                        return
                continue
            if key in ignored: continue
            ver = winproc.game_version_of(path); g = next((x for x in self.settings["games"] if ver and x["version"] == ver), None) or self.g
            g["paths"].append(path)
            if len(g["paths"]) == 1: g["selected"] = 0
            else: g["selected"] = len(g["paths"]) - 1
            self.sync_stalker(); store.save_settings(self.settings); store.mlog("auto-added running game %s to %s (build looks like %s)" % (path, g["name"], ver or "unknown"), force=True)
            if g["id"] != self.settings["current"]: self.combo.setCurrentIndex(max(0, self.combo.findData(g["id"])))
            else: self.refresh()
            return

    def tick(self):
        try: self.watch_cfg()
        except Exception: pass
        if os.name != "nt": return
        try: self.auto_add_game()
        except Exception: store.log_exception("auto add")
        try:
            pids = winproc.find_pids(self.game_names()); attached = False; self._game_running = bool(pids)
            if sorted(pids) != getattr(self, "_dbg_pids", None): self._dbg_pids = sorted(pids); store.mlog("watching for %s: pids %s (wine=%s)" % (sorted(self.game_names()), self._dbg_pids, winproc.is_wine()), force=True)
            if not pids: self.manual_off = False                       # game closed: the next start attaches again
            try: anyrun = bool(pids) or bool(winproc.find_game_exes())          # the stalker may have started this manager for another game (G5.2) than the selected profile's exe name
            except Exception: anyrun = bool(pids)
            if pids and not getattr(self, "_run_gid", None): self._run_gid = self.g["id"]
            if not anyrun: self._run_gid = None
            self._any_running = anyrun
            self.game_session(anyrun)
            for pid in ([] if self.manual_off else pids):
                mods = winproc.modules(pid, passive=True)
                if not mods and (getattr(self, "_game_needs_admin", False) or time.time() - getattr(self, "_seen_unreadable", time.time()) > 3): self.offer_admin()
                if not mods: self._seen_unreadable = getattr(self, "_seen_unreadable", time.time())
                else: self._seen_unreadable = time.time()
                mod_ = self.g.get("module", "").lower()
                if not ((mod_ in mods) if mod_ else ("mhfo.dll" in mods or "mhfo-hd.dll" in mods)):
                    if time.time() - getattr(self, "_dbg_t", 0) > 30: self._dbg_t = time.time(); store.mlog("game process %d found as %s but no mhfo module yet; loaded modules: %s" % (pid, sorted(self.game_names()), ", ".join(sorted(mods))[:600] or "(none readable)"), force=True)
                    continue
                if "mhf_core.dll" in mods: attached = True; self._miss = 0; break
                if self.state["attached"] and getattr(self, "_miss", 0) < 3: self._miss = getattr(self, "_miss", 0) + 1; attached = True; break   # one unlucky read of the loader list must not trigger a re-attach
                if (self.launch_until > time.time() or self.settings.get("auto_attach", True)) and time.time() - self._last_attach > 4:
                    self._last_attach = time.time(); store.write_active(self.settings, self.g, self.good_mods()); attached = self.attach(pid); break
            if attached != self.state["attached"]: self.state["attached"] = attached; self.launch_until = 0 if attached else self.launch_until
            self.bdetach.setEnabled(self._game_running); self.bdetach.setText("Detach from game" if attached else "Attach to game"); self.bdetach.update()
            self.refresh()
        except Exception:
            self._tickerr += 1
            if self._tickerr <= 5: store.log_exception("tick")

def restart_app(elevate=False):
    prog = ([] if res.FROZEN else [os.path.abspath(sys.argv[0])])
    if elevate and os.name == "nt":
        import ctypes
        if ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join('"%s"' % a for a in prog + ["--no-elevate"]), res.app_dir(), 1) <= 32: return      # UAC refused / cancelled
        return QApplication.instance().quit()
    try: subprocess.Popen([sys.executable] + prog + ["--no-elevate"], cwd=res.app_dir())
    except Exception: return
    QApplication.instance().quit()

def run(argv):
    if os.name == "nt" and "--no-elevate" not in argv and not winproc.is_wine() and not winproc.is_admin() and store.load_settings().get("run_as_admin"):   # normal: NO administrator rights (only if the user ticked "Always run as administrator"); Wine/Proton: never
        import ctypes
        exe = sys.executable; params = " ".join(['"%s"' % a for a in ([] if res.FROZEN else [os.path.abspath(sys.argv[0])])] + argv[1:])
        ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1); return 0
    st = store.load_settings(); sc = int(st.get("ui_scale", 100))
    if sc != 100: os.environ["QT_SCALE_FACTOR"] = "%.2f" % (sc / 100.0)
    def _hook(t, v, tb): store.mlog("UNCAUGHT %s: %s\n%s" % (t.__name__, v, "".join(traceback.format_tb(tb))), "ERROR"); sys.__excepthook__(t, v, tb)
    sys.excepthook = _hook
    try:
        from PySide6.QtCore import qInstallMessageHandler
        qInstallMessageHandler(lambda mt, ctx, msg: store.mlog("Qt: " + msg, "WARN") if "propagateSizeHints" not in msg else None)
    except Exception: pass
    app = QApplication(argv); app.setApplicationName("MHF Mod Manager")
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    import hashlib; sname = "MHFModManager-" + hashlib.md5(os.path.normcase(store.ROOT).encode("utf-8", "replace")).hexdigest()[:12]
    if "--selftest" not in argv:                                # one manager at a time: a second start just brings the running one to the front
        sk = QLocalSocket(); sk.connectToServer(sname)
        if sk.waitForConnected(500):
            sk.write(b"watch" if "--watch" in argv else b"show"); sk.flush(); sk.waitForBytesWritten(500); sk.disconnectFromServer(); return 0
    if os.name == "nt":
        try: import ctypes; app._mx = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\MHFModManagerRunning")       # lets the game-side stalker know the manager is already running
        except Exception: pass
    w = MainWindow(st); app._main = w; w.show()
    srv = QLocalServer(); QLocalServer.removeServer(sname); srv.listen(sname); app._srv = srv
    def _conn():
        c = srv.nextPendingConnection()
        def _rd():
            if bytes(c.readAll()).strip() == b"show": getattr(app, "_main", w).show_main()
            c.disconnectFromServer()
        c.readyRead.connect(_rd)
    srv.newConnection.connect(_conn)
    if w.settings.get("stalk"): w.ensure_tray()
    if "--launch" in argv or "--watch" in argv:                 # started by the stalker / shortcut: hide while the game runs, close when it closes
        w._bg_mode = True
        if "--launch" in argv: QTimer.singleShot(400, w.launch)
        else: QTimer.singleShot(0, w.hide_for_game)
    if "--selftest" in argv:                                   # used by the build script: proves assets + imports are bundled
        ok = not tex("btn_slate").isNull() and not tex("card_frame").isNull() and os.path.isdir(store.MODS_DIR)
        try: import py7zr, rarfile
        except Exception as e: print("archive libs missing:", e)
        for m in w.mods:                                       # mod config pages must load inside the bundle too
            if getattr(m, "ui", None):
                try:
                    cd = ConfigDialog(w, m); okp = cd.custom is not None; print("ui page", m.id, "ok" if okp else "FAILED"); ok = ok and okp
                except Exception as e: print("ui page", m.id, "FAILED", e); ok = False
        print("selftest", "ok" if ok else "FAILED", "root=" + store.ROOT); QTimer.singleShot(300, app.quit)
        return 0 if (app.exec() == 0 and ok) else 1
    return app.exec()
