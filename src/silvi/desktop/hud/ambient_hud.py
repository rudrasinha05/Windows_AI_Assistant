"""SILVI Ambient HUD (top-center capsule) and Intelligent Central Orb."""
from __future__ import annotations
from collections import deque
import logging
import math
import os
import time

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from ..visualizations.theme import STATE_COLORS, STATE_LABELS, draw_mic, font, mix

log = logging.getLogger("silvi.hud")
ACTIVE_STATES = ("listening", "thinking", "speaking", "working", "muted", "reconnecting", "error")


class LevelTrack:
    """Smooths real audio levels into a short bar history."""

    def __init__(self, n: int) -> None:
        self.history = deque([0.0] * n, maxlen=n)
        self.current = 0.0

    def push(self, value: float) -> None:
        self.current = max(self.current, max(0.0, min(1.0, float(value))))

    def tick(self) -> None:
        self.history.append(self.current)
        self.current *= 0.55


class StateBlend:
    """Cross-fades state colors smoothly over ~200 ms."""

    def __init__(self, state: str = "standby") -> None:
        self.state = state
        self.color = QColor(STATE_COLORS.get(state, "#5B6F93"))
        self._from = QColor(self.color)
        self._t0 = 0.0

    def set(self, state: str) -> None:
        if state != self.state:
            self._from = QColor(self.color)
            self._t0 = time.monotonic()
            self.state = state

    def tick(self) -> QColor:
        t = (time.monotonic() - self._t0) / 0.2
        target = QColor(STATE_COLORS.get(self.state, "#5B6F93"))
        self.color = mix(self._from, target, t)
        return self.color


def display_state(voice_state: str, jobs_active: int) -> str:
    if voice_state in ("listening", "thinking", "speaking", "muted", "reconnecting", "error"):
        return voice_state
    if voice_state == "offline":
        return "reconnecting"
    if jobs_active > 0:
        return "working"
    if voice_state == "starting":
        return "starting"
    return "standby"


