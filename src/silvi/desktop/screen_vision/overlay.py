"""Click-through action overlay with corner-bracket highlights."""
from __future__ import annotations

from PySide6.QtCore import Qt, QRect, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget


class ActionOverlay(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._rect = QRect()
        self._label = ""
        self._color = QColor("#35D7FF")
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clear)

    def highlight_rect(self, x: int, y: int, w: int, h: int, label: str = "",
                       color: str = "#35D7FF", duration_ms: int = 1500) -> None:
        screen = QGuiApplication.screenAt(self._center(x, y, w, h)) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        self.setGeometry(screen.geometry())
        origin = screen.geometry().topLeft()
        self._rect = QRect(x - origin.x(), y - origin.y(), max(1, w), max(1, h))
        self._label = label
        c = QColor(color)
        self._color = c if c.isValid() else QColor("#35D7FF")
        self.show()
        self.raise_()
        self.update()
        self._timer.stop()
        if duration_ms > 0:
            self._timer.start(int(duration_ms))

    @staticmethod
    def _center(x, y, w, h):
        from PySide6.QtCore import QPoint
        return QPoint(x + w // 2, y + h // 2)

    def clear(self) -> None:
        self._timer.stop()
        self._rect = QRect()
        self._label = ""
        self.hide()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self._rect.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._rect
        fill = QColor(self._color)
        fill.setAlpha(28)
        p.fillRect(r, fill)
        pen = QPen(self._color, 3)
        pen.setCapStyle(Qt.SquareCap)
        p.setPen(pen)
        n = max(8, min(28, min(r.width(), r.height()) // 3))
        l, t, rr, b = r.left(), r.top(), r.right(), r.bottom()
        for cx, cy, dx, dy in ((l, t, 1, 1), (rr, t, -1, 1), (l, b, 1, -1), (rr, b, -1, -1)):
            p.drawLine(cx, cy, cx + dx * n, cy)
            p.drawLine(cx, cy, cx, cy + dy * n)
        if self._label:
            f = QFont("Segoe UI", 10)
            f.setBold(True)
            p.setFont(f)
            fm = p.fontMetrics()
            tw, th = fm.horizontalAdvance(self._label) + 16, fm.height() + 6
            ty = t - th - 4 if t - th - 4 >= 0 else b + 4
            tag = QRect(l, ty, tw, th)
            bg = QColor(8, 12, 22, 215)
            p.fillRect(tag, bg)
            p.setPen(QPen(self._color, 1))
            p.drawRect(tag)
            p.drawText(tag, Qt.AlignCenter, self._label)
        p.end()
