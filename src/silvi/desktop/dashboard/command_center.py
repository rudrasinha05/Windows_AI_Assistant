"""SILVI Command Center & AI Focus Mode (PySide6)."""
from __future__ import annotations
from datetime import datetime
import math
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ...agents.supervisor import TaskState, TaskSupervisor
from ...core.config import GRAPHICS_PROFILES, save as save_config
from ...core.telemetry import TelemetrySampler
from ...memory.store import MemoryStore
from ...projects.manager import ProjectManager
from ...tools.skills import SkillsRegistry
from ..computer_use.operator import DesktopOperator
from ..hud.ambient_hud import SilviOrb
from ..screen_vision import ActionOverlay, LiveScreenCapturer, ScreenAnalyzer
from ..visualizations.theme import (
    ACCENTS,
    AMBER,
    CYAN,
    INK,
    LINE,
    RED,
    STATE_LABELS,
    SUBTLE,
    SURFACE,
    TEAL,
    TEXT,
    VIOLET,
    qss,
)


def _card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    if title:
        lbl = QLabel(title)
        lbl.setObjectName("h2")
        lay.addWidget(lbl)
    return frame, lay


class AgentConstellationWidget(QWidget):
    """Visual telemetry graph showing discovered agents and active task rings."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._agents: list[Any] = []
        self._tasks: list[Any] = []
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, agents: list[Any], tasks: list[Any]) -> None:
        self._agents = list(agents)
        self._tasks = list(tasks)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(QColor("#0B1220"))
        p.setPen(QPen(QColor(LINE), 1.2))
        p.drawRoundedRect(rect, 12, 12)

        cx = rect.center().x()
        cy = rect.center().y() + 8
        rx = max(70.0, min(rect.width() * 0.34, 240.0))
        ry = max(55.0, min(rect.height() * 0.33, 82.0))

        # Concentric orbital guides
        for scale, alpha in ((0.45, 50), (0.75, 45), (1.0, 65)):
            guide_pen = QPen(QColor(LINE), 1.0, Qt.PenStyle.DashLine)
            c = QColor(CYAN)
            c.setAlpha(alpha)
            guide_pen.setColor(c)
            p.setPen(guide_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rx * scale, ry * scale)

        active_states = {
            TaskState.PENDING,
            TaskState.PLANNING,
            TaskState.RUNNING,
            TaskState.VERIFYING,
            TaskState.NEEDS_APPROVAL,
        }
        active_by_agent: dict[str, list[Any]] = {}
        total_active = 0
        for t in self._tasks:
            st = getattr(t, "state", None)
            if st in active_states:
                total_active += 1
                ag = getattr(t, "assigned_agent", "") or ""
                active_by_agent.setdefault(ag, []).append(t)

        ready_count = sum(1 for a in self._agents if getattr(a, "available", False))

        # Top telemetry header
        hdr_font = QFont("Segoe UI", 9)
        hdr_font.setBold(True)
        p.setFont(hdr_font)
        p.setPen(QColor(SUBTLE))
        p.drawText(
            QRectF(rect.left() + 14, rect.top() + 8, rect.width() - 28, 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"CONSTELLATION TELEMETRY  |  AGENTS READY: {ready_count}/{len(self._agents)}  |  ACTIVE TASKS: {total_active}",
        )

        # Central SILVI CORE hub
        hub_r = 26.0
        hub_glow = QColor(CYAN)
        hub_glow.setAlpha(45)
        p.setBrush(hub_glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), hub_r + 8, hub_r + 8)

        p.setBrush(QColor(SURFACE))
        p.setPen(QPen(QColor(CYAN), 2.2))
        p.drawEllipse(QPointF(cx, cy), hub_r, hub_r)

        hub_font = QFont("Segoe UI", 8.5)
        hub_font.setBold(True)
        p.setFont(hub_font)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(cx - hub_r, cy - hub_r, hub_r * 2, hub_r * 2), Qt.AlignmentFlag.AlignCenter, "SILVI\nCORE")

        if not self._agents:
            p.setPen(QColor(SUBTLE))
            p.drawText(
                QRectF(rect.left(), cy + hub_r + 14, rect.width(), 22),
                Qt.AlignmentFlag.AlignCenter,
                "No agents discovered yet",
            )
            p.end()
            return

        n = len(self._agents)
        node_r = 18.0
        for idx, agent in enumerate(self._agents):
            angle = -math.pi / 2.0 + (2.0 * math.pi * idx / max(1, n))
            nx = cx + rx * math.cos(angle)
            ny = cy + ry * math.sin(angle)

            name = getattr(agent, "name", f"agent-{idx}")
            available = bool(getattr(agent, "available", False))
            agent_tasks = active_by_agent.get(name, [])

            if agent_tasks:
                ring_color = QColor(AMBER)
                status_text = f"{len(agent_tasks)} ACTIVE"
            elif available:
                ring_color = QColor(TEAL)
                status_text = "READY"
            else:
                ring_color = QColor("#475569")
                status_text = "OFFLINE"

            # Spoke line from hub to agent node
            spoke_color = QColor(ring_color)
            spoke_color.setAlpha(150 if (available or agent_tasks) else 65)
            spoke_style = Qt.PenStyle.SolidLine if agent_tasks else Qt.PenStyle.DashLine
            p.setPen(QPen(spoke_color, 1.8 if agent_tasks else 1.1, spoke_style))
            p.drawLine(QPointF(cx, cy), QPointF(nx, ny))

            # Outer status halo
            if available or agent_tasks:
                halo = QColor(ring_color)
                halo.setAlpha(45)
                p.setBrush(halo)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(nx, ny), node_r + 6, node_r + 6)

            # Node body & status ring
            p.setBrush(QColor(SURFACE))
            p.setPen(QPen(ring_color, 2.2))
            p.drawEllipse(QPointF(nx, ny), node_r, node_r)

            # Active task mini-satellites around busy agent
            for t_idx in range(min(len(agent_tasks), 4)):
                t_ang = angle - 0.6 + t_idx * 0.4
                tx = nx + (node_r + 9) * math.cos(t_ang)
                ty = ny + (node_r + 9) * math.sin(t_ang)
                p.setBrush(QColor(CYAN))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(tx, ty), 3.5, 3.5)

            # Initials inside node
            initials = "".join(part[0].upper() for part in name.replace("-", " ").replace("_", " ").split()[:2]) or "AG"
            p.setFont(QFont("Segoe UI", 8.5, QFont.Weight.Bold))
            p.setPen(QColor(TEXT if available or agent_tasks else SUBTLE))
            p.drawText(QRectF(nx - node_r, ny - node_r, node_r * 2, node_r * 2), Qt.AlignmentFlag.AlignCenter, initials)

            # Agent label & status pill beneath node
            label_y = ny + node_r + 3
            p.setFont(QFont("Segoe UI", 8.5, QFont.Weight.DemiBold))
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(nx - 68, label_y, 136, 16), Qt.AlignmentFlag.AlignCenter, name[:18])

            p.setFont(QFont("Segoe UI", 7.5))
            p.setPen(ring_color)
            p.drawText(QRectF(nx - 68, label_y + 14, 136, 14), Qt.AlignmentFlag.AlignCenter, status_text)

        p.end()


class SilviCommandCenter(QMainWindow):
    """Unified futuristic Command Center + AI Focus Mode for SILVI."""

    send_text_requested = Signal(str)
    toggle_mute_requested = Signal()
    restart_voice_requested = Signal()
    settings_changed = Signal(dict)

    NAV_ITEMS = [
        ("Home", "home"),
        ("AI Focus", "focus"),
        ("Conversation", "chat"),
        ("Live Screen", "screen"),
        ("Projects", "projects"),
        ("Agents", "agents"),
        ("Mission Timeline", "tasks"),
        ("Memory", "memory"),
        ("Skills", "skills"),
        ("Computer Use", "desktop"),
        ("System Health", "health"),
        ("Settings", "settings"),
    ]

    def __init__(
        self,
        settings: dict[str, Any],
        projects: ProjectManager | None = None,
        supervisor: TaskSupervisor | None = None,
        memory: MemoryStore | None = None,
        skills: SkillsRegistry | None = None,
        desktop_op: DesktopOperator | None = None,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.projects = projects or ProjectManager(ago_enabled=bool(settings.get("ago_enabled", False)))
        self.supervisor = supervisor or TaskSupervisor()
        self.memory = memory or MemoryStore()
        self.skills = skills or SkillsRegistry()
        self.desktop_op = desktop_op or DesktopOperator()
        self.telemetry = TelemetrySampler()
        self.screen_capturer = LiveScreenCapturer(self.desktop_op.permissions, parent=self)
        self.action_overlay = ActionOverlay()
        self.screen_analyzer = ScreenAnalyzer(self.desktop_op.permissions, self.desktop_op)
        self._last_screen_image: QImage | None = None
        self._last_screen_ts: float | None = None

        self.voice_state = "standby"
        self.voice_latency_ms: float | None = None
        self._nav_buttons: dict[str, QPushButton] = {}

        self.setWindowTitle("SILVI — My Windows AI Assistant")
        self.resize(1160, 740)
        self.setMinimumSize(860, 560)
        self.setStyleSheet(qss(settings.get("theme_accent", "#35D7FF")))

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(218)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(14, 18, 14, 14)
        s_lay.setSpacing(6)

        brand = QLabel("SILVI")
        brand.setObjectName("h1")
        sub = QLabel("Windows AI Companion")
        sub.setObjectName("subtle")
        s_lay.addWidget(brand)
        s_lay.addWidget(sub)
        s_lay.addSpacing(8)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Jump to section... (Ctrl+K)")
        self.search_box.textChanged.connect(self._on_search_jump)
        s_lay.addWidget(self.search_box)
        s_lay.addSpacing(6)

        self.search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.search_shortcut.activated.connect(self._focus_search)

        for label, key in self.NAV_ITEMS:
            btn = QPushButton(label)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, k=key: self.show_page(k))
            self._nav_buttons[key] = btn
            s_lay.addWidget(btn)

        s_lay.addStretch(1)
        self.sidebar_status = QLabel("Status: STANDBY")
        self.sidebar_status.setObjectName("subtle")
        s_lay.addWidget(self.sidebar_status)
        outer.addWidget(sidebar)

        # Main stacked pages
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        self._pages: dict[str, QWidget] = {}
        self._build_home_page()
        self._build_focus_page()
        self._build_chat_page()
        self._build_screen_page()
        self._build_projects_page()
        self._build_agents_page()
        self._build_tasks_page()
        self._build_memory_page()
        self._build_skills_page()
        self._build_desktop_page()
        self._build_health_page()
        self._build_settings_page()

        self.screen_capturer.frame_ready.connect(self._on_screen_frame)
        self.screen_capturer.state_changed.connect(self._on_screen_state_changed)
        self.screen_capturer.error_occurred.connect(self._on_screen_error)

        self.show_page("focus" if settings.get("ui_mode") == "AI_FOCUS" else "home")

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._periodic_refresh)
        self.refresh_timer.start(2500)

    def show_page(self, key: str) -> None:
        if key not in self._pages:
            return
        for k, btn in self._nav_buttons.items():
            btn.setChecked(k == key)
        self.stack.setCurrentWidget(self._pages[key])
        self._refresh_page(key)

    def _focus_search(self) -> None:
        self.search_box.setFocus()
        self.search_box.selectAll()

    def _on_search_jump(self, text: str) -> None:
        q = text.strip().lower()
        if not q:
            return
        for label, key in self.NAV_ITEMS:
            if q in label.lower() or q in key.lower():
                self.show_page(key)
                break

    def set_voice_state(self, state: str, jobs_active: int = 0) -> None:
        self.voice_state = state
        self.sidebar_status.setText(f"Status: {STATE_LABELS.get(state, state.upper())}")
        self.home_orb.set_state(state, jobs_active)
        self.focus_orb.set_state(state, jobs_active)

    def push_level(self, value: float) -> None:
        self.home_orb.push_level(value)
        self.focus_orb.push_level(value)

    def append_transcript(self, speaker: str, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {speaker}: {text}"
        self.chat_log.append(line)
        self.focus_log.append(line)

    # ---- Pages ----
    def _add_page(self, key: str) -> QVBoxLayout:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("page")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(16)
        scroll.setWidget(inner)
        self._pages[key] = scroll
        self.stack.addWidget(scroll)
        return lay

    def _build_home_page(self) -> None:
        lay = self._add_page("home")
        hdr = QLabel("SILVI Command Center")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)

        top_row = QHBoxLayout()
        orb_card, orb_lay = _card("Active Companion")
        self.home_orb = SilviOrb(self.settings)
        orb_lay.addWidget(self.home_orb, 1)
        btn_row = QHBoxLayout()
        b_mute = QPushButton("Mute / Unmute Mic")
        b_mute.clicked.connect(self.toggle_mute_requested.emit)
        b_focus = QPushButton("Open AI Focus")
        b_focus.setObjectName("primary")
        b_focus.clicked.connect(lambda: self.show_page("focus"))
        btn_row.addWidget(b_mute)
        btn_row.addWidget(b_focus)
        orb_lay.addLayout(btn_row)
        top_row.addWidget(orb_card, 1)

        info_card, info_lay = _card("Live Overview")
        self.home_summary = QLabel("Loading real runtime state...")
        self.home_summary.setWordWrap(True)
        info_lay.addWidget(self.home_summary)
        b_restart = QPushButton("Restart Voice Session")
        b_restart.clicked.connect(self.restart_voice_requested.emit)
        info_lay.addWidget(b_restart)
        info_lay.addStretch(1)
        top_row.addWidget(info_card, 1)
        lay.addLayout(top_row)
        lay.addStretch(1)

    def _build_focus_page(self) -> None:
        lay = self._add_page("focus")
        hdr = QLabel("AI Focus Mode")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        self.focus_orb = SilviOrb(self.settings)
        self.focus_orb.setMinimumHeight(230)
        lay.addWidget(self.focus_orb)

        self.focus_log = QTextEdit()
        self.focus_log.setReadOnly(True)
        self.focus_log.setPlaceholderText("Live voice & text conversation appears here...")
        lay.addWidget(self.focus_log, 1)

        row = QHBoxLayout()
        self.focus_input = QLineEdit()
        self.focus_input.setPlaceholderText("Ask SILVI in Hindi, Hinglish, or English...")
        self.focus_input.returnPressed.connect(lambda: self._submit_input(self.focus_input))
        send_btn = QPushButton("Send")
        send_btn.setObjectName("primary")
        send_btn.clicked.connect(lambda: self._submit_input(self.focus_input))
        mute_btn = QPushButton("Mute")
        mute_btn.clicked.connect(self.toggle_mute_requested.emit)
        row.addWidget(self.focus_input, 1)
        row.addWidget(send_btn)
        row.addWidget(mute_btn)
        lay.addLayout(row)

    def _build_chat_page(self) -> None:
        lay = self._add_page("chat")
        hdr = QLabel("Conversation")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        self.chat_log = QTextEdit()
        self.chat_log.setReadOnly(True)
        lay.addWidget(self.chat_log, 1)
        row = QHBoxLayout()
        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("Type a message or command for SILVI...")
        self.chat_input.returnPressed.connect(lambda: self._submit_input(self.chat_input))
        b = QPushButton("Send")
        b.setObjectName("primary")
        b.clicked.connect(lambda: self._submit_input(self.chat_input))
        row.addWidget(self.chat_input, 1)
        row.addWidget(b)
        lay.addLayout(row)

    def _submit_input(self, box: QLineEdit) -> None:
        txt = box.text().strip()
        if not txt:
            return
        box.clear()
        self.append_transcript("You", txt)
        self.send_text_requested.emit(txt)

    def _build_screen_page(self) -> None:
        lay = self._add_page("screen")
        hdr_row = QHBoxLayout()
        hdr = QLabel("Live Screen & Visual Vision")
        hdr.setObjectName("h1")
        hdr_row.addWidget(hdr)
        hdr_row.addStretch(1)

        self.screen_privacy_badge = QLabel("CAPTURE: OFF")
        self.screen_privacy_badge.setStyleSheet(
            f"background: {SURFACE}; color: {SUBTLE}; border: 1px solid {LINE}; "
            "border-radius: 8px; padding: 5px 12px; font-weight: 700;"
        )
        hdr_row.addWidget(self.screen_privacy_badge)
        lay.addLayout(hdr_row)

        ctrl_card, ctrl_lay = _card("Capture Controls")
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Monitor:"))
        self.cmb_monitor = QComboBox()
        row1.addWidget(self.cmb_monitor, 2)

        row1.addWidget(QLabel("FPS:"))
        self.cmb_fps = QComboBox()
        for fps_val in (2, 5, 10):
            self.cmb_fps.addItem(f"{fps_val} FPS", fps_val)
        self.cmb_fps.setCurrentIndex(1)  # 5 FPS default
        row1.addWidget(self.cmb_fps)

        self.btn_screen_start = QPushButton("Start")
        self.btn_screen_start.setObjectName("primary")
        self.btn_screen_start.clicked.connect(self._start_screen_capture)

        self.btn_screen_pause = QPushButton("Pause")
        self.btn_screen_pause.setEnabled(False)
        self.btn_screen_pause.clicked.connect(self.screen_capturer.pause)

        self.btn_screen_resume = QPushButton("Resume")
        self.btn_screen_resume.setEnabled(False)
        self.btn_screen_resume.clicked.connect(self.screen_capturer.resume)

        self.btn_screen_stop = QPushButton("Stop")
        self.btn_screen_stop.setObjectName("danger")
        self.btn_screen_stop.setEnabled(False)
        self.btn_screen_stop.clicked.connect(self.screen_capturer.stop)

        row1.addWidget(self.btn_screen_start)
        row1.addWidget(self.btn_screen_pause)
        row1.addWidget(self.btn_screen_resume)
        row1.addWidget(self.btn_screen_stop)
        ctrl_lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.chk_action_overlay = QCheckBox("Show Visual Action Overlay")
        self.chk_action_overlay.setChecked(False)
        self.chk_action_overlay.toggled.connect(self._on_action_overlay_toggled)
        row2.addWidget(self.chk_action_overlay)
        row2.addStretch(1)
        self.screen_ts_label = QLabel("Last frame: --")
        self.screen_ts_label.setObjectName("subtle")
        row2.addWidget(self.screen_ts_label)
        ctrl_lay.addLayout(row2)
        lay.addWidget(ctrl_card)

        preview_card, preview_lay = _card("Live Preview")
        self.screen_preview = QLabel("Live screen preview is off. Click Start or Capture Screenshot.")
        self.screen_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.screen_preview.setMinimumSize(640, 320)
        self.screen_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.screen_preview.setStyleSheet(
            f"background: {INK}; border: 1px solid {LINE}; border-radius: 10px; color: {SUBTLE};"
        )
        preview_lay.addWidget(self.screen_preview, 1)
        lay.addWidget(preview_card, 1)

        ai_card, ai_lay = _card("Screenshot & AI Vision Analysis")
        ai_row = QHBoxLayout()
        self.btn_capture_shot = QPushButton("Capture Screenshot")
        self.btn_capture_shot.clicked.connect(self._capture_single_screenshot)
        self.screen_question_input = QLineEdit()
        self.screen_question_input.setPlaceholderText("Ask SILVI about what is on screen...")
        self.screen_question_input.returnPressed.connect(self._analyze_screen_question)
        self.btn_screen_analyze = QPushButton("Analyze Screen")
        self.btn_screen_analyze.setObjectName("primary")
        self.btn_screen_analyze.clicked.connect(self._analyze_screen_question)
        ai_row.addWidget(self.btn_capture_shot)
        ai_row.addWidget(self.screen_question_input, 1)
        ai_row.addWidget(self.btn_screen_analyze)
        ai_lay.addLayout(ai_row)

        self.chk_cloud_vision = QCheckBox("Authorize cloud vision analysis")
        self.chk_cloud_vision.setChecked(False)
        ai_lay.addWidget(self.chk_cloud_vision)

        self.screen_analysis_output = QTextEdit()
        self.screen_analysis_output.setReadOnly(True)
        self.screen_analysis_output.setMaximumHeight(140)
        self.screen_analysis_output.setPlaceholderText(
            "Local Win32 inspection facts and authorized cloud vision answers appear here..."
        )
        ai_lay.addWidget(self.screen_analysis_output)
        lay.addWidget(ai_card)

        self._refresh_monitors()

    def _refresh_monitors(self) -> None:
        current_idx = self.cmb_monitor.currentData()
        self.cmb_monitor.clear()
        monitors = self.screen_capturer.list_monitors()
        if not monitors:
            self.cmb_monitor.addItem("Display 1 (default)", 0)
            return
        for m in monitors:
            tag = " [Primary]" if m.get("primary") else ""
            label = f"Display {m['index'] + 1}: {m['name']} ({m['width']}x{m['height']}){tag}"
            self.cmb_monitor.addItem(label, m["index"])
        if current_idx is not None:
            pos = self.cmb_monitor.findData(current_idx)
            if pos >= 0:
                self.cmb_monitor.setCurrentIndex(pos)

    def _start_screen_capture(self) -> None:
        mon_idx = self.cmb_monitor.currentData()
        fps_val = self.cmb_fps.currentData() or 5
        self.screen_capturer.start(monitor_index=int(mon_idx or 0), fps=int(fps_val))

    def _capture_single_screenshot(self) -> None:
        mon_idx = int(self.cmb_monitor.currentData() or 0)
        img, ts = self.screen_capturer.grab_once(monitor_index=mon_idx)
        if img is not None:
            self._on_screen_frame(img, ts)

    def _on_screen_frame(self, img: QImage, ts: float) -> None:
        self._last_screen_image = img
        self._last_screen_ts = ts
        target_size = self.screen_preview.contentsRect().size()
        if target_size.width() < 320 or target_size.height() < 180:
            target_size = self.screen_preview.minimumSize()
        pix = QPixmap.fromImage(img).scaled(
            target_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.screen_preview.setPixmap(pix)
        stamp = datetime.fromtimestamp(ts).strftime("%H:%M:%S.%f")[:-3]
        self.screen_ts_label.setText(f"Last frame: {stamp} ({img.width()}x{img.height()})")
        if self.chk_action_overlay.isChecked():
            self._update_action_overlay()

    def _on_screen_state_changed(self, state: str) -> None:
        is_running = state == "running"
        is_paused = state == "paused"
        self.btn_screen_start.setEnabled(state == "stopped")
        self.btn_screen_pause.setEnabled(is_running)
        self.btn_screen_resume.setEnabled(is_paused)
        self.btn_screen_stop.setEnabled(is_running or is_paused)
        if is_running:
            self.screen_privacy_badge.setText("LIVE CAPTURE ACTIVE")
            self.screen_privacy_badge.setStyleSheet(
                f"background: #3B1219; color: {RED}; border: 1px solid {RED}; "
                "border-radius: 8px; padding: 5px 12px; font-weight: 700;"
            )
        elif is_paused:
            self.screen_privacy_badge.setText("CAPTURE: PAUSED")
            self.screen_privacy_badge.setStyleSheet(
                f"background: #2C220B; color: {AMBER}; border: 1px solid {AMBER}; "
                "border-radius: 8px; padding: 5px 12px; font-weight: 700;"
            )
        else:
            self.screen_privacy_badge.setText("CAPTURE: OFF")
            self.screen_privacy_badge.setStyleSheet(
                f"background: {SURFACE}; color: {SUBTLE}; border: 1px solid {LINE}; "
                "border-radius: 8px; padding: 5px 12px; font-weight: 700;"
            )

    def _on_screen_error(self, msg: str) -> None:
        self.screen_ts_label.setText(f"Capture error: {msg}")

    def _selected_or_active_window(self):
        if hasattr(self, "win_table"):
            row = self.win_table.currentRow()
            if row >= 0:
                title_item = self.win_table.item(row, 1)
                if title_item and title_item.text().strip():
                    low = title_item.text().strip().lower()
                    for w in self.desktop_op.list_windows():
                        if low == w.title.lower():
                            return w
        return self.desktop_op.get_active_window()

    def _on_action_overlay_toggled(self, checked: bool) -> None:
        if checked:
            self._update_action_overlay()
        else:
            self.action_overlay.clear()

    def _update_action_overlay(self) -> None:
        win = self._selected_or_active_window()
        if win is None:
            self.action_overlay.clear()
            return
        l, t, r, b = win.rect
        w, h = max(1, r - l), max(1, b - t)
        self.action_overlay.highlight_rect(l, t, w, h, label=win.title[:40], color=CYAN, duration_ms=0)

    def _analyze_screen_question(self) -> None:
        question = self.screen_question_input.text().strip() or "Describe the active window and visible elements."
        if self._last_screen_image is None:
            self._capture_single_screenshot()
        img_bytes = b""
        if self._last_screen_image is not None:
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            self._last_screen_image.save(buf, "PNG")
            buf.close()
            img_bytes = bytes(ba.data())

        win = self._selected_or_active_window()
        visible_title = win.title if win else ""
        res = self.screen_analyzer.analyze(
            image_bytes=img_bytes,
            question=question,
            visible_window=visible_title,
            cloud_authorized=self.chk_cloud_vision.isChecked(),
        )
        facts = res.get("local_facts") or {}
        win_info = facts.get("window") or {}
        ctrls = facts.get("controls") or []
        lines = [
            f"Question: {question}",
            f"Window: {win_info.get('title', 'None')} | Local Controls Inspected: {len(ctrls)}",
            f"Cloud Vision Used: {'Yes' if res.get('cloud_used') else 'No'}",
        ]
        if res.get("message"):
            lines.append(f"Status: {res['message']}")
        if res.get("answer") and res.get("answer") != res.get("message"):
            lines.append(f"\nAnswer:\n{res['answer']}")
        self.screen_analysis_output.setPlainText("\n".join(lines))

    def _build_projects_page(self) -> None:
        lay = self._add_page("projects")
        hdr = QLabel("Projects")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)

        add_card, add_lay = _card("Register Project")
        r = QHBoxLayout()
        self.proj_name = QLineEdit()
        self.proj_name.setPlaceholderText("Project name (e.g. Short Course Studio)")
        self.proj_dir = QLineEdit()
        self.proj_dir.setPlaceholderText("Local folder path")
        b_add = QPushButton("Add Project")
        b_add.setObjectName("primary")
        b_add.clicked.connect(self._add_project)
        r.addWidget(self.proj_name, 1)
        r.addWidget(self.proj_dir, 2)
        r.addWidget(b_add)
        add_lay.addLayout(r)
        lay.addWidget(add_card)

        self.proj_table = QTableWidget(0, 4)
        self.proj_table.setHorizontalHeaderLabels(["ID", "Name", "Root Dir", "Status"])
        self.proj_table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.proj_table, 1)

        ctrl = QHBoxLayout()
        b_pause = QPushButton("Pause Active")
        b_pause.clicked.connect(lambda: (self.projects.control("pause"), self._refresh_projects()))
        b_cont = QPushButton("Continue Active")
        b_cont.clicked.connect(lambda: (self.projects.control("continue"), self._refresh_projects()))
        ctrl.addWidget(b_pause)
        ctrl.addWidget(b_cont)
        ctrl.addStretch(1)
        lay.addLayout(ctrl)

    def _add_project(self) -> None:
        name = self.proj_name.text().strip()
        root = self.proj_dir.text().strip()
        if not name or not root:
            return
        pid = name.lower().replace(" ", "-")[:24]
        self.projects.add_project(pid, name, root)
        self.projects.set_active_project(pid)
        self.proj_name.clear()
        self.proj_dir.clear()
        self._refresh_projects()

    def _build_agents_page(self) -> None:
        lay = self._add_page("agents")
        hdr = QLabel("Agent Constellation")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        self.agent_constellation = AgentConstellationWidget()
        lay.addWidget(self.agent_constellation)
        self.agents_table = QTableWidget(0, 4)
        self.agents_table.setHorizontalHeaderLabels(["Agent", "Available", "Capabilities", "Cost Tier"])
        self.agents_table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.agents_table, 1)

    def _build_tasks_page(self) -> None:
        lay = self._add_page("tasks")
        hdr = QLabel("Mission Timeline")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        self.tasks_table = QTableWidget(0, 5)
        self.tasks_table.setHorizontalHeaderLabels(["Job ID", "Title", "Agent", "State", "Checkpoint"])
        self.tasks_table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.tasks_table, 1)

    def _build_memory_page(self) -> None:
        lay = self._add_page("memory")
        hdr = QLabel("Semantic Memory")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        r = QHBoxLayout()
        self.mem_input = QLineEdit()
        self.mem_input.setPlaceholderText("Add a verified user preference or fact...")
        b_add = QPushButton("Save Memory")
        b_add.setObjectName("primary")
        b_add.clicked.connect(self._add_memory)
        r.addWidget(self.mem_input, 1)
        r.addWidget(b_add)
        lay.addLayout(r)
        self.mem_table = QTableWidget(0, 3)
        self.mem_table.setHorizontalHeaderLabels(["ID", "Category", "Content"])
        self.mem_table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.mem_table, 1)

    def _add_memory(self) -> None:
        txt = self.mem_input.text().strip()
        if not txt:
            return
        self.memory.add(txt, category="fact", verified=True)
        self.mem_input.clear()
        self._refresh_memory()

    def _build_skills_page(self) -> None:
        lay = self._add_page("skills")
        hdr = QLabel("Skills & Integrations")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        self.skills_table = QTableWidget(0, 4)
        self.skills_table.setHorizontalHeaderLabels(["Skill", "Category", "Permission", "Enabled"])
        self.skills_table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.skills_table, 1)

    def _build_desktop_page(self) -> None:
        lay = self._add_page("desktop")
        hdr = QLabel("Windows Computer Use")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        b_ref = QPushButton("Refresh Open Windows")
        b_ref.clicked.connect(self._refresh_desktop)
        lay.addWidget(b_ref)
        self.win_table = QTableWidget(0, 3)
        self.win_table.setHorizontalHeaderLabels(["HWND", "Title", "Class"])
        self.win_table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.win_table, 1)

    def _build_health_page(self) -> None:
        lay = self._add_page("health")
        hdr = QLabel("System Health & Telemetry")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)
        card, c_lay = _card("Live Hardware Metrics")
        self.health_label = QLabel("Sampling...")
        self.health_label.setWordWrap(True)
        c_lay.addWidget(self.health_label)
        lay.addWidget(card)
        lay.addStretch(1)

    def _build_settings_page(self) -> None:
        lay = self._add_page("settings")
        hdr = QLabel("Settings & Permissions")
        hdr.setObjectName("h1")
        lay.addWidget(hdr)

        card, c_lay = _card("Appearance & Graphics")
        self.cmb_profile = QComboBox()
        self.cmb_profile.addItems(list(GRAPHICS_PROFILES))
        self.cmb_profile.setCurrentText(self.settings.get("graphics_profile", "BALANCED"))
        c_lay.addWidget(QLabel("Graphics Profile (ECO / BALANCED / CINEMATIC)"))
        c_lay.addWidget(self.cmb_profile)

        self.cmb_hud = QComboBox()
        self.cmb_hud.addItems(["always", "auto", "hidden"])
        self.cmb_hud.setCurrentText(self.settings.get("hud_mode", "always"))
        c_lay.addWidget(QLabel("Ambient HUD Mode"))
        c_lay.addWidget(self.cmb_hud)

        self.cmb_accent = QComboBox()
        for name in ACCENTS:
            self.cmb_accent.addItem(name, ACCENTS[name])
        c_lay.addWidget(QLabel("Accent Color"))
        c_lay.addWidget(self.cmb_accent)

        self.chk_reduced = QCheckBox("Reduced Motion Mode")
        self.chk_reduced.setChecked(bool(self.settings.get("reduced_motion", False)))
        c_lay.addWidget(self.chk_reduced)

        self.chk_ago = QCheckBox("Enable Optional AGO Project Adapter")
        self.chk_ago.setChecked(bool(self.settings.get("ago_enabled", False)))
        c_lay.addWidget(self.chk_ago)

        b_save = QPushButton("Save Settings")
        b_save.setObjectName("primary")
        b_save.clicked.connect(self._save_settings)
        c_lay.addWidget(b_save)
        lay.addWidget(card)
        lay.addStretch(1)

    def _save_settings(self) -> None:
        self.settings["graphics_profile"] = self.cmb_profile.currentText()
        self.settings["hud_mode"] = self.cmb_hud.currentText()
        self.settings["theme_accent"] = self.cmb_accent.currentData() or "#35D7FF"
        self.settings["reduced_motion"] = self.chk_reduced.isChecked()
        self.settings["ago_enabled"] = self.chk_ago.isChecked()
        self.projects.ago_enabled = self.settings["ago_enabled"]
        save_config(self.settings)
        self.setStyleSheet(qss(self.settings["theme_accent"]))
        self.settings_changed.emit(self.settings)
        QMessageBox.information(self, "SILVI Settings", "Settings saved.")

    # ---- Refreshers ----
    def _periodic_refresh(self) -> None:
        if not self.isVisible():
            return
        cur = self.stack.currentWidget()
        for k, w in self._pages.items():
            if w is cur:
                self._refresh_page(k)
                break

    def _refresh_page(self, key: str) -> None:
        if key == "home":
            projs = self.projects.list_projects()
            tasks = self.supervisor.list_tasks()
            snap = self.telemetry.snapshot(self.voice_latency_ms)
            mem = snap.get("memory", {})
            self.home_summary.setText(
                f"Voice State: {STATE_LABELS.get(self.voice_state, self.voice_state)}\n"
                f"Projects: {len(projs)} | Tasks: {len(tasks)}\n"
                f"CPU: {snap.get('cpu_percent')}% | RAM: {mem.get('used_gb', '?')}/{mem.get('total_gb', '?')} GB"
            )
        elif key == "screen":
            self._refresh_monitors()
            if self.chk_action_overlay.isChecked():
                self._update_action_overlay()
        elif key == "projects":
            self._refresh_projects()
        elif key == "agents":
            agents = self.supervisor.router.discover()
            tasks = self.supervisor.list_tasks()
            self.agent_constellation.set_data(agents, tasks)
            self.agents_table.setRowCount(len(agents))
            for i, a in enumerate(agents):
                self.agents_table.setItem(i, 0, QTableWidgetItem(a.name))
                self.agents_table.setItem(i, 1, QTableWidgetItem("Ready" if a.available else "Not Installed"))
                self.agents_table.setItem(i, 2, QTableWidgetItem(", ".join(a.strengths)))
                self.agents_table.setItem(i, 3, QTableWidgetItem(a.cost_tier))
        elif key == "tasks":
            tasks = self.supervisor.list_tasks()
            self.tasks_table.setRowCount(len(tasks))
            for i, t in enumerate(tasks):
                self.tasks_table.setItem(i, 0, QTableWidgetItem(t.id))
                self.tasks_table.setItem(i, 1, QTableWidgetItem(t.title))
                self.tasks_table.setItem(i, 2, QTableWidgetItem(t.assigned_agent))
                self.tasks_table.setItem(i, 3, QTableWidgetItem(t.state.value))
                self.tasks_table.setItem(i, 4, QTableWidgetItem(t.checkpoint))
        elif key == "memory":
            self._refresh_memory()
        elif key == "skills":
            skills = self.skills.list_skills()
            self.skills_table.setRowCount(len(skills))
            for i, s in enumerate(skills):
                self.skills_table.setItem(i, 0, QTableWidgetItem(s.name))
                self.skills_table.setItem(i, 1, QTableWidgetItem(s.category))
                self.skills_table.setItem(i, 2, QTableWidgetItem(s.permission_level.value))
                self.skills_table.setItem(i, 3, QTableWidgetItem("Enabled" if s.enabled else "Disabled"))
        elif key == "desktop":
            self._refresh_desktop()
        elif key == "health":
            snap = self.telemetry.snapshot(self.voice_latency_ms)
            mem = snap.get("memory", {})
            gpu = snap.get("gpu")
            gpu_txt = (
                f"{gpu['name']} | Util: {gpu['util_percent']}% | VRAM: {gpu['vram_used_mb']}/{gpu['vram_total_mb']} MB | {gpu['temp_c']}°C"
                if gpu
                else "No NVIDIA telemetry detected"
            )
            self.health_label.setText(
                f"PID: {snap['pid']}\n"
                f"CPU Usage: {snap.get('cpu_percent')}%\n"
                f"RAM: {mem.get('used_gb', '?')} / {mem.get('total_gb', '?')} GB ({mem.get('percent', '?')}%)\n"
                f"GPU: {gpu_txt}\n"
                f"Voice Latency: {snap.get('voice_latency_ms') or 'N/A'}"
            )

    def _refresh_projects(self) -> None:
        projs = self.projects.list_projects()
        self.proj_table.setRowCount(len(projs))
        for i, p in enumerate(projs):
            self.proj_table.setItem(i, 0, QTableWidgetItem(p.id))
            self.proj_table.setItem(i, 1, QTableWidgetItem(p.name))
            self.proj_table.setItem(i, 2, QTableWidgetItem(p.root_dir))
            self.proj_table.setItem(i, 3, QTableWidgetItem(p.status))

    def _refresh_memory(self) -> None:
        items = self.memory.search(limit=50)
        self.mem_table.setRowCount(len(items))
        for i, m in enumerate(items):
            self.mem_table.setItem(i, 0, QTableWidgetItem(m.id))
            self.mem_table.setItem(i, 1, QTableWidgetItem(m.category))
            self.mem_table.setItem(i, 2, QTableWidgetItem(m.content))

    def _refresh_desktop(self) -> None:
        wins = self.desktop_op.list_windows()[:40]
        self.win_table.setRowCount(len(wins))
        for i, w in enumerate(wins):
            self.win_table.setItem(i, 0, QTableWidgetItem(str(w.hwnd)))
            self.win_table.setItem(i, 1, QTableWidgetItem(w.title))
            self.win_table.setItem(i, 2, QTableWidgetItem(w.class_name))

    def closeEvent(self, event) -> None:  # noqa: N802
        self.screen_capturer.stop()
        self.action_overlay.clear()
        super().closeEvent(event)
