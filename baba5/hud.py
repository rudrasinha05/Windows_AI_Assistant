"""The tiny top-center listening indicator, and the big orb used on the dashboard.

Both only *draw* what the voice engine reports (state + real audio levels); they never do slow work.
"""
from __future__ import annotations

import math
import os
import time
from collections import deque

from PySide6.QtCore import QPointF, QPropertyAnimation, QRectF, Qt, QTimer, QEasingCurve, Signal
from PySide6.QtGui import QFont, QColor, QGuiApplication, QLinearGradient, QPainter, QPen, QRadialGradient, QCursor
from PySide6.QtWidgets import QWidget

import logging

from .ui_theme import STATE_COLORS, STATE_LABELS, font, mix, draw_mic

log = logging.getLogger('baba')
ACTIVE = ('listening', 'thinking', 'speaking', 'working', 'muted', 'offline')


class LevelTrack:
    """Smooths the real level events (mic while listening, her voice while speaking) into a short history."""
    def __init__(self, n: int):
        self.history = deque([0.0] * n, maxlen=n)
        self.current = 0.0

    def push(self, value: float):
        self.current = max(self.current, value)

    def tick(self):
        self.history.append(self.current)
        self.current *= 0.55          # falls back to flat within ~0.2 s once the sound stops


class StateBlend:
    """Cross-fades the state colour over ~200 ms instead of snapping."""
    def __init__(self, state='starting'):
        self.state = state
        self.color = QColor(STATE_COLORS[state])
        self._from = QColor(self.color)
        self._t0 = 0.0

    def set(self, state: str):
        if state != self.state:
            self._from, self._t0, self.state = QColor(self.color), time.monotonic(), state

    def tick(self) -> QColor:
        t = (time.monotonic() - self._t0) / 0.2
        self.color = mix(self._from, QColor(STATE_COLORS.get(self.state, '#5B6F93')), t)
        return self.color


def display_state(voice_state: str, jobs_active: int) -> str:
    if voice_state in ('listening', 'thinking', 'speaking', 'muted', 'offline'):
        return voice_state
    return 'working' if jobs_active else ('starting' if voice_state == 'starting' else 'idle')


