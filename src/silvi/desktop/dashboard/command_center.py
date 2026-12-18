"""SILVI Command Center & AI Focus Mode (PySide6)."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer, Signal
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
from ..visualizations.theme import ACCENTS, STATE_LABELS, qss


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
        self.search_box.setPlaceholderText("Jump to section...")
        self.search_box.textChanged.connect(self._on_search_jump)
        s_lay.addWidget(self.search_box)
        s_lay.addSpacing(6)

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
        self._build_projects_page()
        self._build_agents_page()
        self._build_tasks_page()
        self._build_memory_page()
        self._build_skills_page()
        self._build_desktop_page()
        self._build_health_page()
        self._build_settings_page()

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
        elif key == "projects":
            self._refresh_projects()
        elif key == "agents":
            agents = self.supervisor.router.discover()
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
