"""Theme: colours, fonts and the painted widgets that give the manager its look (dark navy + bronze frame + orange accents)."""
import os
from PySide6.QtCore import Qt, QRectF, QPointF, QSize, Signal, QPropertyAnimation, QEasingCurve, Property, QTimer
from PySide6.QtGui import (QIcon, QImage, QPixmap, QColor, QPainter, QPen, QBrush, QLinearGradient, QRadialGradient, QPainterPath, QFont, QFontDatabase,
                           QFontMetrics, QPolygonF)
from PySide6.QtWidgets import QWidget, QAbstractButton, QLabel, QSizePolicy

C = dict(
    bg0="#0b141c", bg1="#10202c", panel0="#16293a", panel1="#112030", inner="#0e1b27",
    bronze="#8c6b3c", bronze_hi="#d2a85f", bronze_lo="#4a3a22", line="#2b4256",
    text="#f1ebdf", sub="#90a4b4", muted="#6f8394", gold="#e7c98b",
    orange0="#f5a431", orange1="#d9791a", orange_hi="#ffd48a",
    green0="#3f9a45", green1="#2b6e31", green_hi="#8fd584",
    red0="#9a2f2f", red1="#6c1d1d", red_hi="#e07a7a",
    slate0="#2a4053", slate1="#1c2f3e", slate_hi="#7d93a5",
    glow="#bff4ff",
)
C["btn_text"] = "#f1ebdf"
C_DARK = dict(C)
C_LIGHT = dict(
    bg0="#d9d2c0", bg1="#ebe5d6", panel0="#f8f4ea", panel1="#ece6d6", inner="#e2dcca", bronze="#a98748", bronze_hi="#8a6a2c", bronze_lo="#cdbf9c", line="#c9bfa6",
    text="#1f2a33", sub="#4a5a66", muted="#6b7882", gold="#7a5714", orange0="#f5a431", orange1="#d9791a", orange_hi="#b3610f",
    green0="#58b05e", green1="#3c8a43", green_hi="#2b6e31", red0="#c9544f", red1="#a63a37", red_hi="#8e2523", slate0="#d3dbe1", slate1="#b9c5ce", slate_hi="#6a7d8c",
    glow="#7fd6e6", btn_text="#ffffff")
MODE = "tex"; FS = 1.0; FAMILY = ""
def set_theme(mode="tex", fs=1.0, family=""):
    global MODE, FS, FAMILY
    MODE = mode if mode in ("tex", "flat", "light") else "tex"; FS = max(0.7, min(1.6, float(fs))); FAMILY = family or ""
    C.clear(); C.update(C_LIGHT if MODE == "light" else C_DARK)
def textured(): return MODE == "tex"
def light(): return MODE == "light"

from . import res
_tx = {}
def tex(name):
    if name not in _tx: _tx[name] = QPixmap(res.asset(name + ".png"))
    return _tx[name]
_ccache = {}
def _center_colors(pix, key, caps):
    if key not in _ccache:
        im = pix.toImage(); l, t_, rr, b = caps; cx = im.width() // 2
        _ccache[key] = (im.pixelColor(cx, min(im.height() - 1, t_ + 2)), im.pixelColor(cx, max(0, im.height() - b - 3)))
    return _ccache[key]
def draw9(p, pix, r, caps, k=1.0, smooth=None):
    """smooth=<cache key>: the (noisy, low-res) centre is replaced by a clean vertical gradient sampled from the art"""
    """9-slice: caps=(l,t,r,b) in source pixels, drawn k times larger at the destination"""
    r = QRectF(r); l, t, rr, b = caps; w, h = pix.width(), pix.height(); L, T, R, B = l * k, t * k, rr * k, b * k
    if L + R > r.width(): f = r.width() / (L + R); L *= f; R *= f
    if T + B > r.height(): f = r.height() / (T + B); T *= f; B *= f
    xs = [(0, l, r.left(), L), (l, w - l - rr, r.left() + L, r.width() - L - R), (w - rr, rr, r.right() - R, R)]; ys = [(0, t, r.top(), T), (t, h - t - b, r.top() + T, r.height() - T - B), (h - b, b, r.bottom() - B, B)]
    p.save(); p.setRenderHint(QPainter.SmoothPixmapTransform)
    if smooth:
        c1, c2 = _center_colors(pix, smooth, caps); g = QLinearGradient(0, r.top() + T, 0, r.bottom() - B); g.setColorAt(0, c1); g.setColorAt(1, c2); p.fillRect(QRectF(r.left() + L - 1, r.top() + T - 1, r.width() - L - R + 2, r.height() - T - B + 2), g)
    for sy, sh, dy, dh in ys:
        for sx, sw, dx, dw in xs:
            if smooth and sx == xs[1][0] and sy == ys[1][0]: continue
            if sw > 0 and sh > 0 and dw > 0 and dh > 0: p.drawPixmap(QRectF(dx, dy, dw, dh), pix, QRectF(sx, sy, sw, sh))
    p.restore()
