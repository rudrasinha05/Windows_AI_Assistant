"""Local connection inventory and explicit, non-transactional connection controls."""
from __future__ import annotations
import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QMessageBox

from silvi.core.config import HOME
from silvi.integrations.mcp_client import load_servers, SecretStore, MCPManager


def set_enabled(name, enabled, path=None):
    path = Path(path or HOME / 'mcp_servers.json')
    servers = load_servers(path)
    if name not in servers:
        raise ValueError('Unknown connection')
    servers[name]['enabled'] = bool(enabled)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'servers': servers}, indent=2), encoding='utf-8')
    temporary.replace(path)


def disconnect(name, path=None, secret_folder=None):
    cfg = load_servers(path)[name]
    # Disable first; no new voice requests may use an already-loaded manager.
    set_enabled(name, False, path)
    if cfg.get('auth') == 'oauth':
        SecretStore(cfg['url'], secret_folder).path.unlink(missing_ok=True)


def mcp_status(name, cfg, checked=None, secret_folder=None):
    if not cfg.get('enabled', True):
        return 'Disabled', 'New requests are blocked. An action already sent to the service cannot be recalled.'
    if checked and checked['config'] == cfg and time.monotonic() - checked['time'] < 120:
        return checked['status'], checked['detail']
    if cfg.get('auth') == 'oauth' and not SecretStore(cfg['url'], secret_folder).path.exists():
        return 'Login required', ('Setup ready. Zomato client approval and sign-in are required.' if name == 'zomato'
                                  else 'Sign in through the service to continue.')
    return 'Not verified', 'Configuration or saved credentials are present. Test connection to verify access.'


async def probe(name, cfg):
    # Discovery only: never call a remote action, cart or order tool.
    result = await MCPManager({name: cfg}, timeout=45).dispatch('mcp_list_tools', {'server': name})
    if result.get('ok'):
        names = [t['name'] for t in result['tools']]
        return 'Connected', f'Access verified; {len(names)} tools discovered. No action executed.', names
    if result.get('error') == 'authentication_required':
        return 'Login required', 'Sign in again to verify access.', []
    return 'Error', 'Could not verify access. Check the service, network and configuration.', []


