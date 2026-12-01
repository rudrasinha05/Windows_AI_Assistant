"""BABA desktop: tray icon + top-center listening indicator + optional dashboard, around the real BABA Live voice.

python -m baba5.desktop            (or double-click baba_desktop.pyw)

Threads: Qt runs on the main thread. The voice (Gemini Live, Silero VAD, player) runs in its own thread with its own
asyncio loop, exactly as `python -m baba5.live`. It reports state/level/job events; a Qt signal carries them to the
main thread, so nothing slow ever runs on the UI thread.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon, QInputDialog, QLineEdit, QLabel

from . import live
from .hud import Hud, display_state
from .ui_theme import STATE_COLORS, STATE_LABELS

log = logging.getLogger('baba')
ROOT = Path(__file__).resolve().parent.parent
APP_DIR = Path(os.environ.get('USERPROFILE', str(Path.home()))) / 'BABA-Assistant'
SETTINGS_FILE = APP_DIR / 'desktop_settings.json'
APPROVALS_FILE = APP_DIR / 'approvals.jsonl'
SERVER_NAME = 'baba-jarvis-desktop-' + os.environ.get('USERNAME', 'user')
DEFAULTS = {'mic_device': None, 'out_device': None, 'voice': 'Aoede', 'headphones': False, 'hud_mode': 'always',
            'hud_autohide_s': 4, 'hud_screen': 'primary', 'mute_hotkey': 'Ctrl+Alt+M', 'auto_sleep_min': 0,
            'launch_at_login': False, 'accent': 'Cyan'}
RESTART_KEYS = ('mic_device', 'out_device', 'voice', 'headphones')


def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s: dict):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding='utf-8')


# ---- Windows bits ---------------------------------------------------------------------------------------------
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_NAME = 'BABA JARVIS'


def set_autostart(on: bool) -> str:
    if os.name != 'nt':
        return 'only on Windows'
    import winreg
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    cmd = f'"{pythonw}" "{ROOT / "baba_desktop.pyw"}"'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass
    return 'ok'


MODS = {'ctrl': 0x2, 'alt': 0x1, 'shift': 0x4, 'meta': 0x8, 'win': 0x8}


def parse_hotkey(text: str) -> tuple[int, int] | None:
    """'Ctrl+Alt+M' -> (modifiers, virtual key). Needs at least one modifier so typing is never swallowed."""
    parts = [p.strip().lower() for p in text.split('+') if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in MODS:
            return None
        mods |= MODS[p]
    key = parts[-1]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith('f') and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    else:
        vk = {'space': 0x20, 'pause': 0x13, 'insert': 0x2D, 'home': 0x24, 'end': 0x23, 'pgup': 0x21,
              'pgdown': 0x22, 'scrolllock': 0x91}.get(key)
        if vk is None:
            return None
    return mods, vk


class GlobalHotkey:
    """One system-wide shortcut (RegisterHotKey on its own thread). restart() when the user changes it."""
    def __init__(self, callback):
        self.callback = callback
        self.thread_id = 0
        self.thread: threading.Thread | None = None
        self.ok = False

    def start(self, text: str) -> bool:
        self.stop()
        parsed = parse_hotkey(text)
        if os.name != 'nt' or not parsed:
            return False
        ready = threading.Event()

        def loop():
            import ctypes
            from ctypes import wintypes
            user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
            self.thread_id = kernel32.GetCurrentThreadId()
            self.ok = bool(user32.RegisterHotKey(None, 1, parsed[0] | 0x4000, parsed[1]))
            ready.set()
            if not self.ok:
                return
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:
                    self.callback()
            user32.UnregisterHotKey(None, 1)
        self.thread = threading.Thread(target=loop, daemon=True, name='baba-mute-hotkey')
        self.thread.start()
        ready.wait(2)
        return self.ok

    def stop(self):
        if self.thread and self.thread.is_alive() and self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)   # WM_QUIT
            self.thread.join(2)
        self.thread = None


# ---- the voice engine, unchanged, in a background thread ----------------------------------------------------
class Bridge(QObject):
    event = Signal(str, dict)       # from any thread -> delivered on the Qt main thread
    hotkey = Signal()


def resolve_device(name, kind: str):
    """Saved device name -> its index in the default sound system (names repeat across MME/WASAPI/...).
    A device that is unplugged now falls back to the Windows default."""
    if not name:
        return None
    try:
        import sounddevice as sd
        api = sd.default.hostapi
        for i, d in enumerate(sd.query_devices()):
            if d['name'] == name and d['hostapi'] == api and d[f'max_{kind}_channels'] > 0:
                return i
    except Exception:  # noqa: BLE001
        pass
    log.warning('%s device %r not found, using the Windows default', kind, name)
    return None


class VoiceEngine:
    def __init__(self, bridge: Bridge):
        self.bridge = bridge
        self.baba: live.LiveBaba | None = None
        self.thread: threading.Thread | None = None

    def start(self, settings: dict, key: str, muted: bool = False):
        old = self.baba
        self.baba = live.LiveBaba(key, voice=settings.get('voice', 'Aoede'),
                                  mic_device=resolve_device(settings.get('mic_device'), 'input'),
                                  out_device=resolve_device(settings.get('out_device'), 'output'),
                                  echo_guard=not settings.get('headphones'))
        if old is not None:                         # keep the job list (and running jobs) across a restart
            self.baba.jobs = old.jobs
            old.jobs.on_change, old.jobs.on_done = self.baba._job_changed, self.baba._job_done
        self.baba.listeners.append(lambda kind, data: self.bridge.event.emit(kind, dict(data)))
        self.baba._muted = muted
        baba = self.baba

        def run():
            try:
                asyncio.run(baba.run())
            except Exception as exc:  # noqa: BLE001
                log.exception('voice thread ended')
                self.bridge.event.emit('error', {'error': f'voice stopped: {exc}'[:300]})
        self.thread = threading.Thread(target=run, daemon=True, name='baba-voice')
        self.thread.start()

    def stop(self):
        if self.baba:
            self.baba.stop_event.set()
        if self.thread:
            self.thread.join(6)


def tool_line(name: str, args: dict) -> str:
    """How a tool call shows up in the conversation, in plain words."""
    a = ' '.join(str(v) for v in args.values())[:160]
    friendly = {'hermes_task': 'Gave Hermes a job', 'web_lookup': 'Looking it up', 'open_app': 'Opened',
                'open_website': 'Opened', 'play_youtube': 'Playing on YouTube', 'open_folder': 'Opened folder',
                'close_app': 'Closed', 'write_document': 'Wrote document', 'compose_email': 'Drafted email',
                'whatsapp_draft': 'Drafted WhatsApp', 'remember': 'Remembered', 'cancel_job': 'Stopped job',
                'list_jobs': 'Checked jobs', 'set_volume': 'Volume', 'get_time': 'Checked the time',
                'media_control': 'Media', 'take_screenshot': 'Took a screenshot', 'lock_screen': 'Locked the screen'}
    if name == 'hermes_task' and args.get('approved'):
        a = str(args.get('task', ''))[:160] + '  (approved by you)'
    elif name == 'hermes_task':
        a = str(args.get('task', ''))[:160]
    return f'{friendly.get(name, name)}: {a}'.rstrip(': ')


def tray_icon(state: str) -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(STATE_COLORS.get(state, '#5B6F93'))
    p.setBrush(QColor(10, 18, 36))
    p.setPen(QPen(c, 6))
    p.drawEllipse(5, 5, 54, 54)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(22, 22, 20, 20)
    if state == 'muted':
        p.setPen(QPen(QColor('#FF6B7A'), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(14, 14, 50, 50)
    p.end()
    return QIcon(pm)


class App(QObject):
    def __init__(self, qapp: QApplication, key: str):
        super().__init__()
        self.qapp = qapp
        self.key = key
        self.settings = load_settings()
        self.model_name = live.MODEL
        self.voice_state = 'starting'
        self.status: dict = {}
        self.conversation: list[tuple[str, str]] = []
        self.approvals = self._load_approvals()
        self._jobs: dict[int, dict] = {}
        self._last_activity = time.monotonic()
        self._agents_cache = None
        self.dashboard = None

        self.bridge = Bridge()
        self.bridge.event.connect(self.on_event, Qt.ConnectionType.QueuedConnection)
        self.bridge.hotkey.connect(self.toggle_mute, Qt.ConnectionType.QueuedConnection)
        self.hud = Hud(self.settings)
        self.hud.mic_clicked.connect(self.toggle_mute)
        self.hud.body_clicked.connect(lambda: self.open_dashboard('Home'))
        self.engine = VoiceEngine(self.bridge)

        self.tray = QSystemTrayIcon(tray_icon('starting'))
        self.tray.setToolTip('BABA — starting')
        menu = QMenu()
        self.a_dash = QAction('Open dashboard', menu, triggered=lambda: self.open_dashboard('Home'))
        self.a_connections = QAction('Apps & Connections', menu, triggered=lambda: self.open_dashboard('Apps & Connections'))
        self.a_set = QAction('Settings', menu, triggered=lambda: self.open_dashboard('Settings'))
        self.a_mute = QAction('Pause microphone', menu, triggered=self.toggle_mute)
        self.a_login = QAction('Start with Windows', menu, checkable=True,
                               checked=bool(self.settings.get('launch_at_login')), triggered=self._toggle_login)
        self.a_quit = QAction('Quit BABA', menu, triggered=self.quit)
        for a in (self.a_dash, self.a_connections, self.a_set, None, self.a_mute, self.a_login, None, self.a_quit):
            menu.addSeparator() if a is None else menu.addAction(a)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self.open_dashboard('Home')
                                    if r in (QSystemTrayIcon.ActivationReason.Trigger,
                                             QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self._menu = menu
        self.tray.show()

        self.hotkey = GlobalHotkey(self.bridge.hotkey.emit)
        if not self.hotkey.start(self.settings['mute_hotkey']) and os.name == 'nt':
            self.tray.showMessage('BABA', f'Shortcut {self.settings["mute_hotkey"]} is taken by another app. '
                                          'Choose another one in Settings.')
        self.sleep_timer = QTimer(self)
        self.sleep_timer.timeout.connect(self._auto_sleep)
        self.sleep_timer.start(15000)
        self.engine.start(self.settings, key)
        if self.settings.get('ago_autoresume', True):     # within the scope the Founder already granted, never more
            threading.Thread(target=self._ago_autoresume, daemon=True).start()
        self.hud._update_visibility()

    def _ago_autoresume(self):
        try:
            from . import ago_loop
            store = ago_loop.Store()
            if ago_loop.read_authorization() and not store.meta('paused', False) and not ago_loop.is_running():
                log.info('ago_loop auto-resume: %s', ago_loop.control('continue'))
        except Exception:  # noqa: BLE001
            log.exception('ago_loop auto-resume failed')

    # ---- data for the dashboard ----------------------------------------------------------------------------
    def jobs_active(self) -> int:
        return sum(j['status'] in ('queued', 'running') for j in self._jobs.values())

    def job_list(self) -> list[dict]:
        if self.engine.baba:
            for j in self.engine.baba.jobs.summary():      # refresh running seconds
                self._jobs[j['id']] = j
        return [self._jobs[k] for k in sorted(self._jobs)][-30:]

    def audio_devices(self) -> tuple[list[str], list[str]]:
        try:
            import sounddevice as sd
            devs = sd.query_devices()
            api = sd.default.hostapi
            mics = sorted({d['name'] for d in devs if d['max_input_channels'] > 0 and d['hostapi'] == api})
            outs = sorted({d['name'] for d in devs if d['max_output_channels'] > 0 and d['hostapi'] == api})
            return mics, outs
        except Exception:  # noqa: BLE001
            return [], []

    def agents(self) -> dict:
        if self._agents_cache is None:
            home = Path(os.environ.get('USERPROFILE', str(Path.home())))
            projects = []
            for name, path in (('AGO', home / 'Projects' / 'ago-'),):
                branch = ''
                head = path / '.git' / 'HEAD'               # read the file only; no git command, no change
                try:
                    txt = head.read_text(encoding='utf-8').strip()
                    branch = txt.rsplit('/', 1)[-1] if txt.startswith('ref:') else txt[:8]
                except OSError:
                    pass
                projects.append({'name': name, 'path': str(path), 'exists': path.exists(), 'branch': branch})
            self._agents_cache = {'hermes': live.find_hermes(), 'claude': shutil.which('claude'),
                                  'codex': shutil.which('codex'), 'projects': projects}
        return self._agents_cache

    def _load_approvals(self) -> list[dict]:
        try:
            return [json.loads(x) for x in APPROVALS_FILE.read_text(encoding='utf-8').splitlines() if x.strip()][-100:]
        except (OSError, ValueError):
            return []

    # ---- events from the voice thread (main thread here) -------------------------------------------------------
    def on_event(self, kind: str, data: dict):
        if kind == 'mcp_confirmation':
            # Non-modal Qt dialog: audio and HUD continue. No model-controlled approval.
            baba = self.engine.baba
            request_id = data['request_id']
            request = data['request']
            dialog = QInputDialog(self.dashboard)
            dialog.setWindowTitle('BABA - confirm service change')
            dialog.setTextEchoMode(QLineEdit.EchoMode.Normal)
            dialog.setLabelText('Review this exact request. It may change a cart, place an order or request payment.\n'
                'For orders, verify items, quantity, final total and delivery address in Zomato first.\n'
                'If those details are unavailable, CANCEL. Never approve an uncertain/repeated checkout.\n\n'
                + json.dumps(request, ensure_ascii=False, indent=2)
                + '\n\nType CONFIRM to authorize this request once; otherwise Cancel.')
            for label in dialog.findChildren(QLabel):
                label.setTextFormat(Qt.TextFormat.PlainText)
            dialog.setTextValue('')
            dialog.setOkButtonText('Authorize once')
            dialog.setCancelButtonText('Cancel')
            dialogs = getattr(self, '_mcp_dialogs', {})
            self._mcp_dialogs = dialogs
            dialogs[request_id] = dialog
            def finished(result):
                approved = result == QInputDialog.DialogCode.Accepted and dialog.textValue() == 'CONFIRM'
                baba.resolve_mcp_confirmation(request_id, approved)
                dialogs.pop(request_id, None)
                dialog.deleteLater()
            dialog.finished.connect(finished)
            dialog.open()
            return
        if kind == 'mcp_confirmation_closed':
            dialog = getattr(self, '_mcp_dialogs', {}).get(data['request_id'])
            if dialog:
                dialog.reject()
            return
        if kind == 'level':
            self.hud.push_level(data.get('value', 0.0))
            if self.dashboard and self.dashboard.isVisible():
                self.dashboard.push_level(data.get('value', 0.0))
            return
        if kind == 'state':
            self.voice_state = data['state']
            if data['state'] == 'listening':
                self._last_activity = time.monotonic()
            self.hud.set_voice_state(self.voice_state)
            self._refresh_tray()
            if self.dashboard:
                self.dashboard.refresh_state()
        elif kind == 'job':
            self._jobs[data['id']] = data
            self.hud.set_jobs(self.jobs_active())
            self._refresh_tray()
            if self.dashboard:
                self.dashboard.refresh_jobs()
                self.dashboard.refresh_state()
        elif kind in ('user', 'baba', 'tool'):
            text = data.get('text') if kind != 'tool' else tool_line(data.get('name', ''), data.get('args') or {})
            if text:
                self.conversation.append(('system' if kind == 'tool' else kind, text))
                self.conversation = self.conversation[-300:]
                if self.dashboard:
                    self.dashboard.refresh_conversation()
        elif kind == 'approval':
            item = {'t': time.time(), 'task': data.get('task', '')}
            self.approvals.append(item)
            try:
                APP_DIR.mkdir(parents=True, exist_ok=True)
                with APPROVALS_FILE.open('a', encoding='utf-8') as f:
                    f.write(json.dumps(item, ensure_ascii=False) + '\n')
            except OSError:
                pass
            if self.dashboard:
                self.dashboard.refresh_approvals()
        elif kind in ('connected', 'error', 'latency'):
            if kind == 'connected':
                self.status.update(connected=True, error='')
            elif kind == 'error':
                self.status.update(connected=False, error=data.get('error', ''))
            else:
                self.status['latency'] = data.get('ms')
            if self.dashboard:
                self.dashboard.refresh_state()

    def _refresh_tray(self):
        st = display_state(self.voice_state, self.jobs_active())
        self.tray.setIcon(tray_icon(st))
        mic = 'microphone off' if self.voice_state == 'muted' else 'microphone on'
        self.tray.setToolTip(f'BABA — {STATE_LABELS[st].capitalize()} ({mic})')
        self.a_mute.setText('Turn microphone on' if self.voice_state == 'muted' else 'Pause microphone')

    # ---- actions ---------------------------------------------------------------------------------------------
    def toggle_mute(self):
        baba = self.engine.baba
        if baba:
            baba.muted = not baba.muted
            if not baba.muted:
                self._last_activity = time.monotonic()

    def _auto_sleep(self):
        mins = int(self.settings.get('auto_sleep_min', 0) or 0)
        baba = self.engine.baba
        if mins and baba and not baba.muted and time.monotonic() - self._last_activity > mins * 60:
            baba.muted = True
            self.tray.showMessage('BABA', f'Microphone paused after {mins} min of silence. '
                                          f'Press {self.settings["mute_hotkey"]} to turn it on.')

    def _toggle_login(self, on: bool):
        self.apply_settings({'launch_at_login': on})

    def open_dashboard(self, page: str = 'Home'):
        if self.dashboard is None:
            from .dashboard import Dashboard
            self.dashboard = Dashboard(self)
            self.dashboard.submit_text.connect(self._submit_text)
            self.dashboard.cancel_job.connect(lambda i: self.engine.baba and self.engine.baba.jobs.cancel(i))
            self.dashboard.submit_job.connect(self._submit_job)
            self.dashboard.toggle_mute.connect(self.toggle_mute)
            self.dashboard.save_settings.connect(self.apply_settings)
        self.dashboard.refresh_all()
        self.dashboard.show_page(page)
        self.dashboard.showNormal()
        self.dashboard.raise_()
        self.dashboard.activateWindow()

    def _submit_text(self, text: str):
        baba = self.engine.baba
        if baba and baba._loop and baba._session:
            future = asyncio.run_coroutine_threadsafe(baba.send_text(text), baba._loop)
            def done(f):
                try:
                    if f.result():
                        return
                except Exception:
                    pass
                self.bridge.event.emit('baba', {'text': 'Text could not be sent. Check the connection.'})
            future.add_done_callback(done)
        else:
            self.on_event('baba', {'text': 'BABA is offline. Reconnect and send your message again.'})

    def _submit_job(self, text: str, approved: bool):
        if self.engine.baba:
            if approved:
                self.on_event('approval', {'task': text})
            self.engine.baba.jobs.submit(text, approved)

    def apply_settings(self, new: dict):
        old = dict(self.settings)
        self.settings.update(new)
        notes = []
        if new.get('mute_hotkey', old['mute_hotkey']) != old['mute_hotkey'] or 'mute_hotkey' in new:
            if not self.hotkey.start(self.settings['mute_hotkey']) and os.name == 'nt':
                notes.append(f'{self.settings["mute_hotkey"]} could not be used (another app has it); kept the old one.')
                self.settings['mute_hotkey'] = old['mute_hotkey']
                self.hotkey.start(old['mute_hotkey'])
        if bool(self.settings.get('launch_at_login')) != bool(old.get('launch_at_login')):
            try:
                set_autostart(bool(self.settings['launch_at_login']))
            except OSError as exc:
                notes.append(f'Could not change Windows startup: {exc}')
        self.a_login.setChecked(bool(self.settings.get('launch_at_login')))
        save_settings(self.settings)
        self.hud.place()
        self.hud._update_visibility()
        if any(self.settings.get(k) != old.get(k) for k in RESTART_KEYS):
            muted = bool(self.engine.baba and self.engine.baba.muted)
            self.engine.stop()
            self.engine.start(self.settings, self.key, muted=muted)
            notes.append('Saved. Voice restarted with the new settings.')
        else:
            notes.append('Saved.')
        if self.dashboard:
            self.dashboard.settings_result(' '.join(notes))

    def quit(self):
        if self.dashboard:
            self.dashboard.connections_page.cancel.set()
        self.hotkey.stop()
        self.tray.hide()
        self.engine.stop()
        self.qapp.quit()


def main() -> int:
    from . import runtime
    runtime.setup_logging(console='--console' in sys.argv)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qapp = QApplication(sys.argv)
    qapp.setApplicationName('BABA')
    qapp.setQuitOnLastWindowClosed(False)

    # one BABA only: a second launch just opens the dashboard of the first one
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if sock.waitForConnected(400):
        if os.name == 'nt':                       # let the running BABA bring its dashboard to the front
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        sock.write(b'show')
        sock.flush()
        sock.waitForBytesWritten(400)
        return 0
    if not live.acquire_voice_lock():
        QMessageBox.information(None, 'BABA', 'BABA is already running in another window (BABA Live console). '
                                              'Close that window first, then start BABA again.')
        return 2
    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.listen(SERVER_NAME)

    key = live.read_key()
    if not key:
        QMessageBox.warning(None, 'BABA', 'Gemini key not found. Put it in %USERPROFILE%\\BABA-Assistant\\gemini_key.txt')
        return 1
    app = App(qapp, key)

    def on_conn():
        c = server.nextPendingConnection()
        if c:
            c.readyRead.connect(lambda: (c.readAll(), app.open_dashboard('Home')))
    server.newConnection.connect(on_conn)
    if '--dashboard' in sys.argv:
        app.open_dashboard('Home')
    log.info('desktop started')
    return qapp.exec()


if __name__ == '__main__':
    raise SystemExit(main())