def draw3h(p, pix, r, cl, cr):
    """horizontal 3-slice scaled to the rect height"""
    r = QRectF(r); k = r.height() / pix.height(); draw9(p, pix, r, (cl, 0, cr, 0), k)

def col_(k, a=None): return col(k, a)
def col(k, a=None):
    c = QColor(C[k]); 
    if a is not None: c.setAlphaF(a)
    return c

def pick_font(families, size, weight=QFont.Normal, spacing=0.0, caps=False, scale=True):
    db = QFontDatabase.families()
    fam = FAMILY if FAMILY and FAMILY in db else next((f for f in families if f in db), families[-1])
    f = QFont(fam); f.setPixelSize(int(round(size * FS)) if scale else int(size)); f.setWeight(weight)
    if spacing: f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    if caps: f.setCapitalization(QFont.AllUppercase)
    return f

SANS = ["Segoe UI", "Roboto", "Inter", "Open Sans", "DejaVu Sans", "Arial"]
SERIF = SANS

# ---------------------------------------------------------------- icons (painter paths, drawn in a unit box)
ICONMAP = {"plus": "icon_add", "gear": "icon_settings", "trash": "icon_trash"}
def draw_icon(p, kind, r, color):
    if textured() and kind in ICONMAP:
        pm = tex(ICONMAP[kind]); s = min(r.width(), r.height()); sc = s / max(pm.width(), pm.height()) * 1.05; w, h = pm.width() * sc, pm.height() * sc
        p.save(); p.setRenderHint(QPainter.SmoothPixmapTransform); p.drawPixmap(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), pm, QRectF(pm.rect())); p.restore(); return
    p.save(); p.setRenderHint(QPainter.Antialiasing); cx, cy, s = r.center().x(), r.center().y(), min(r.width(), r.height())
    pen = QPen(color, max(1.6, s * 0.11), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin); p.setPen(pen); p.setBrush(Qt.NoBrush)
    if kind == "plus":
        h = s * 0.36; p.drawLine(QPointF(cx - h, cy), QPointF(cx + h, cy)); p.drawLine(QPointF(cx, cy - h), QPointF(cx, cy + h))
    elif kind == "trash":
        w, h = s * 0.5, s * 0.52; x0, y0 = cx - w / 2, cy - h / 2 + s * 0.06
        path = QPainterPath(); path.moveTo(x0, y0); path.lineTo(x0 + w * 0.1, y0 + h); path.lineTo(x0 + w * 0.9, y0 + h); path.lineTo(x0 + w, y0); p.drawPath(path)
        p.drawLine(QPointF(x0 - s * 0.06, y0), QPointF(x0 + w + s * 0.06, y0))
        p.drawLine(QPointF(cx - s * 0.1, y0 - s * 0.07), QPointF(cx + s * 0.1, y0 - s * 0.07)); p.drawLine(QPointF(cx - s * 0.1, y0 - s * 0.07), QPointF(cx - s * 0.1, y0))
        p.drawLine(QPointF(cx + s * 0.1, y0 - s * 0.07), QPointF(cx + s * 0.1, y0))
        for dx in (-0.12, 0, 0.12): p.drawLine(QPointF(cx + s * dx, y0 + h * 0.25), QPointF(cx + s * dx * 0.9, y0 + h * 0.8))
    elif kind == "gear":
        import math
        path = QPainterPath(); n = 8; ro, ri = s * 0.46, s * 0.34
        pts = []
        for i in range(n * 2):
            a0 = math.pi * 2 * (i - 0.5) / (n * 2) ; rr = ro if i % 2 == 0 else ri
            for da in (-0.17, 0.17):
                a = math.pi * 2 * i / (n * 2) + da * (1 if i % 2 == 0 else 1.0) * 0.9
                pts.append(QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a)))
        poly = QPolygonF(pts); p.setBrush(color); p.setPen(Qt.NoPen); p.drawPolygon(poly)
        p.setBrush(col("slate1")); p.drawEllipse(QPointF(cx, cy), s * 0.17, s * 0.17)
    elif kind == "dragon":   # emblem used in the title bar / launch button: stylised wing + ring
        p.setPen(QPen(color, max(1.4, s * 0.07))); p.drawEllipse(QPointF(cx, cy), s * 0.44, s * 0.44)
        path = QPainterPath(); path.moveTo(cx - s * 0.28, cy + s * 0.22); path.cubicTo(cx - s * 0.3, cy - s * 0.2, cx + s * 0.05, cy - s * 0.38, cx + s * 0.3, cy - s * 0.18)
        path.cubicTo(cx + s * 0.1, cy - s * 0.12, cx + s * 0.12, cy, cx + s * 0.24, cy + s * 0.12); path.cubicTo(cx + s * 0.05, cy + s * 0.05, cx - s * 0.05, cy + s * 0.14, cx - s * 0.28, cy + s * 0.22)
        p.setBrush(color); p.drawPath(path)
    elif kind == "felyne":  # simple hunter badge for the launch button
        p.setBrush(color); p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy + s * 0.04), s * 0.34, s * 0.3)
        for sx in (-1, 1):
            tri = QPolygonF([QPointF(cx + sx * s * 0.12, cy - s * 0.2), QPointF(cx + sx * s * 0.33, cy - s * 0.46), QPointF(cx + sx * s * 0.36, cy - s * 0.1)]); p.drawPolygon(tri)
        p.setBrush(col("orange1")); p.drawEllipse(QPointF(cx - s * 0.12, cy), s * 0.05, s * 0.05); p.drawEllipse(QPointF(cx + s * 0.12, cy), s * 0.05, s * 0.05)
    elif kind in ("min", "max", "close", "restore"):
        h = s * 0.3
        if kind == "min": p.drawLine(QPointF(cx - h, cy + h * 0.6), QPointF(cx + h, cy + h * 0.6))
        elif kind == "max": p.drawRect(QRectF(cx - h, cy - h, 2 * h, 2 * h))
        elif kind == "restore":
            p.drawRect(QRectF(cx - h, cy - h * 0.6, 2 * h * 0.8, 2 * h * 0.8)); p.drawLine(QPointF(cx - h * 0.2, cy - h), QPointF(cx + h, cy - h)); p.drawLine(QPointF(cx + h, cy - h), QPointF(cx + h, cy + h * 0.4))
        else: p.drawLine(QPointF(cx - h, cy - h), QPointF(cx + h, cy + h)); p.drawLine(QPointF(cx - h, cy + h), QPointF(cx + h, cy - h))
    elif kind == "pencil":
        pa = QPainterPath(); pa.moveTo(cx - s * .3, cy + s * .3); pa.lineTo(cx - s * .3, cy + s * .12); pa.lineTo(cx + s * .12, cy - s * .3); pa.lineTo(cx + s * .3, cy - s * .12); pa.lineTo(cx - s * .12, cy + s * .3); pa.closeSubpath(); p.drawPath(pa)
        p.drawLine(QPointF(cx + s * .02, cy - s * .2), QPointF(cx + s * .2, cy - s * .02))
    elif kind == "search":
        p.drawEllipse(QPointF(cx - s * .06, cy - s * .06), s * .24, s * .24); p.drawLine(QPointF(cx + s * .12, cy + s * .12), QPointF(cx + s * .34, cy + s * .34))
    elif kind == "folder":
        pa = QPainterPath(); pa.moveTo(cx - s * .38, cy - s * .24); pa.lineTo(cx - s * .1, cy - s * .24); pa.lineTo(cx + s * .0, cy - s * .12); pa.lineTo(cx + s * .38, cy - s * .12); pa.lineTo(cx + s * .38, cy + s * .28); pa.lineTo(cx - s * .38, cy + s * .28); pa.closeSubpath(); p.drawPath(pa)
    elif kind == "chev":
        h = s * 0.28; p.drawLine(QPointF(cx - h, cy - h * 0.4), QPointF(cx, cy + h * 0.5)); p.drawLine(QPointF(cx, cy + h * 0.5), QPointF(cx + h, cy - h * 0.4))
    p.restore()