class AmbientHud(QWidget):
    """Top-center translucent SILVI capsule that never steals focus and reliably reappears."""

    W, H = 276, 50
    BARS = 21
    mic_clicked = Signal()
    body_clicked = Signal()

    def __init__(self, settings: dict) -> None:
        super().__init__(None)
        self.settings = settings
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(self.W, self.H)
        self.setMouseTracking(True)
        self.hover_mic = False
        self._pressed = False
        self.setWindowTitle("SILVI Ambient HUD")

        self.voice_state = "starting"
        self.jobs_active = 0
        self.blend = StateBlend("starting")
        self.levels = LevelTrack(self.BARS // 2 + 1)
        self.phase = 0.0
        self._idle_since = time.monotonic()
        self._shown = False

        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(180)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade.finished.connect(self._fade_done)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self._apply_profile_timer()

        self.topmost = QTimer(self)
        self.topmost.timeout.connect(self._reassert_topmost)
        self.topmost.start(3000)

        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(lambda *_: self.place())
            app.screenRemoved.connect(lambda *_: self.place())
            app.primaryScreenChanged.connect(lambda *_: self.place())
        self.place()

    def _apply_profile_timer(self) -> None:
        profile = self.settings.get("graphics_profile", "BALANCED")
        interval = 50 if profile == "ECO" else (16 if profile == "CINEMATIC" else 33)
        self.timer.start(interval)

    def set_voice_state(self, state: str) -> None:
        self.voice_state = state
        if state in ACTIVE_STATES:
            self._idle_since = time.monotonic()
        self._update_visibility()

    def set_jobs(self, active: int) -> None:
        self.jobs_active = active
        if active > 0:
            self._idle_since = time.monotonic()
        self._update_visibility()

    def push_level(self, value: float) -> None:
        self.levels.push(value)

    @property
    def shown_state(self) -> str:
        return display_state(self.voice_state, self.jobs_active)

    def place(self) -> None:
        screen = None
        if self.settings.get("hud_screen") == "mouse":
            screen = QGuiApplication.screenAt(QCursor.pos())
        screen = screen or QGuiApplication.primaryScreen()
        if screen is None:
            return
        g = screen.availableGeometry()
        target = (g.x() + (g.width() - self.W) // 2, g.y() + 10)
        if (self.x(), self.y()) != target:
            self.move(*target)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if os.name == "nt":
            try:
                import ctypes
                hwnd = int(self.winId())
                user32 = ctypes.windll.user32
                ex = user32.GetWindowLongW(hwnd, -20)
                user32.SetWindowLongW(hwnd, -20, ex | 0x08000000 | 0x00000080)
                # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0020)
            except Exception:
                pass

    def _reassert_topmost(self) -> None:
        if self.isVisible():
            self.place()
            if os.name == "nt":
                try:
                    import ctypes
                    ctypes.windll.user32.SetWindowPos(int(self.winId()), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
                except Exception:
                    pass

    def _want_visible(self) -> bool:
        mode = self.settings.get("hud_mode", "always")
        if mode == "hidden":
            return False
        if mode == "always":
            return True
        s = self.shown_state
        if s in ACTIVE_STATES:
            self._idle_since = time.monotonic()
            return True
        return (time.monotonic() - self._idle_since) < float(self.settings.get("hud_autohide_s", 4.0))

    def _update_visibility(self) -> None:
        want = self._want_visible()
        if want:
            needs_show = (not self._shown) or (not self.isVisible()) or (self.windowOpacity() < 0.99)
            self._shown = True
            if needs_show:
                self.place()
                if not self.isVisible():
                    self.setWindowOpacity(1.0)
                    self.show()
                    self._reassert_topmost()
                if self.settings.get("reduced_motion") or self.settings.get("graphics_profile") == "ECO":
                    self.fade.stop()
                    self.setWindowOpacity(1.0)
                elif self.windowOpacity() < 0.99:
                    self.fade.stop()
                    self.fade.setStartValue(self.windowOpacity())
                    self.fade.setEndValue(1.0)
                    self.fade.start()
        elif not want and self._shown:
            self._shown = False
            if self.settings.get("reduced_motion") or self.settings.get("graphics_profile") == "ECO":
                self.fade.stop()
                self.setWindowOpacity(0.0)
                self.hide()
            else:
                self.fade.stop()
                self.fade.setStartValue(self.windowOpacity())
                self.fade.setEndValue(0.0)
                self.fade.start()

    def _fade_done(self) -> None:
        # Guard against race where state became active during fade-out
        if not self._shown and not self._want_visible():
            self.hide()

    def _tick(self) -> None:
        self._update_visibility()
        self.levels.tick()
        if self.isVisible():
            dt = 0.016 if self.settings.get("graphics_profile") == "CINEMATIC" else 0.033
            if not self.settings.get("reduced_motion"):
                self.phase += dt
            self.blend.set(self.shown_state)
            self.blend.tick()
            self.update()

    def _on_mic(self, pos: QPointF) -> bool:
        return pos.x() < self.H + 4

    def mouseMoveEvent(self, e) -> None:
        on = self._on_mic(e.position())
        if on != self.hover_mic:
            self.hover_mic = on
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Microphone on/off" if on else "Open SILVI Command Center")

    def leaveEvent(self, e) -> None:
        self.hover_mic = False
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = True

    def mouseReleaseEvent(self, e) -> None:
        if self._pressed and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            (self.mic_clicked if self._on_mic(e.position()) else self.body_clicked).emit()
        self._pressed = False

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.blend.color
        s = self.shown_state

        rect = QRectF(1, 1, self.W - 2, self.H - 2)
        bg = QLinearGradient(0, 0, self.W, self.H)
        bg.setColorAt(0.0, QColor(11, 18, 34, 238))
        bg.setColorAt(1.0, QColor(16, 24, 39, 232))
        p.setBrush(bg)
        border = QColor(c)
        border.setAlpha(155 if s in ("listening", "speaking", "thinking", "error") else 80)
        p.setPen(QPen(border, 1.3))
        p.drawRoundedRect(rect, 25, 25)

        # Mic button circle on left
        mic_center = QPointF(26, self.H / 2)
        mic_bg = QColor(c)
        mic_bg.setAlpha(48 if self.hover_mic else 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mic_bg)
        p.drawEllipse(mic_center, 16, 16)
        draw_mic(p, mic_center, 15, c, muted=(s == "muted"))

        # Center real waveform
        mid = self.BARS // 2
        wx0, wy = 56, self.H / 2
        step = 5.4
        hist = list(self.levels.history)
        for i in range(self.BARS):
            dist = abs(i - mid)
            lvl = hist[min(len(hist) - 1, dist)] if hist else 0.0
            base_h = 3.5 + 1.5 * math.sin(self.phase * 4.0 + i * 0.45) if s in ("thinking", "working") else 3.0
            bar_h = min(26.0, base_h + lvl * 22.0)
            bx = wx0 + i * step
            bar_col = QColor(c)
            bar_col.setAlpha(235 if lvl > 0.08 else 140)
            p.setPen(QPen(bar_col, 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(bx, wy - bar_h / 2), QPointF(bx, wy + bar_h / 2))

        # Right state label
        p.setFont(font(8.0, display=True, spacing=0.8))
        p.setPen(QColor(232, 242, 255, 225))
        p.drawText(QRectF(172, 0, 94, self.H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, STATE_LABELS.get(s, s.upper()))


class SilviOrb(QWidget):
    """Intelligent central SILVI orb driven by real voice state and audio levels."""

    def __init__(self, settings: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings or {}
        self.setMinimumSize(190, 190)
        self.voice_state = "standby"
        self.jobs_active = 0
        self.blend = StateBlend("standby")
        self.level = 0.0
        self.phase = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

    def set_state(self, voice_state: str, jobs_active: int = 0) -> None:
        self.voice_state = voice_state
        self.jobs_active = jobs_active

    def push_level(self, value: float) -> None:
        self.level = max(self.level, max(0.0, min(1.0, float(value))))

    def _tick(self) -> None:
        self.level *= 0.72
        if not self.settings.get("reduced_motion"):
            self.phase += 0.033
        self.blend.set(display_state(self.voice_state, self.jobs_active))
        self.blend.tick()
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        r_base = min(w, h) * 0.30
        c = self.blend.color
        s = self.blend.state

        breathe = 1.0 + 0.035 * math.sin(self.phase * 2.2)
        react = 1.0 + self.level * 0.22
        r = r_base * breathe * react

        # Outer atmospheric halo
        if self.settings.get("graphics_profile", "BALANCED") != "ECO":
            halo = QRadialGradient(cx, cy, r * 1.9)
            c_halo = QColor(c)
            c_halo.setAlpha(75 if s in ("listening", "speaking") else 40)
            halo.setColorAt(0.0, c_halo)
            halo.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(cx, cy), r * 1.9, r * 1.9)

        # Orbital rings
        p.setBrush(Qt.BrushStyle.NoBrush)
        for idx, scale in enumerate((1.28, 1.48)):
            ring_col = QColor(c)
            ring_col.setAlpha(95 - idx * 35)
            p.setPen(QPen(ring_col, 1.4))
            rr = r * scale
            start = (self.phase * (45 if idx == 0 else -30)) % 360
            p.drawArc(QRectF(cx - rr, cy - rr, rr * 2, rr * 2), int(start * 16), int(230 * 16))

        # Core sphere
        core = QRadialGradient(cx - r * 0.25, cy - r * 0.25, r * 1.2)
        core.setColorAt(0.0, mix(c, QColor("#FFFFFF"), 0.45))
        core.setColorAt(0.6, c)
        core.setColorAt(1.0, QColor(12, 20, 38))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(core)
        p.drawEllipse(QPointF(cx, cy), r, r)

        # State text below orb
        p.setFont(font(9.5, QFont.Weight.DemiBold, display=True, spacing=1.2))
        p.setPen(QColor(232, 242, 255, 220))
        p.drawText(QRectF(0, cy + r_base * 1.55, w, 24), Qt.AlignmentFlag.AlignCenter, STATE_LABELS.get(s, s.upper()))