class ConnectionsPage(QWidget):
    completed = Signal(object)

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.checked = {}
        self.busy = False
        self.cancel = threading.Event()
        self.setObjectName('page')
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(32, 28, 32, 28)
        self.layout.setSpacing(14)
        self.layout.addWidget(self.text('Apps & Connections', 'h1'))
        self.layout.addWidget(self.text('Only integrations available to SILVI appear here. Installed apps are not proof of a signed-in account.', 'subtle'))
        bar = QHBoxLayout()
        self.filter = QComboBox()
        self.filter.addItems(['All', 'Apps', 'Plugins', 'MCPs'])
        self.filter.currentTextChanged.connect(self.refresh)
        self.refresh_button = QPushButton('Refresh status')
        self.refresh_button.clicked.connect(self.refresh)
        bar.addWidget(self.filter)
        bar.addStretch(1)
        guide = QPushButton('Setup guide')
        guide.clicked.connect(self.open_guide)
        bar.addWidget(guide)
        bar.addWidget(self.refresh_button)
        self.layout.addLayout(bar)
        self.notice = self.text('', 'subtle')
        self.layout.addWidget(self.notice)
        self.cancel_button = QPushButton('Cancel sign-in')
        self.cancel_button.clicked.connect(self.cancel.set)
        self.cancel_button.hide()
        self.layout.addWidget(self.cancel_button)
        self.cards = QVBoxLayout()
        self.layout.addLayout(self.cards)
        self.layout.addStretch(1)
        self.completed.connect(self._completed)
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self.refresh()

    @staticmethod
    def text(value, name=None):
        label = QLabel(value)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if name:
            label.setObjectName(name)
        return label

    def _tick(self):
        if self.isVisible() and not self.busy and self._signature() != self.last_signature:
            self.refresh()

    def _signature(self):
        try:
            modified = (HOME / 'mcp_servers.json').stat().st_mtime_ns
        except OSError:
            modified = None
        return (bool(self.state.status.get('connected')), modified,
                tuple((name, time.monotonic() - item['time'] < 120) for name, item in self.checked.items()))

    def add_card(self, title, kind, status, detail, capabilities, actions=()):
        from .dashboard import card
        top = QHBoxLayout()
        top.addWidget(self.text(title, 'h2'), 1)
        badge = self.text(f'{kind}  ·  {status}')
        color = '#5BE3A1' if status == 'Connected' else '#FFCB70' if status in ('Login required', 'Error') else '#9BAAC5'
        badge.setStyleSheet(f'color:{color};')
        top.addWidget(badge)
        buttons = QHBoxLayout()
        for caption, callback in actions:
            button = QPushButton(caption)
            button.setEnabled(not self.busy)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.cards.addWidget(card(top, self.text(detail), self.text(capabilities, 'subtle'), buttons))

    def refresh(self, *_):
        self.last_signature = self._signature()
        while self.cards.count():
            item = self.cards.takeAt(0)
            item.widget().hide()
            item.widget().deleteLater()
        selected = self.filter.currentText()
        if selected in ('All', 'Apps'):
            status = 'Connected' if self.state.status.get('connected') else 'Offline'
            self.add_card('Gemini Live', 'App', status, 'Status comes from the current SILVI voice/text session.',
                          'Voice and text responses; existing SILVI tool permissions apply.')
            from .live import find_hermes
            for name, found, capability in (
                ('Hermes', find_hermes(), 'Background jobs through the existing Tasks page.'),
                ('Claude Code', shutil.which('claude'), 'Existing assistant and project workflows.'),
                ('Codex CLI', shutil.which('codex'), 'Existing project workflows.')):
                self.add_card(name, 'App', 'Detected' if found else 'Not detected',
                    'Installed locally. Account access has not been tested.' if found else 'Executable was not found in the configured local environment.',
                    capability + ' Detection does not sign in, run a job or grant new permissions.')
        if selected == 'Plugins':
            self.cards.addWidget(self.text('No SILVI plugin loader is configured. Plugins installed in Codex or ChatGPT are not automatically available to SILVI.'))
        if selected in ('All', 'MCPs'):
            try:
                servers = load_servers()
            except Exception:
                self.cards.addWidget(self.text('Connection settings could not be read. Open MCP_SETUP.md to repair the configuration; no settings were overwritten.'))
                return
            if not servers:
                self.cards.addWidget(self.text('No MCP servers configured. See the setup guide to add a trusted server.'))
            for name, cfg in servers.items():
                status, detail = mcp_status(name, cfg, self.checked.get(name))
                enabled = cfg.get('enabled', True)
                actions = []
                if enabled:
                    actions.append(('Test connection', lambda _=False, n=name: self.start(n, 'test')))
                    if cfg.get('auth') == 'oauth':
                        actions.append(('Sign in', lambda _=False, n=name: self.start(n, 'login')))
                actions.append(('Disable' if enabled else 'Enable', lambda _=False, n=name, e=not enabled: self.start(n, 'enable' if e else 'disable')))
                actions.append(('Disconnect', lambda _=False, n=name: self.ask_disconnect(n)))
                if name == 'zomato':
                    actions.append(('Access instructions', self.open_guide))
                capabilities = ('Restaurant/menu discovery and order tracking after login. Cart, order and payment changes require a separate CONFIRM dialog.'
                    if name == 'zomato' else 'Tools are discovered from this server. Only locally allowlisted reads bypass confirmation; all other actions require CONFIRM.')
                known = self.checked.get(name)
                if known and known['config'] == cfg and time.monotonic() - known['time'] < 120 and known.get('tools'):
                    capabilities += '\nDiscovered: ' + ', '.join(known['tools'][:20]) + (' …' if len(known['tools']) > 20 else '')
                self.add_card('Zomato' if name == 'zomato' else name, 'MCP', status, detail, capabilities, actions)
        if selected == 'All':
            self.cards.addWidget(self.text('Plugins: none configured in SILVI. Other apps’ plugin libraries are separate.', 'subtle'))
        self.refresh_button.setEnabled(not self.busy)

    def open_guide(self, *_):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / 'MCP_SETUP.md')))

    def ask_disconnect(self, name):
        answer = QMessageBox.question(self, 'Disconnect from SILVI',
            f'Disable {name} and remove its saved SILVI credentials? This does not uninstall anything or revoke access on the service.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.start(name, 'disconnect')

    def start(self, name, action):
        if self.busy:
            return
        if action == 'login' and name == 'zomato':
            answer = QMessageBox.question(self, 'Zomato sign-in',
                'Zomato must approve SILVI’s personal client and callback first. If approval is pending, use Access instructions. Continue to the official sign-in page?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.busy = True
        self.cancel.clear()
        self.notice.setText('Complete sign-in in your browser. SILVI keeps running.' if action == 'login' else 'Updating connection… SILVI keeps running.')
        self.cancel_button.setVisible(action == 'login')
        self.refresh()
        def work():
            payload = {'name': name, 'action': action}
            try:
                cfg = load_servers()[name]
                if action in ('enable', 'disable'):
                    set_enabled(name, action == 'enable')
                elif action == 'disconnect':
                    set_enabled(name, False)
                elif action == 'login':
                    exe = Path(sys.executable).with_name('python.exe') if os.name == 'nt' else Path(sys.executable)
                    proc = subprocess.Popen([str(exe), '-m', 'baba5.mcp_setup', 'login', name],
                        cwd=str(Path(__file__).resolve().parents[1]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=0x08000000 if os.name == 'nt' else 0)
                    deadline = time.monotonic() + 370
                    try:
                        while proc.poll() is None:
                            if self.cancel.wait(.2) or time.monotonic() > deadline:
                                raise RuntimeError('Login cancelled or timed out')
                        if proc.returncode:
                            raise RuntimeError('Login incomplete')
                    finally:
                        if proc.poll() is None:
                            proc.terminate()
                        proc.wait(timeout=5)
                elif action != 'test':
                    raise ValueError('Unknown action')
                if action in ('disable', 'disconnect'):
                    baba = getattr(getattr(self.state, 'engine', None), 'baba', None)
                    if baba and baba._loop:
                        asyncio.run_coroutine_threadsafe(baba.cancel_mcp(name), baba._loop).result(timeout=10)
                    if action == 'disconnect':
                        disconnect(name)
                if action in ('test', 'login'):
                    status, detail, names = asyncio.run(probe(name, cfg))
                    payload['checked'] = {'status':status, 'detail':detail + ' Checked at ' + time.strftime('%H:%M:%S') + '; verification expires after 2 minutes.', 'tools':names,
                        'config':cfg, 'time':time.monotonic()}
                payload['ok'] = True
            except Exception:
                payload['ok'] = False
            self.completed.emit(payload)
        threading.Thread(target=work, daemon=True, name='baba-connections').start()

    def _completed(self, payload):
        self.busy = False
        self.cancel_button.hide()
        self.checked.pop(payload['name'], None)
        if payload.get('checked'):
            self.checked[payload['name']] = payload['checked']
        self.notice.setText(('Connection updated. No service action was executed.' if payload['ok']
                            else 'Could not complete the request. Check access approval, sign-in and connection settings; no service action was executed.'))
        self.refresh()