# ---------------------------------------------------------------- ornamented frame
def paint_frame(p, r, radius=6, fill=("panel0", "panel1"), border="bronze", inner_line=True, corners=False, border_w=1.6):
    p.save(); p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(r).adjusted(1, 1, -1, -1)
    g = QLinearGradient(r.topLeft(), r.bottomLeft()); g.setColorAt(0, col(fill[0])); g.setColorAt(1, col(fill[1]))
    p.setBrush(g); p.setPen(QPen(col(border), border_w)); p.drawRoundedRect(r, radius, radius)
    if inner_line:
        p.setBrush(Qt.NoBrush); p.setPen(QPen(col("bronze_hi", 0.18), 1)); p.drawRoundedRect(r.adjusted(3, 3, -3, -3), radius - 2, radius - 2)
    if corners:
        p.setPen(QPen(col("bronze_hi"), 2)); L = 13
        for (x, y, dx, dy) in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1), (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
            p.drawLine(QPointF(x + dx * 2, y + dy * 2), QPointF(x + dx * (2 + L), y + dy * 2)); p.drawLine(QPointF(x + dx * 2, y + dy * 2), QPointF(x + dx * 2, y + dy * (2 + L)))
            p.setBrush(col("bronze_hi")); p.setPen(Qt.NoPen); p.drawRect(QRectF(x + dx * 5 - 2, y + dy * 5 - 2, 4, 4)); p.setPen(QPen(col("bronze_hi"), 2))
    p.restore()

class Panel(QWidget):
    def __init__(self, parent=None, corners=False, radius=6, fill=("panel0", "panel1"), tex_name=None, caps=(20, 20, 20, 20)):
        super().__init__(parent); self.corners = corners; self.radius = radius; self.fill = fill; self.tex_name = tex_name; self.caps = caps
        self.setAttribute(Qt.WA_StyledBackground, False)
    def paintEvent(self, e):
        p = QPainter(self)
        if textured() and self.tex_name: draw9(p, tex(self.tex_name), QRectF(self.rect()), self.caps, 1.0, smooth=self.tex_name)
        else: paint_frame(p, self.rect(), self.radius, self.fill, corners=self.corners)

# ---------------------------------------------------------------- buttons
STYLES = {
    "green": ("green0", "green1", "green_hi", "btn_text"), "red": ("red0", "red1", "red_hi", "btn_text"),
    "slate": ("slate0", "slate1", "slate_hi", "text"), "orange": ("orange0", "orange1", "orange_hi", "btn_text"),
    "redtext": ("slate0", "slate1", "red_hi", "red_hi"),
}
BTN_TEX = {"slate": ("btn_slate", 14, 14, "#e6edf1"), "green": ("btn_green", 18, 18, "#d9f2d3"), "red": ("btn_red", 14, 14, "#f6c3bb"), "redtext": ("btn_red_s", 14, 14, "#f6b4ab"), "orange": ("btn_launch", 24, 24, "#fff1d6")}
def tex_button(p, rect, style, hover, down, dis):
    """draw a textured button into rect; returns the text colour"""
    name, cl, cr, tc = BTN_TEX.get(style, BTN_TEX["slate"]); pm = tex(name); w, h = max(1, int(rect.width())), max(1, int(rect.height()))
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied); img.fill(0); q = QPainter(img); draw3h(q, pm, QRectF(0, 0, w, h), cl, cr)
    q.setCompositionMode(QPainter.CompositionMode_SourceAtop)
    if dis: q.fillRect(img.rect(), QColor(8, 14, 20, 140))
    elif down: q.fillRect(img.rect(), QColor(0, 0, 0, 70))
    elif hover: q.fillRect(img.rect(), QColor(255, 255, 255, 34))
    q.end(); p.drawImage(rect.topLeft(), img); return QColor(tc)
