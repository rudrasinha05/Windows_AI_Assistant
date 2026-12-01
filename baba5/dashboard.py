"""The full dashboard, opened only from the tray. Everything here reads state the App already holds;
the only slow-ish thing (listing audio devices) happens when Settings opens, not per frame."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QKeySequenceEdit, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .hud import Orb, display_state
from .ui_theme import ACCENTS, STATE_COLORS, STATE_LABELS, SUBTLE, qss

VOICES = ['Aoede', 'Kore', 'Leda', 'Zephyr', 'Callirrhoe', 'Autonoe', 'Despina', 'Sulafat', 'Puck', 'Charon']
STATUS_TEXT = {'queued': 'Waiting', 'running': 'Working', 'done': 'Done', 'failed': 'Failed', 'cancelled': 'Stopped'}
STATUS_COLOR = {'queued': SUBTLE, 'running': STATE_COLORS['working'], 'done': '#5BE3A1', 'failed': '#FF6B7A',
                'cancelled': SUBTLE}


def label(text='', name=None, wrap=False) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def card(*widgets, spacing=8) -> QFrame:
    f = QFrame()
    f.setObjectName('card')
    lay = QVBoxLayout(f)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(spacing)
    for w in widgets:
        lay.addWidget(w) if isinstance(w, QWidget) else lay.addLayout(w)
    return f


def page(title: str, intro: str = '') -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    w.setObjectName('page')
    lay = QVBoxLayout(w)
    lay.setContentsMargins(32, 28, 32, 28)
    lay.setSpacing(14)
    lay.addWidget(label(title, 'h1'))
    if intro:
        lay.addWidget(label(intro, 'subtle', wrap=True))
    return w, lay


class Bubble(QLabel):
    def __init__(self, who: str, text: str):
        super().__init__(text)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setMaximumWidth(560)
        self.setMinimumWidth(min(560, self.fontMetrics().horizontalAdvance(text) + 52))
        if who == 'user':
            self.setStyleSheet('background:#13213D;border:1px solid #1D2C4C;border-radius:12px;padding:9px 13px;')
        elif who == 'baba':
            self.setStyleSheet('background:rgba(62,230,244,0.10);border:1px solid rgba(62,230,244,0.35);'
                               'border-radius:12px;padding:9px 13px;')
        else:
            self.setStyleSheet(f'color:{SUBTLE};font-size:9pt;padding:2px 4px;')


class Dashboard(QWidget):
    cancel_job = Signal(int)
    submit_job = Signal(str, bool)
    submit_text = Signal(str)
    toggle_mute = Signal()
    save_settings = Signal(dict)
    ago_status_ready = Signal(str)

    def __init__(self, app_state):
        super().__init__(None)
        self.s = app_state                          # the App: settings, jobs, conversation, approvals, status
        self.setObjectName('root')
        self.setWindowTitle('BABA')
        self.resize(1120, 740)
        self.setMinimumSize(900, 600)
        self.setStyleSheet(qss(ACCENTS.get(self.s.settings.get('accent', 'Cyan'), '#3EE6F4')))
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QWidget()
        side.setObjectName('sidebar')
        side.setFixedWidth(212)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 22, 14, 18)
        sl.setSpacing(4)
        brand = label('BABA', 'h1')
        brand.setContentsMargins(10, 0, 0, 2)
        sl.addWidget(brand)
        tag = label('your voice assistant', 'subtle')
        tag.setContentsMargins(10, 0, 0, 18)
        sl.addWidget(tag)
        self.stack = QStackedWidget()
        self.nav = QButtonGroup(self)
        self.pages = {}
        for name, build in (('Home', self._home), ('Conversation', self._conversation), ('Tasks', self._tasks),
                            ('Apps & Connections', self._connections),
                            ('Approvals', self._approvals), ('Agents & projects', self._agents),
                            ('Settings', self._settings)):
            b = QPushButton(name.replace('&', '&&'))
            b.setObjectName('nav')
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav.addButton(b)
            sl.addWidget(b)
            w = build()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(w)
            scroll.viewport().setObjectName('page')
            self.pages[name] = (b, self.stack.addWidget(scroll))
            b.clicked.connect(lambda _=False, n=name: self.show_page(n))
        sl.addStretch(1)
        self.privacy = label('', 'subtle', wrap=True)
        sl.addWidget(self.privacy)
        root.addWidget(side)
        root.addWidget(self.stack, 1)
        self.ago_status_ready.connect(lambda t: self.ago_text.setText(t))
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._refresh_tasks)
        self.show_page('Home')
        self.refresh_all()

    # ---- window ------------------------------------------------------------------------------------------
    def showEvent(self, e):
        super().showEvent(e)
        self.clock.start(1000)
        if os.name == 'nt':                          # dark title bar to match
            import ctypes
            v = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(int(self.winId()), 20, ctypes.byref(v), 4)

    def hideEvent(self, e):
        self.clock.stop()
        super().hideEvent(e)

    def closeEvent(self, e):                         # closing only hides; BABA keeps running in the tray
        e.ignore()
        self.hide()

    def show_page(self, name: str):
        b, idx = self.pages[name]
        b.setChecked(True)
        self.stack.setCurrentIndex(idx)
        if name == 'Apps & Connections':
            self.connections_page.refresh()
        if name == 'Settings':
            self._load_settings()
        if name.startswith('Agents'):
            self.refresh_ago()

    def refresh_ago(self):
        import threading

        def work():
            try:
                from . import ago_loop
                text = ago_loop.spoken_status(ago_loop.Loop())
            except Exception as exc:  # noqa: BLE001
                text = f'AGO loop not available: {exc}'
            self.ago_status_ready.emit(text)
        threading.Thread(target=work, daemon=True).start()

    def _ago_control(self, action: str):
        from . import ago_loop
        try:
            msg = ago_loop.control(action)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
        self.ago_text.setText(msg)
        QTimer.singleShot(1500, self.refresh_ago)

    # ---- pages -------------------------------------------------------------------------------------------
    def _home(self):
        w, lay = page('Home')
        top = QHBoxLayout()
        top.setSpacing(18)
        left = QVBoxLayout()
        self.orb = Orb()
        self.orb.setMinimumSize(340, 340)
        left.addWidget(self.orb, 1)
        self.state_big = label('', 'h2')
        self.state_big.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        left.addWidget(self.state_big)
        self.state_hint = label('', 'subtle', wrap=True)
        self.state_hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        left.addWidget(self.state_hint)
        row = QHBoxLayout()
        self.mute_btn = QPushButton('Pause microphone')
        self.mute_btn.clicked.connect(self.toggle_mute.emit)
        row.addStretch(1)
        row.addWidget(self.mute_btn)
        row.addStretch(1)
        left.addLayout(row)
        top.addLayout(left, 3)
        right = QVBoxLayout()
        right.setSpacing(14)
        self.home_jobs = label('', wrap=True)
        right.addWidget(card(label('Running now', 'h2'), self.home_jobs))
        self.home_last = label('', wrap=True)
        right.addWidget(card(label('Last exchange', 'h2'), self.home_last))
        self.home_conn = label('', 'subtle', wrap=True)
        right.addWidget(card(label('Connection', 'h2'), self.home_conn))
        right.addStretch(1)
        top.addLayout(right, 2)
        lay.addLayout(top, 1)
        return w

    def _conversation(self):
        w, lay = page('Conversation', 'What you said and what BABA answered in this session, as Gemini heard it.')
        self.conv_box = QVBoxLayout()
        self.conv_box.setSpacing(8)
        self.conv_box.addStretch(1)
        holder = QWidget()
        holder.setLayout(self.conv_box)
        lay.addWidget(holder, 1)
        row = QHBoxLayout()
        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText('Talk to BABA by text, e.g. Zomato par restaurants dikhao')
        send = QPushButton('Send to BABA')
        def submit():
            text = self.chat_input.text().strip()
            if text:
                self.submit_text.emit(text)
                self.chat_input.clear()
        self.chat_input.returnPressed.connect(submit)
        send.clicked.connect(submit)
        row.addWidget(self.chat_input, 1)
        row.addWidget(send)
        lay.addLayout(row)
        self._conv_count = 0
        return w

    def _tasks(self):
        w, lay = page('Tasks', 'Hermes does the slow work in the background. Two jobs run at a time; the rest wait. '
                               'BABA tells you the result by voice when a job finishes.')
        row = QHBoxLayout()
        self.task_input = QLineEdit()
        self.task_input.setPlaceholderText('Give Hermes a job, e.g. "Downloads folder me kitni PDF hain?"')
        self.task_input.returnPressed.connect(self._submit)
        self.task_ok = QCheckBox('Allowed to change things')
        self.task_ok.setToolTip('Same as saying "haan" to BABA. Without it Hermes may only look and read.')
        go = QPushButton('Start job')
        go.setObjectName('primary')
        go.clicked.connect(self._submit)
        row.addWidget(self.task_input, 1)
        row.addWidget(self.task_ok)
        row.addWidget(go)
        lay.addLayout(row)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['#', 'Job', 'Status', 'Time', 'Result', ''])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setWordWrap(True)
        h = self.table.horizontalHeader()
        for i, mode in enumerate([QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.Stretch,
                                  QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.ResizeToContents,
                                  QHeaderView.ResizeMode.Stretch, QHeaderView.ResizeMode.ResizeToContents]):
            h.setSectionResizeMode(i, mode)
        self.table.setMinimumHeight(380)
        lay.addWidget(self.table, 1)
        self.tasks_empty = label('No jobs yet. Ask BABA for something slow ("mere downloads me kitni PDF hain?") '
                                 'or type a job above.', 'subtle', wrap=True)
        lay.addWidget(self.tasks_empty)
        return w

    def _approvals(self):
        w, lay = page('Approvals', 'BABA asks before anything that changes your PC or your projects. You answer by '
                                   'voice: "haan" lets that one job go ahead, nothing else.')
        rules = label('BABA never does these, even with a haan: delete files (they go to a _to_delete folder), '
                      'type passwords, send email or WhatsApp (she only drafts; you press Send). '
                      'MCP cart/order/payment changes require the separate typed CONFIRM dialog; voice haan is insufficient. '
                      'AGO stays read-only unless you say haan for that exact change, and then only on develop.',
                      wrap=True)
        lay.addWidget(card(label('Always off limits', 'h2'), rules))
        self.appr_list = label('', wrap=True)
        lay.addWidget(card(label('Jobs you approved', 'h2'), self.appr_list))
        lay.addStretch(1)
        return w

    def _connections(self):
        from .connections import ConnectionsPage
        self.connections_page = ConnectionsPage(self.s)
        return self.connections_page

    def _agents(self):
        w, lay = page('Agents & projects', 'Who does the work behind BABA, and what is connected today.')
        self.ago_text = label('Loading…', wrap=True)
        row = QHBoxLayout()
        self.ago_go = QPushButton('Continue AGO work')
        self.ago_go.setObjectName('primary')
        self.ago_go.clicked.connect(lambda: self._ago_control('continue'))
        self.ago_stop = QPushButton('Pause')
        self.ago_stop.clicked.connect(lambda: self._ago_control('pause'))
        row.addWidget(self.ago_go)
        row.addWidget(self.ago_stop)
        row.addStretch(1)
        lay.addWidget(card(label('AGO development loop', 'h2'), self.ago_text, row))
        self.agent_labels = {}
        for key, title in (('gemini', 'Gemini Live (voice)'), ('hermes', 'Hermes Agent (background work)'),
                           ('claude', 'Claude Code'), ('codex', 'Codex CLI')):
            self.agent_labels[key] = label('', wrap=True)
            lay.addWidget(card(label(title, 'h2'), self.agent_labels[key]))
        self.projects = label('', wrap=True)
        lay.addWidget(card(label('Projects', 'h2'), self.projects))
        lay.addStretch(1)
        return w

    def _settings(self):
        w, lay = page('Settings', 'Changes to the microphone, speaker, voice or headphones restart the voice '
                                  'connection (about two seconds).')
        form = QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.set_mic, self.set_out, self.set_voice = QComboBox(), QComboBox(), QComboBox()
        self.set_voice.addItems(VOICES)
        self.set_phones = QCheckBox('I use headphones (lets me interrupt her freely)')
        self.set_hud = QComboBox()
        self.set_hud.addItems(['Only when active', 'Always (mic button always there)', 'Hidden'])
        self.set_hide = QComboBox()
        for v in (2, 4, 6, 10, 20, 30):
            self.set_hide.addItem(f'{v} s after she goes quiet', v)
        self.set_screen = QComboBox()
        self.set_screen.addItems(['Main screen', 'Screen with the mouse'])
        self.set_key = QKeySequenceEdit()
        self.set_key.setMaximumSequenceLength(1)
        self.set_sleep = QComboBox()
        for v in (0, 5, 10, 15, 30, 60):
            self.set_sleep.addItem('Never' if v == 0 else f'{v} min of silence', v)
        self.set_login = QCheckBox('Start BABA when I sign in to Windows')
        self.set_accent = QComboBox()
        self.set_accent.addItems(list(ACCENTS))
        self.set_model = label('', 'subtle')
        for text, widget in (('Microphone', self.set_mic), ('Speaker', self.set_out), ('Voice', self.set_voice),
                             ('', self.set_phones), ('Indicator', self.set_hud), ('Hide indicator', self.set_hide),
                             ('Indicator on', self.set_screen), ('Mute shortcut', self.set_key),
                             ('Pause mic after', self.set_sleep), ('', self.set_login), ('Accent', self.set_accent),
                             ('AI model', self.set_model)):
            form.addRow(text, widget)
        lay.addWidget(card(form))
        row = QHBoxLayout()
        save = QPushButton('Save settings')
        save.setObjectName('primary')
        save.clicked.connect(self._save)
        self.saved = label('', 'subtle')
        row.addWidget(save)
        row.addWidget(self.saved, 1)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    # ---- settings ----------------------------------------------------------------------------------------
    def _load_settings(self):
        st = self.s.settings
        mics, outs = self.s.audio_devices()
        for combo, items, cur in ((self.set_mic, mics, st.get('mic_device')), (self.set_out, outs, st.get('out_device'))):
            combo.clear()
            combo.addItem('Windows default', None)
            for name in items:
                combo.addItem(name, name)
            i = combo.findData(cur)
            combo.setCurrentIndex(max(0, i))
        self.set_voice.setCurrentText(st.get('voice', 'Aoede'))
        self.set_phones.setChecked(bool(st.get('headphones')))
        self.set_hud.setCurrentIndex({'auto': 0, 'always': 1, 'hidden': 2}.get(st.get('hud_mode', 'always'), 1))
        self._pick(self.set_hide, int(st.get('hud_autohide_s', 4)))
        self.set_screen.setCurrentIndex(1 if st.get('hud_screen') == 'mouse' else 0)
        self.set_key.setKeySequence(QKeySequence(st.get('mute_hotkey', 'Ctrl+Alt+M')))
        self._pick(self.set_sleep, int(st.get('auto_sleep_min', 0)))
        self.set_login.setChecked(bool(st.get('launch_at_login')))
        self.set_accent.setCurrentText(st.get('accent', 'Cyan'))
        self.set_model.setText(self.s.model_name)
        self.saved.setText('')

    @staticmethod
    def _pick(combo: QComboBox, value):
        i = combo.findData(value)
        if i < 0:
            combo.addItem(str(value), value)
            i = combo.count() - 1
        combo.setCurrentIndex(i)

    def _save(self):
        key = self.set_key.keySequence().toString(QKeySequence.SequenceFormat.PortableText) or 'Ctrl+Alt+M'
        new = {
            'mic_device': self.set_mic.currentData(), 'out_device': self.set_out.currentData(),
            'voice': self.set_voice.currentText(), 'headphones': self.set_phones.isChecked(),
            'hud_mode': ['auto', 'always', 'hidden'][self.set_hud.currentIndex()],
            'hud_autohide_s': self.set_hide.currentData(), 'hud_screen': 'mouse' if self.set_screen.currentIndex() else 'primary',
            'mute_hotkey': key, 'auto_sleep_min': self.set_sleep.currentData(),
            'launch_at_login': self.set_login.isChecked(), 'accent': self.set_accent.currentText(),
        }
        self.save_settings.emit(new)
        self.setStyleSheet(qss(ACCENTS.get(new['accent'], '#3EE6F4')))

    def settings_result(self, text: str):
        self.saved.setText(text)

    def _submit(self):
        text = self.task_input.text().strip()
        if text:
            self.submit_job.emit(text, self.task_ok.isChecked())
            self.task_input.clear()
            self.task_ok.setChecked(False)

    # ---- live updates from the App -----------------------------------------------------------------------
    def refresh_all(self):
        self.refresh_state()
        self.refresh_jobs()
        self.refresh_conversation()
        self.refresh_approvals()
        self.refresh_agents()

    def refresh_state(self):
        st = display_state(self.s.voice_state, self.s.jobs_active())
        self.orb.set_voice_state(self.s.voice_state)
        self.orb.set_jobs(self.s.jobs_active())
        color = STATE_COLORS[st]
        self.state_big.setText(STATE_LABELS[st].capitalize())
        self.state_big.setStyleSheet(f'color:{color};')
        hints = {'idle': 'Just speak. She is listening for your voice.',
                 'listening': 'Hearing you…', 'thinking': 'Working out the answer…', 'speaking': 'Talk over her to interrupt.',
                 'working': 'Hermes is on a job. You can keep talking.',
                 'muted': f'Microphone is off. Press {self.s.settings.get("mute_hotkey", "Ctrl+Alt+M")} to turn it on.',
                 'offline': 'Connecting to Gemini…', 'starting': 'Starting…'}
        self.state_hint.setText(hints.get(st, ''))
        muted = self.s.voice_state == 'muted'
        self.mute_btn.setText('Turn microphone on' if muted else 'Pause microphone')
        self.privacy.setText('● Microphone off' if muted else '● Microphone on')
        self.privacy.setStyleSheet(f'color:{STATE_COLORS["muted"] if muted else "#5BE3A1"};padding:8px 10px;')
        c = self.s.status
        self.home_conn.setText(
            f'{"Connected" if c.get("connected") else "Not connected"} · {self.s.model_name} · voice {self.s.settings.get("voice", "Aoede")}'
            + (f'\nLast reply started {c["latency"]} ms after you stopped.' if c.get('latency') else '')
            + (f'\nLast problem: {c["error"]}' if c.get('error') else ''))

    def push_level(self, v: float):
        self.orb.push_level(v)

    def refresh_jobs(self):
        jobs = self.s.job_list()
        active = [j for j in jobs if j['status'] in ('queued', 'running')]
        self.home_jobs.setText('\n'.join(f'#{j["id"]}  {j["task"][:70]}  ({STATUS_TEXT[j["status"]].lower()}, {j["seconds"]} s)'
                                         for j in active) or 'Nothing. Ask BABA for something.')
        self._refresh_tasks(jobs)

    def _refresh_tasks(self, jobs=None):
        jobs = jobs if jobs is not None else self.s.job_list()
        self.tasks_empty.setVisible(not jobs)
        self.table.setRowCount(len(jobs))
        for r, j in enumerate(reversed(jobs)):
            vals = [str(j['id']), j['task'][:300], STATUS_TEXT[j['status']], f'{j["seconds"]} s', j['result'][:300]]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if c == 2:
                    item.setForeground(QColor(STATUS_COLOR[j['status']]))
                self.table.setItem(r, c, item)
            if j['status'] in ('queued', 'running'):
                b = QPushButton('Stop')
                b.setObjectName('danger')
                b.setMinimumWidth(70)
                b.clicked.connect(lambda _=False, i=j['id']: self.cancel_job.emit(i))
                self.table.setCellWidget(r, 5, b)
            else:
                self.table.removeCellWidget(r, 5)
        self.table.resizeRowsToContents()

    def refresh_conversation(self):
        conv = self.s.conversation
        for who, text in conv[self._conv_count:]:
            row = QHBoxLayout()
            b = Bubble(who, text)
            if who == 'user':
                row.addStretch(1)
                row.addWidget(b)
            else:
                row.addWidget(b)
                row.addStretch(1)
            self.conv_box.insertLayout(self.conv_box.count(), row)
        if len(conv) != self._conv_count:
            scroll = self.stack.widget(self.pages['Conversation'][1]) if hasattr(self, 'pages') and 'Conversation' in self.pages else None
            if scroll is not None:
                QTimer.singleShot(50, lambda: scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum()))
        self._conv_count = len(conv)
        last_user = next((t for w, t in reversed(conv) if w == 'user'), '')
        last_baba = next((t for w, t in reversed(conv) if w == 'baba'), '')
        self.home_last.setText((f'You: {last_user}\nBABA: {last_baba}' if last_user or last_baba
                                else 'Say "नमस्ते बाबा" to begin.'))

    def refresh_approvals(self):
        items = self.s.approvals[-30:]
        self.appr_list.setText('\n\n'.join(f'{time.strftime("%d %b %H:%M", time.localtime(a["t"]))}   {a["task"][:300]}'
                                           for a in reversed(items)) or 'None yet.')

    def refresh_agents(self):
        a = self.s.agents()
        self.agent_labels['gemini'].setText(f'{self.s.model_name}, voice {self.s.settings.get("voice", "Aoede")}. '
                                            f'{"Connected." if self.s.status.get("connected") else "Not connected yet."}')
        self.agent_labels['hermes'].setText(
            (f'Installed at {a["hermes"]}. Its brain is your Codex subscription. BABA hands it every job that needs '
             'files, apps, GitHub or the web.') if a['hermes'] else 'Not found on this laptop.')
        self.agent_labels['claude'].setText(
            (f'Found at {a["claude"]}. ' if a['claude'] else 'Not found on this laptop. ')
            + 'BABA does not hand jobs to Claude Code yet; today all background work goes through Hermes.')
        self.agent_labels['codex'].setText(
            (f'Found at {a["codex"]}. ' if a['codex'] else 'Not found as a separate command. ')
            + 'Codex is used inside Hermes as its brain; BABA does not start Codex jobs on its own.')
        p = a['projects']
        self.projects.setText('\n'.join(f'{x["name"]}: {x["path"]}' + (f'  (branch {x["branch"]})' if x.get('branch') else '')
                                        + ('' if x['exists'] else '  — folder not found') for x in p)
                              + '\n\nRead-only here. BABA changes AGO only after your haan, only on develop, never new branches.')
