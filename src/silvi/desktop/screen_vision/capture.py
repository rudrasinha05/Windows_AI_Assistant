"""Live desktop capture with sensitive-window masking."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QRect, QTimer, Signal, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QFont

from ...security.permissions import PermissionManager


class LiveScreenCapturer(QObject):
    frame_ready = Signal(QImage, float)
    state_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, permissions: PermissionManager | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.permissions = permissions or PermissionManager()
        self._timer: QTimer | None = None
        self._state = "stopped"
        self._monitor = 0
        self._window_title: str | None = None

    # ---- info -------------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    def list_monitors(self) -> list[dict]:
        out = []
        for i, s in enumerate(QGuiApplication.screens()):
            g = s.geometry()
            out.append({
                "index": i, "name": s.name(), "x": g.x(), "y": g.y(),
                "width": g.width(), "height": g.height(),
                "dpr": s.devicePixelRatio(), "primary": s == QGuiApplication.primaryScreen(),
            })
        return out

    # ---- control ----------------------------------------------------
    def _set_state(self, st: str) -> None:
        if st != self._state:
            self._state = st
            self.state_changed.emit(st)

    def start(self, monitor_index: int = 0, fps: int = 5, window_title: str | None = None) -> None:
        self.stop()
        if QGuiApplication.instance() is None:
            self.error_occurred.emit("No QGuiApplication instance")
            return
        self._monitor = monitor_index
        self._window_title = window_title
        fps = max(1, min(int(fps or 5), 30))
        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / fps))
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._set_state("running")

    def pause(self) -> None:
        if self._state == "running" and self._timer:
            self._timer.stop()
            self._set_state("paused")

    def resume(self) -> None:
        if self._state == "paused" and self._timer:
            self._timer.start()
            self._set_state("running")

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            try:
                self._timer.timeout.disconnect(self._tick)
            except (RuntimeError, TypeError):
                pass
            self._timer.deleteLater()
            self._timer = None
        self._set_state("stopped")

    def _tick(self) -> None:
        img, ts = self.grab_once(self._monitor, self._window_title)
        if img is not None:
            self.frame_ready.emit(img, ts)

    # ---- capture ----------------------------------------------------
    def _active_window(self):
        try:
            from ..computer_use.operator import DesktopOperator
            return DesktopOperator(self.permissions).get_active_window()
        except Exception:
            return None

    def _find_window(self, title: str):
        try:
            from ..computer_use.operator import DesktopOperator
            low = title.lower()
            for w in DesktopOperator(self.permissions).list_windows():
                if low in w.title.lower():
                    return w
        except Exception:
            pass
        return None

    @staticmethod
    def _masked(img: QImage, text: str) -> QImage:
        out = QImage(img.size(), QImage.Format_ARGB32)
        out.fill(QColor(10, 12, 20))
        p = QPainter(out)
        p.setPen(QColor("#FF5470"))
        p.setFont(QFont("Segoe UI", 18))
        p.drawText(out.rect(), Qt.AlignCenter, text)
        p.end()
        return out

    def grab_once(self, monitor_index: int = 0, window_title: str | None = None) -> tuple[QImage | None, float]:
        ts = time.time()
        try:
            screens = QGuiApplication.screens()
            if not screens:
                raise RuntimeError("No screens available")
            if not 0 <= monitor_index < len(screens):
                raise IndexError(f"Monitor index {monitor_index} out of range")
            screen = screens[monitor_index]
            img = screen.grabWindow(0).toImage()
            if img.isNull():
                raise RuntimeError("grabWindow returned null image")

            win = self._find_window(window_title) if window_title else self._active_window()
            if window_title and win is None:
                self.error_occurred.emit(f"Window not found: {window_title}")
                return None, ts
            title = win.title if win else ""
            if title and self.permissions.is_sensitive_window(title):
                return self._masked(img, "Sensitive window - capture blocked"), ts
            if window_title and win:
                g, dpr = screen.geometry(), screen.devicePixelRatio()
                l, t, r, b = win.rect
                rect = QRect(int((l - g.x()) * dpr), int((t - g.y()) * dpr),
                             int((r - l) * dpr), int((b - t) * dpr)).intersected(img.rect())
                if rect.isEmpty():
                    self.error_occurred.emit("Selected window is off this monitor")
                    return None, ts
                img = img.copy(rect)
            return img, ts
        except Exception as exc:  # noqa: BLE001
            self.error_occurred.emit(f"Capture failed: {exc}")
            return self._pil_fallback(ts)

    def _pil_fallback(self, ts: float) -> tuple[QImage | None, float]:
        try:
            from PIL import ImageGrab
            pil = ImageGrab.grab().convert("RGBA")
            img = QImage(pil.tobytes("raw", "RGBA"), pil.width, pil.height, QImage.Format_RGBA8888).copy()
            title = (self._active_window().title if self._active_window() else "")
            if title and self.permissions.is_sensitive_window(title):
                return self._masked(img, "Sensitive window - capture blocked"), ts
            return img, ts
        except Exception:
            return None, ts