class Btn(QAbstractButton):
    def __init__(self, text="", style="slate", icon=None, parent=None, font_px=14, pad=16, height=None, spacing=0.8):
        super().__init__(parent); self.style_name = style; self.icon_kind = icon; self.setText(text); self.setCursor(Qt.PointingHandCursor)
        self.font_px = int(round(font_px * FS)); self.pad = pad; self._hover = False; self._h = int(round(height * FS)) if height else None; self.spacing = spacing
        self.setFont(pick_font(SANS, font_px, QFont.DemiBold, spacing, caps=True)); self.setAttribute(Qt.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    def sizeHint(self):
        fm = QFontMetrics(self.font()); w = fm.horizontalAdvance(self.text().upper()) + 2 * self.pad + (self.font_px + 12 if self.icon_kind else 0)
        return QSize(w + (4 if self.text() else 0), self._h or int(self.font_px * 2.5))
    def enterEvent(self, e): self._hover = True; self.update()
    def leaveEvent(self, e): self._hover = False; self.update()
    def paintEvent(self, e):
        a, b, edge, tc = STYLES[self.style_name]; p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        dis = not self.isEnabled(); dn = self.isDown()
        if textured():
            r = QRectF(self.rect()); tcol = tex_button(p, r, self.style_name, self._hover, dn, dis)
        else:
            ca, cb = col(a), col(b)
            if self._hover and not dn: ca = ca.lighter(118); cb = cb.lighter(112)
            if dn: ca = ca.darker(125); cb = cb.darker(125)
            if dis: ca = ca.darker(180); cb = cb.darker(180)
            g = QLinearGradient(r.topLeft(), r.bottomLeft()); g.setColorAt(0, ca); g.setColorAt(1, cb)
            p.setBrush(g); ec = col(edge)
            if dis: ec.setAlphaF(0.4)
            p.setPen(QPen(ec, 1.6)); p.drawRoundedRect(r, 5, 5)
            p.setPen(QPen(QColor(255, 255, 255, 40 if not dis else 10), 1)); p.drawLine(QPointF(r.left() + 5, r.top() + 2.5), QPointF(r.right() - 5, r.top() + 2.5))
            tcol = col(tc)
        if dis: tcol.setAlphaF(0.45)
        p.setPen(tcol); fm = QFontMetrics(self.font()); tw = fm.horizontalAdvance(self.text().upper()); iw = (self.font_px + 6) if self.icon_kind else 0; gap = 8 if (self.icon_kind and self.text()) else 0
        total = tw + iw + gap; x = r.center().x() - total / 2
        if self.icon_kind: draw_icon(p, self.icon_kind, QRectF(x, r.center().y() - (self.font_px + 6) / 2, iw, self.font_px + 6), tcol); x += iw + gap
        p.setFont(self.font()); p.drawText(QRectF(x, r.top(), tw + 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text().upper())


_crest = {}
def crest(px):
    """icon of the launch button: assets/launch_icon.(png|svg|ico) if you put one there, else a small plain shield drawn here"""
    px = int(px)
    if px in _crest: return _crest[px]
    pm = None
    for ext in ("png", "svg", "ico", "webp"):
        f = res.asset("launch_icon." + ext)
        if os.path.isfile(f):
            try:
                ic = QIcon(f); q = ic.pixmap(px * 2, px * 2)
                if not q.isNull(): pm = q.scaled(px * 2, px * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation); break
            except Exception: pass
    if pm is None:
        pm = QPixmap(px * 2, px * 2); pm.fill(Qt.transparent); p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing); S = px * 2.0
        sh = QPainterPath(); sh.moveTo(S * .14, S * .12); sh.lineTo(S * .86, S * .12); sh.lineTo(S * .86, S * .50); sh.cubicTo(S * .86, S * .74, S * .66, S * .88, S * .5, S * .95); sh.cubicTo(S * .34, S * .88, S * .14, S * .74, S * .14, S * .50); sh.closeSubpath()
        g = QLinearGradient(0, 0, 0, S); g.setColorAt(0, QColor("#ffe7a8")); g.setColorAt(1, QColor("#c9892b")); p.setBrush(g); p.setPen(QPen(QColor("#fff7e0"), S * .045)); p.drawPath(sh)
        d = QPainterPath(); d.moveTo(S * .5, S * .27); d.lineTo(S * .68, S * .50); d.lineTo(S * .5, S * .73); d.lineTo(S * .32, S * .50); d.closeSubpath(); p.setBrush(QColor("#7a4a12")); p.setPen(Qt.NoPen); p.drawPath(d); p.end()
    pm.setDevicePixelRatio(2.0); _crest[px] = pm; return pm
def draw_crest(p, rect):
    pm = crest(rect.height()); p.save(); p.setRenderHint(QPainter.SmoothPixmapTransform); p.drawPixmap(QPointF(rect.center().x() - pm.width() / pm.devicePixelRatio() / 2, rect.center().y() - pm.height() / pm.devicePixelRatio() / 2), pm); p.restore()

class LaunchBtn(Btn):
    """the big orange button with ornate bronze edge"""
    def paintEvent(self, e):
        if not textured(): return self._flat(e)
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); dis = not self.isEnabled(); r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        for w_, a_ in ((10, 0.05), (6, 0.08), (3, 0.12)):                      # soft glow around the art
            if not dis: p.setPen(QPen(col("orange0", a_), w_, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 8, 8)
        tcol = tex_button(p, r, "orange", self._hover, self.isDown(), dis)
        fm = QFontMetrics(self.font()); tw = fm.horizontalAdvance(self.text().upper()); iw = self.font_px + 26; total = tw + iw + 12; x = r.center().x() - total / 2
        draw_crest(p, QRectF(x, r.center().y() - self.font_px * 0.9, iw + 4, self.font_px * 1.8))
        p.setFont(self.font()); p.setPen(tcol); p.drawText(QRectF(x + iw + 12, r.top(), tw + 6, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text().upper())
    def _flat(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = QRectF(self.rect()).adjusted(2, 2, -2, -2); dis = not self.isEnabled(); dn = self.isDown()
        outer = QPainterPath(); notch = 14
        outer.moveTo(r.left() + notch, r.top()); outer.lineTo(r.right() - notch, r.top()); outer.lineTo(r.right(), r.center().y()); outer.lineTo(r.right() - notch, r.bottom())
        outer.lineTo(r.left() + notch, r.bottom()); outer.lineTo(r.left(), r.center().y()); outer.closeSubpath()
        p.setBrush(Qt.NoBrush)
        for w_, a_ in ((9, 0.05), (6, 0.08), (3, 0.14)): p.setPen(QPen(col("orange0", a_ if not dis else 0.0), w_, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.drawPath(outer)
        g = QLinearGradient(r.topLeft(), r.bottomLeft()); ca, cb = col("orange0"), col("orange1")
        if self._hover and not dn: ca = ca.lighter(112); cb = cb.lighter(108)
        if dn: ca = ca.darker(118); cb = cb.darker(118)
        if dis: ca = ca.darker(250); cb = cb.darker(250)
        g.setColorAt(0, ca); g.setColorAt(1, cb)
        p.setBrush(QColor("#5b3a12")); p.setPen(QPen(col("bronze_hi"), 2.2)); p.drawPath(outer)
        inner = outer.translated(0, 0); p.setPen(Qt.NoPen); p.setBrush(g); p.drawPath(QPainterPath(outer))
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(255, 224, 160, 150 if not dis else 40), 1.2))
        r2 = r.adjusted(4, 4, -4, -4); ip = QPainterPath(); n2 = notch - 3
        ip.moveTo(r2.left() + n2, r2.top()); ip.lineTo(r2.right() - n2, r2.top()); ip.lineTo(r2.right(), r2.center().y()); ip.lineTo(r2.right() - n2, r2.bottom()); ip.lineTo(r2.left() + n2, r2.bottom()); ip.lineTo(r2.left(), r2.center().y()); ip.closeSubpath(); p.drawPath(ip)
        tcol = QColor("#fff7e8"); 
        if dis: tcol.setAlphaF(0.5)
        fm = QFontMetrics(self.font()); tw = fm.horizontalAdvance(self.text().upper()); iw = self.font_px + 26; total = tw + iw + 12; x = r.center().x() - total / 2
        draw_crest(p, QRectF(x, r.center().y() - self.font_px * 0.9, iw + 4, self.font_px * 1.8))
        p.setFont(self.font()); p.setPen(tcol)
        p.drawText(QRectF(x + iw + 12, r.top(), tw + 6, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text().upper())

class IconBtn(QAbstractButton):
    """flat window-control / small icon button"""
    def __init__(self, kind, parent=None, size=34, danger=False):
        super().__init__(parent); self.kind = kind; self.setFixedSize(size, size); self._hover = False; self.danger = danger; self.setAttribute(Qt.WA_Hover, True); self.setCursor(Qt.PointingHandCursor)
    def enterEvent(self, e): self._hover = True; self.update()
    def leaveEvent(self, e): self._hover = False; self.update()
    def paintEvent(self, e):
        p = QPainter(self)
        if self._hover: p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen); p.setBrush(QColor(200, 40, 40, 170) if self.danger else QColor(255, 255, 255, 28)); p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 4, 4)
        draw_icon(p, self.kind, QRectF(self.rect()), col("gold") if not self._hover else QColor("#ffffff"))

class Toggle(QAbstractButton):
    toggledUser = Signal(bool)
    def __init__(self, parent=None):
        super().__init__(parent); self.setCheckable(True); self.setFixedSize(64, 34); self.setCursor(Qt.PointingHandCursor); self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"pos_", self); self._anim.setDuration(140); self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._go)
    def _get(self): return self._pos
    def _set(self, v): self._pos = v; self.update()
    pos_ = Property(float, _get, _set)
    def _go(self, on): self._anim.stop(); self._anim.setEndValue(1.0 if on else 0.0); self._anim.start()
    def setCheckedInstant(self, on): self.blockSignals(True); self.setChecked(on); self.blockSignals(False); self._pos = 1.0 if on else 0.0; self.update()
    def nextCheckState(self): super().nextCheckState(); self.toggledUser.emit(self.isChecked())
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = QRectF(self.rect()).adjusted(2, 3, -2, -3); t = self._pos; dis = not self.isEnabled()
        if t > 0.02:                                   # glow
            gl = QRadialGradient(r.center(), r.width() * 0.75); gl.setColorAt(0, col("glow", 0.22 * t)); gl.setColorAt(1, col("glow", 0)); p.setPen(Qt.NoPen); p.setBrush(gl); p.drawEllipse(QRectF(self.rect()))
        def mix(a, b, k): return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k), int(a.blue() + (b.blue() - a.blue()) * k))
        off0, off1 = QColor("#34414c"), QColor("#232e37"); g = QLinearGradient(r.topLeft(), r.bottomLeft()); g.setColorAt(0, mix(off0, col("orange0"), t)); g.setColorAt(1, mix(off1, col("orange1"), t))
        p.setBrush(g); p.setPen(QPen(mix(QColor("#52626f"), col("glow"), t * 0.8), 2)); p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6; x = r.left() + 3 + (r.width() - d - 6) * t; kc = mix(QColor("#8fa0ad"), col("glow"), t)
        kg = QRadialGradient(QPointF(x + d / 2, r.center().y()), d * 0.6); kg.setColorAt(0, QColor("#ffffff") if t > 0.5 else QColor("#c4d0d8")); kg.setColorAt(1, kc)
        p.setPen(Qt.NoPen); p.setBrush(QColor(0, 0, 0, 70)); p.drawEllipse(QRectF(x, r.top() + 4, d, d))
        p.setPen(QPen(mix(QColor("#6d7e8b"), col("glow"), t), 1.2)); p.setBrush(kg); p.drawEllipse(QRectF(x, r.top() + 3, d, d))
        if dis: p.fillRect(self.rect(), QColor(11, 20, 28, 120))