class Hud(QWidget):
    """Click the mic to turn the microphone off/on; click anywhere else to open the dashboard.
    Clicking never takes keyboard focus away from the app you are typing in."""
    W, H = 268, 50
    BARS = 21
    mic_clicked = Signal()
    body_clicked = Signal()

    def __init__(self, settings: dict):
        super().__init__(None)
        self.settings = settings
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(self.W, self.H)
        self.setMouseTracking(True)
        self.hover_mic = False
        self._pressed = False
        self.setWindowTitle('BABA indicator')
        self.voice_state = 'starting'
        self.jobs_active = 0
        self.blend = StateBlend('starting')
        self.levels = LevelTrack(self.BARS // 2 + 1)
        self.phase = 0.0
        self._idle_since = time.monotonic()
        self._shown = False
        self.fade = QPropertyAnimation(self, b'windowOpacity', self)
        self.fade.setDuration(200)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade.finished.connect(self._fade_done)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)                        # ~30 fps, only repaints while visible
        self.topmost = QTimer(self)
        self.topmost.timeout.connect(self._reassert_topmost)
        self.topmost.start(3000)
        app = QGuiApplication.instance()
        app.screenAdded.connect(lambda *_: self.place())
        app.screenRemoved.connect(lambda *_: self.place())
        app.primaryScreenChanged.connect(lambda *_: self.place())
        self.place()

    # ---- inputs from the voice engine -------------------------------------------------------------------
    def set_voice_state(self, state: str):
        self.voice_state = state
        self._update_visibility()

    def set_jobs(self, active: int):
        self.jobs_active = active
        self._update_visibility()

    def push_level(self, value: float):
        self.levels.push(value)

    @property
    def shown_state(self) -> str:
        return display_state(self.voice_state, self.jobs_active)

    # ---- placement / window behaviour ---------------------------------------------------------------------
    def place(self):
        screen = None
        if self.settings.get('hud_screen') == 'mouse':
            screen = QGuiApplication.screenAt(QCursor.pos())
        screen = screen or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()             # logical pixels: Qt handles each monitor's DPI scale
        target = (g.x() + (g.width() - self.W) // 2, g.y() + 10)
        if (self.x(), self.y()) != target:
            self.move(*target)
            log.info('HUD placed at %s on %s (%s, dpr %.2f)', target, screen.name(), g.getRect(),
                     screen.devicePixelRatio())

    def showEvent(self, event):
        super().showEvent(event)
        if os.name == 'nt':                        # never take keyboard focus, never show in Alt+Tab
            import ctypes
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            ex = user32.GetWindowLongW(hwnd, -20)
            user32.SetWindowLongW(hwnd, -20, ex | 0x08000000 | 0x00000080)   # NOACTIVATE | TOOLWINDOW
            self._reassert_topmost()

    def _reassert_topmost(self):
        if self.isVisible():
            self.place()                           # monitors/DPI changed, or Windows moved us: back to top-center
        if os.name == 'nt' and self.isVisible():
            import ctypes
            ctypes.windll.user32.SetWindowPos(int(self.winId()), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def _want_visible(self) -> bool:
        mode = self.settings.get('hud_mode', 'auto')
        if mode == 'hidden':
            return False
        if mode == 'always':
            return True
        s = self.shown_state
        if s in ACTIVE:
            self._idle_since = time.monotonic()
            return True
        return time.monotonic() - self._idle_since < float(self.settings.get('hud_autohide_s', 4))

    def _update_visibility(self):
        want = self._want_visible()
        if want and not self._shown:
            self._shown = True
            self.place()
            if not self.isVisible():
                self.setWindowOpacity(0.0)
                self.show()
            self.fade.stop()
            self.fade.setStartValue(self.windowOpacity())
            self.fade.setEndValue(1.0)
            self.fade.start()
        elif not want and self._shown:
            self._shown = False
            self.fade.stop()
            self.fade.setStartValue(self.windowOpacity())
            self.fade.setEndValue(0.0)
            self.fade.start()

    def _fade_done(self):
        if not self._shown:
            self.hide()

    def _tick(self):
        self._update_visibility()
        self.levels.tick()
        if self.isVisible():
            self.phase += 0.033
            self.blend.set(self.shown_state)
            self.blend.tick()
            self.update()

    # ---- clicks ------------------------------------------------------------------------------------------
    def _on_mic(self, pos) -> bool:
        return pos.x() < self.H + 4

    def mouseMoveEvent(self, e):
        on = self._on_mic(e.position())
        if on != self.hover_mic:
            self.hover_mic = on
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip('Microphone on/off' if on else 'Open BABA dashboard')

    def leaveEvent(self, e):
        self.hover_mic = False
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = True

    def mouseReleaseEvent(self, e):
        if self._pressed and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            (self.mic_clicked if self._on_mic(e.position()) else self.body_clicked).emit()
        self._pressed = False

    # ---- drawing ----------------------------------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        state = self.shown_state
        c = self.blend.color
        r = QRectF(0.5, 0.5, self.W - 1, self.H - 1)
        # glass capsule: deep navy, slightly lighter at the top, a hairline rim tinted by the state
        bg = QLinearGradient(0, 0, 0, self.H)
        bg.setColorAt(0, QColor(22, 34, 60, 228))
        bg.setColorAt(1, QColor(8, 14, 28, 236))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, self.H / 2, self.H / 2)
        rim = QColor(c)
        rim.setAlpha(150 if state in ACTIVE else 70)
        p.setPen(QPen(rim, 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), self.H / 2 - 0.5, self.H / 2 - 0.5)
        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.drawLine(QPointF(self.H / 2, 1.5), QPointF(self.W - self.H / 2, 1.5))

        # mic badge
        mc = QPointF(self.H / 2, self.H / 2)
        halo = QColor(c)
        halo.setAlpha(46 if state != 'listening' else 46 + int(90 * self.levels.history[-1]))
        if self.hover_mic:
            halo.setAlpha(min(255, halo.alpha() + 60))
        p.setPen(QPen(QColor(c.red(), c.green(), c.blue(), 170), 1.2) if self.hover_mic else Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(mc, 16, 16)
        p.setPen(Qt.PenStyle.NoPen)
        draw_mic(p, mc, 17, c, muted=(state == 'muted'))

        # label
        p.setPen(QColor(230, 241, 255) if state in ACTIVE else QColor(170, 186, 214))
        p.setFont(font(9.5, QFont.Weight.DemiBold, display=True, spacing=1.6))
        p.drawText(QRectF(self.H - 2, 0, 110, self.H), Qt.AlignmentFlag.AlignVCenter, STATE_LABELS[state])

        # right side: the waveform (real levels) or the state's own quiet motion
        x0, x1 = 152.0, self.W - 22.0
        cy = self.H / 2
        if state in ('listening', 'speaking'):
            self._draw_wave(p, x0, x1, cy, c)
        elif state == 'thinking':
            for i in range(3):
                t = (math.sin(self.phase * 6 - i * 0.9) + 1) / 2
                dot = QColor(c)
                dot.setAlpha(90 + int(165 * t))
                p.setBrush(dot)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF((x0 + x1) / 2 + (i - 1) * 16, cy), 3 + 1.4 * t, 3 + 1.4 * t)
        elif state == 'working':
            p.setPen(QPen(c, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            cx = x1 - 10
            p.drawArc(QRectF(cx - 8, cy - 8, 16, 16), int(-self.phase * 360 * 16 * 0.9) % (360 * 16), 100 * 16)
            p.setFont(font(8.5, display=False))
            p.setPen(QColor(230, 241, 255, 200))
            p.drawText(QRectF(x0, 0, x1 - x0 - 26, self.H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       f'{self.jobs_active} job' + ('s' if self.jobs_active > 1 else ''))
        else:
            flat = QColor(c)
            flat.setAlpha(110)
            self._draw_wave(p, x0, x1, cy, flat, flat_only=True)
        # a small amber dot when Hermes is busy but the conversation state is shown
        if self.jobs_active and state in ('listening', 'thinking', 'speaking'):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(STATE_COLORS['working']))
            p.drawEllipse(QPointF(self.W - 12, cy), 3, 3)
        p.end()

    def _draw_wave(self, p: QPainter, x0, x1, cy, color: QColor, flat_only=False):
        n = self.BARS
        step = (x1 - x0) / n
        hist = list(self.levels.history)
        mid = n // 2
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            age = abs(i - mid)                       # newest sound in the middle, older sound spreading outwards
            v = 0.0 if flat_only else hist[-1 - age] if age < len(hist) else 0.0
            h = 3.0 + (self.H * 0.52) * math.sqrt(v)
            bar = QColor(color)
            bar.setAlpha(int(color.alpha() * (1.0 - age / (mid + 3))))
            p.setBrush(bar)
            x = x0 + i * step + step * 0.22
            p.drawRoundedRect(QRectF(x, cy - h / 2, step * 0.56, h), 1.5, 1.5)


class Orb(QWidget):
    """Dashboard centerpiece: a glowing core whose ring of rays follows the same real audio levels."""
    RAYS = 72

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 300)
        self.voice_state = 'starting'
        self.jobs_active = 0
        self.blend = StateBlend('starting')
        self.levels = LevelTrack(self.RAYS)
        self.phase = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def showEvent(self, e):
        self.timer.start(33)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()                          # costs nothing while the dashboard is closed
        super().hideEvent(e)

    def set_voice_state(self, state):
        self.voice_state = state

    def set_jobs(self, n):
        self.jobs_active = n

    def push_level(self, v):
        self.levels.push(v)

    def _tick(self):
        self.levels.tick()
        self.phase += 0.033
        self.blend.set(display_state(self.voice_state, self.jobs_active))
        self.blend.tick()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.blend.color
        size = min(self.width(), self.height())
        center = QPointF(self.width() / 2, self.height() / 2)
        core = size * 0.2
        breathe = 1 + 0.03 * math.sin(self.phase * 1.6)
        level = self.levels.history[-1]
        glow = QRadialGradient(center, size * 0.48)
        g0 = QColor(c)
        g0.setAlpha(70 + int(80 * level))
        glow.setColorAt(0, g0)
        glow.setColorAt(0.45, QColor(c.red(), c.green(), c.blue(), 22))
        glow.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(center, size * 0.48, size * 0.48)
        # rays: each one is a moment of real sound, wrapping round the orb
        hist = list(self.levels.history)
        p.save()
        p.translate(center)
        p.rotate(self.phase * 8)
        for i in range(self.RAYS):
            v = hist[(i * 7) % len(hist)]
            inner = core * 1.35
            length = size * 0.025 + size * 0.17 * math.sqrt(v)
            ray = QColor(c)
            ray.setAlpha(70 + int(160 * min(1.0, v * 1.5)))
            p.setPen(QPen(ray, max(1.5, size * 0.007), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(0, -inner), QPointF(0, -inner - length))
            p.rotate(360 / self.RAYS)
        p.restore()
        body = QRadialGradient(center - QPointF(core * 0.3, core * 0.4), core * 1.4)
        body.setColorAt(0, QColor(255, 255, 255, 235))
        body.setColorAt(0.35, c)
        body.setColorAt(1, QColor(c).darker(260))
        p.setBrush(body)
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.drawEllipse(center, core * breathe * (1 + 0.12 * level), core * breathe * (1 + 0.12 * level))
        p.end()
