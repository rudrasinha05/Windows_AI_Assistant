"""Colours, fonts and the small painted pieces shared by the HUD and the dashboard."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

INK = '#070D1A'        # window background (deep navy, not black)
PANEL = '#0D172C'      # raised surfaces
PANEL_HI = '#13213D'   # hover / selected
LINE = '#1D2C4C'       # hairlines
TEXT = '#E6F1FF'
SUBTLE = '#8AA0C2'

# one colour per state, so the founder can read the state from across the room
STATE_COLORS = {
    'listening': '#3EE6F4',   # cyan
    'thinking': '#A88BFF',    # violet
    'speaking': '#4F8CFF',    # blue
    'working': '#FFB547',     # amber
    'muted': '#FF6B7A',       # coral
    'idle': '#5B6F93',
    'offline': '#5B6F93',
    'starting': '#5B6F93',
}
STATE_LABELS = {
    'listening': 'LISTENING', 'thinking': 'THINKING', 'speaking': 'SPEAKING', 'working': 'WORKING',
    'muted': 'MUTED', 'idle': 'READY', 'offline': 'CONNECTING', 'starting': 'STARTING',
}
ACCENTS = {'Cyan': '#3EE6F4', 'Blue': '#4F8CFF', 'Violet': '#A88BFF'}


def font(size: float, weight=QFont.Weight.Normal, display=False, spacing: float = 0.0) -> QFont:
    f = QFont('Segoe UI Variable Display' if display else 'Segoe UI Variable Text')
    f.setFamilies(['Segoe UI Variable Display' if display else 'Segoe UI Variable Text', 'Segoe UI', 'Inter',
                   'DejaVu Sans'])
    f.setPointSizeF(size)
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t), round(a.alpha() + (b.alpha() - a.alpha()) * t))


def draw_mic(p: QPainter, center: QPointF, size: float, color: QColor, muted: bool = False):
    """A small microphone glyph (capsule, cradle, stem); a slash through it when muted."""
    p.save()
    pen = QPen(color, max(1.4, size * 0.11), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    w, h = size * 0.36, size * 0.56
    cx, cy = center.x(), center.y()
    body = QRectF(cx - w / 2, cy - size * 0.45, w, h)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(body, w / 2, w / 2)
    cradle = QPainterPath()
    r = size * 0.32
    cradle.arcMoveTo(QRectF(cx - r, cy - size * 0.3, r * 2, r * 2), 200)
    cradle.arcTo(QRectF(cx - r, cy - size * 0.3, r * 2, r * 2), 200, 140)
    p.drawPath(cradle)
    p.drawLine(QPointF(cx, cy + size * 0.34), QPointF(cx, cy + size * 0.46))
    if muted:
        p.drawLine(QPointF(cx - size * 0.42, cy - size * 0.42), QPointF(cx + size * 0.42, cy + size * 0.42))
    p.restore()


DASHBOARD_QSS = f"""
* {{ color: {TEXT}; font-family: 'Segoe UI Variable Text', 'Segoe UI'; font-size: 10pt; }}
QWidget#root, QWidget#page, QStackedWidget, QScrollArea {{ background: {INK}; }}
QWidget#sidebar {{ background: {PANEL}; border-right: 1px solid {LINE}; }}
QPushButton#nav {{ text-align: left; padding: 9px 16px; border: none; border-radius: 8px; color: {SUBTLE};
                  background: transparent; font-size: 10.5pt; }}
QPushButton#nav:hover {{ background: {PANEL_HI}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {PANEL_HI}; color: {TEXT}; border-left: 3px solid ACCENT; }}
QLabel#h1 {{ font-family: 'Segoe UI Variable Display', 'Segoe UI'; font-size: 20pt; font-weight: 600; }}
QLabel#h2 {{ font-family: 'Segoe UI Variable Display', 'Segoe UI'; font-size: 12.5pt; font-weight: 600; }}
QLabel#subtle {{ color: {SUBTLE}; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; }}
QPushButton {{ background: {PANEL_HI}; border: 1px solid {LINE}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: ACCENT; }}
QPushButton:focus {{ border-color: ACCENT; }}
QPushButton#primary {{ background: ACCENT; color: {INK}; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: ACCENT_HI; }}
QPushButton#danger {{ color: #FF9AA5; }}
QLineEdit, QComboBox, QSpinBox, QKeySequenceEdit {{ background: {INK}; border: 1px solid {LINE};
        border-radius: 8px; padding: 6px 10px; selection-background-color: ACCENT; }}
QSpinBox {{ padding: 4px 10px; min-height: 22px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: ACCENT; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE}; selection-background-color: {PANEL_HI}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {LINE}; background: {INK}; }}
QCheckBox::indicator:checked {{ background: ACCENT; border-color: ACCENT; }}
QTableWidget {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; gridline-color: transparent; }}
QTableWidget::item {{ padding: 6px; border-bottom: 1px solid {LINE}; }}
QHeaderView::section {{ background: {PANEL}; color: {SUBTLE}; border: none; border-bottom: 1px solid {LINE};
        padding: 8px 6px; font-weight: 600; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QToolTip {{ background: {PANEL}; border: 1px solid {LINE}; color: {TEXT}; padding: 6px; }}
"""


def qss(accent: str) -> str:
    hi = QColor(accent).lighter(115).name()
    return DASHBOARD_QSS.replace('ACCENT_HI', hi).replace('ACCENT', accent)