class Badge(QWidget):
    def __init__(self, text, kind="green", parent=None):
        super().__init__(parent); self.kind = kind; self.text = text; f = pick_font(SANS, 13, QFont.Medium); self.setFont(f)
        self.setFixedSize(QFontMetrics(f).horizontalAdvance(text) + 26, 30)
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = QRectF(self.rect()).adjusted(1, 3, -1, -3)
        look = ({"green": ("#d8efd9", "#58a35f", "#1f6a2b"), "grey": ("#e3e8ec", "#9fb0bd", "#3b4c58"), "red": ("#f6dcda", "#c46b66", "#8e2523"), "orange": ("#fbe9c8", "#d1a04a", "#8a5a0c"), "dim": ("#ebe7dc", "#c4baa3", "#6b7882")} if light() else
                {"green": ("#173b24", "#2f7a42", "#7ee08c"), "grey": ("#1c2c3a", "#44596a", "#b6c5d1"), "red": ("#3d1a1a", "#8a3535", "#f09a9a"), "orange": ("#41300f", "#9a6d1e", "#f5c36a"), "dim": ("#17232d", "#2e4050", "#7f93a3")})[self.kind]
        p.setBrush(QColor(look[0])); p.setPen(QPen(QColor(look[1]), 1.3)); p.drawRoundedRect(r, 4, 4); p.setPen(QColor(look[2])); p.setFont(self.font()); p.drawText(r, Qt.AlignCenter, self.text)

class ModeLabel(QLabel):
    pass
