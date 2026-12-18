"""SILVI Desktop Application: single-instance tray, Ambient HUD, Command Center, and Voice Bridge."""
from __future__ import annotations
import asyncio
import logging
import sys
import threading
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from ..core.config import load as load_config
from ..core.events import BUS
from ..core.runtime import setup_logging
from ..security.secrets import get_gemini_api_key
from . import hotkeys
from .dashboard.command_center import SilviCommandCenter
from .hud.ambient_hud import AmbientHud

log = logging.getLogger("silvi.desktop.app")

INSTANCE_SERVER_NAME = "silvi-desktop-v6"


class VoiceBridge(QObject):
    """Thread-safe Qt signal bridge from background voice/hotkey threads to the GUI thread."""

    voice_event = Signal(str, dict)
    hotkey_mute = Signal()


def build_silvi_icon(accent_hex: str = "#35D7FF", size: int = 64) -> QIcon:
    """Draw the SILVI tray/window icon via QPixmap in cyan (#35D7FF) on deep ink."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)

    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    cx = cy = size / 2.0
    bg_r = size * 0.46
    accent = QColor(accent_hex)

    # Dark circular backdrop
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#070B14"))
    p.drawEllipse(int(cx - bg_r), int(cy - bg_r), int(bg_r * 2), int(bg_r * 2))

    # Outer cyan ring
    ring_pen = QPen(accent, max(2.0, size * 0.06))
    p.setPen(ring_pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    ring_r = size * 0.36
    p.drawEllipse(int(cx - ring_r), int(cy - ring_r), int(ring_r * 2), int(ring_r * 2))

    # Glowing inner orb
    core_r = size * 0.22
    grad = QRadialGradient(cx - core_r * 0.25, cy - core_r * 0.25, core_r * 1.3)
    grad.setColorAt(0.0, QColor("#E8F8FF"))
    grad.setColorAt(0.55, accent)
    grad.setColorAt(1.0, QColor("#101827"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawEllipse(int(cx - core_r), int(cy - core_r), int(core_r * 2), int(core_r * 2))

    p.end()
    return QIcon(pix)


def notify_running_instance(server_name: str = INSTANCE_SERVER_NAME) -> bool:
    """Return True if another SILVI instance is already running and was signaled."""
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if not sock.waitForConnected(250):
        return False
    try:
        sock.write(b"show\n")
        sock.flush()
        sock.waitForBytesWritten(250)
    finally:
        sock.disconnectFromServer()
    return True


class SilviApp(QApplication):
    """Main PySide6 desktop application coordinating HUD, Command Center, Tray, Hotkeys, and Voice."""

    def __init__(self, argv: list[str] | None = None) -> None:
        super().__init__(argv if argv is not None else sys.argv)
        self.setApplicationName("SILVI")
        self.setOrganizationName("SILVI-Assistant")
        self.setQuitOnLastWindowClosed(False)

        self.is_secondary_instance: bool = False
        if notify_running_instance(INSTANCE_SERVER_NAME):
            self.is_secondary_instance = True
            return

        self.settings: dict[str, Any] = load_config()
        self._icon = build_silvi_icon(self.settings.get("theme_accent", "#35D7FF"))
        self.setWindowIcon(self._icon)

        self.bridge = VoiceBridge(self)
        self.bridge.voice_event.connect(self._on_voice_event)
        self.bridge.hotkey_mute.connect(self.toggle_mute)

        self.hud = AmbientHud(self.settings)
        self.dashboard = SilviCommandCenter(self.settings)
        self.dashboard.setWindowIcon(self._icon)

        self._server: QLocalServer | None = None
        self._live = None
        self._voice_thread: threading.Thread | None = None
        self._voice_loop: asyncio.AbstractEventLoop | None = None
        self._active_jobs: dict[int, str] = {}
        self._muted: bool = False
        self._shutting_down: bool = False

        self._wire_ui()
        self._setup_tray()
        self._setup_single_instance_server()
        self._setup_hotkeys()
        self.aboutToQuit.connect(self._cleanup)

    def _wire_ui(self) -> None:
        self.hud.mic_clicked.connect(self.toggle_mute)
        self.hud.body_clicked.connect(lambda: self.show_command_center("home"))

        self.dashboard.toggle_mute_requested.connect(self.toggle_mute)
        self.dashboard.restart_voice_requested.connect(self.restart_voice)
        self.dashboard.send_text_requested.connect(self._on_send_text)
        self.dashboard.settings_changed.connect(self._on_settings_changed)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self._icon, self)
        self.tray.setToolTip("SILVI — My Windows AI Assistant")

        menu = QMenu()
        self.act_open = QAction("Open Command Center", menu)
        self.act_open.triggered.connect(lambda: self.show_command_center("home"))

        self.act_focus = QAction("AI Focus Mode", menu)
        self.act_focus.triggered.connect(lambda: self.show_command_center("focus"))

        self.act_screen = QAction("Open Live Screen", menu)
        self.act_screen.triggered.connect(self.show_live_screen)

        self.act_mute = QAction("Mute Mic", menu)
        self.act_mute.setCheckable(True)
        self.act_mute.triggered.connect(self.toggle_mute)

        self.act_restart = QAction("Restart Voice Session", menu)
        self.act_restart.triggered.connect(self.restart_voice)

        self.act_settings = QAction("Settings", menu)
        self.act_settings.triggered.connect(lambda: self.show_command_center("settings"))

        self.act_quit = QAction("Quit", menu)
        self.act_quit.triggered.connect(self.shutdown)

        menu.addAction(self.act_open)
        menu.addAction(self.act_focus)
        menu.addAction(self.act_screen)
        menu.addSeparator()
        menu.addAction(self.act_mute)
        menu.addAction(self.act_restart)
        menu.addSeparator()
        menu.addAction(self.act_settings)
        menu.addAction(self.act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _setup_single_instance_server(self) -> None:
        QLocalServer.removeServer(INSTANCE_SERVER_NAME)
        self._server = QLocalServer(self)
        if self._server.listen(INSTANCE_SERVER_NAME):
            self._server.newConnection.connect(self._on_ipc_connection)
        else:
            log.warning("Could not listen on local server %s: %s", INSTANCE_SERVER_NAME, self._server.errorString())

    def _on_ipc_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                continue
            sock.waitForReadyRead(100)
            cmd = bytes(sock.readAll()).decode("utf-8", errors="ignore").strip().lower()
            sock.disconnectFromServer()
            if cmd in ("", "show", "activate"):
                self.show_command_center("home")
            elif cmd == "focus":
                self.show_command_center("focus")

    def _setup_hotkeys(self) -> None:
        hotkey_str = str(self.settings.get("mute_hotkey", "Ctrl+Alt+M"))
        key = hotkey_str.split("+")[-1].strip().upper() or "M"
        if len(key) == 1 and key.isalnum():
            hotkeys.start({key: self.bridge.hotkey_mute.emit})
        else:
            hotkeys.start({"M": self.bridge.hotkey_mute.emit})

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_command_center("home")

    def show_command_center(self, page: str | None = None) -> None:
        if page:
            self.dashboard.show_page(page)
        self.dashboard.show()
        self.dashboard.raise_()
        self.dashboard.activateWindow()

    def show_live_screen(self) -> None:
        self.dashboard.show_page("screen")
        self.dashboard.show()
        self.dashboard.raise_()
        self.dashboard.activateWindow()

    def start(self) -> None:
        """Show HUD (per settings) and start voice session if API key is available."""
        self.hud.set_voice_state("starting")
        self.dashboard.set_voice_state("starting")
        if self.settings.get("ui_mode") == "COMMAND_CENTER":
            self.show_command_center("home")
        elif self.settings.get("ui_mode") == "AI_FOCUS":
            self.show_command_center("focus")
        self.start_voice()

    def start_voice(self) -> None:
        """Start LiveSilvi in a background daemon thread, or enter standby if no API key."""
        try:
            key = get_gemini_api_key()
        except OSError as exc:
            log.warning("Could not read Gemini API key (%s). Entering standby mode.", exc)
            key = None
        if not key:
            log.warning(
                "Gemini API key not found (set GEMINI_API_KEY/GOOGLE_API_KEY, keyring, or gemini_key.txt). "
                "Entering standby mode."
            )
            self.hud.set_voice_state("standby")
            self.dashboard.set_voice_state("standby")
            self.dashboard.append_transcript(
                "System",
                "Voice in standby: Gemini API key not configured. Text UI and tools remain available.",
            )
            return

        if self._voice_thread is not None and self._voice_thread.is_alive():
            return

        from ..voice.realtime.gemini_live import LiveSilvi

        live = LiveSilvi(
            key,
            voice=self.settings.get("voice_name", "Aoede"),
            mic_device=self.settings.get("microphone_device"),
            out_device=self.settings.get("speaker_device"),
            echo_guard=not bool(self.settings.get("headphones", False)),
        )
        live.muted = self._muted
        live.listeners.append(self._voice_listener)
        self._live = live

        def _runner() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._voice_loop = loop
            try:
                loop.run_until_complete(live.run())
            except Exception:
                log.exception("Voice session crashed")
                self.bridge.voice_event.emit("state", {"state": "error"})
            finally:
                try:
                    loop.close()
                except Exception:
                    pass
                self._voice_loop = None

        self._voice_thread = threading.Thread(target=_runner, name="silvi-voice", daemon=True)
        self._voice_thread.start()
        log.info("LiveSilvi voice thread started.")

    def stop_voice(self) -> None:
        """Signal LiveSilvi to stop and wait briefly for clean thread exit."""
        live = self._live
        loop = self._voice_loop
        thread = self._voice_thread
        if live is not None:
            if loop is not None and not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(live.stop_event.set)
                except RuntimeError:
                    pass
            else:
                try:
                    live.stop_event.set()
                except Exception:
                    pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._live = None
        self._voice_thread = None

    def restart_voice(self) -> None:
        log.info("Restarting voice session...")
        self.stop_voice()
        self.hud.set_voice_state("starting")
        self.dashboard.set_voice_state("starting")
        self.start_voice()

    def toggle_mute(self) -> None:
        self._muted = not self._muted
        if self._live is not None:
            self._live.muted = self._muted
        else:
            state = "muted" if self._muted else "standby"
            self.hud.set_voice_state(state)
            self.dashboard.set_voice_state(state, self._active_job_count())
        self._sync_mute_action()
        BUS.emit("voice.mute", muted=self._muted)

    def _sync_mute_action(self) -> None:
        self.act_mute.setChecked(self._muted)
        self.act_mute.setText("Unmute Mic" if self._muted else "Mute Mic")

    def _active_job_count(self) -> int:
        return sum(1 for st in self._active_jobs.values() if st in ("running", "queued"))

    def _voice_listener(self, kind: str, data: dict[str, Any]) -> None:
        """Called from LiveSilvi thread; forwards safely onto Qt GUI thread."""
        self.bridge.voice_event.emit(kind, dict(data))

    def _on_voice_event(self, kind: str, data: dict[str, Any]) -> None:
        if kind == "state":
            state = str(data.get("state", "standby"))
            jobs = self._active_job_count()
            self.hud.set_voice_state(state)
            self.dashboard.set_voice_state(state, jobs)
            self._muted = state == "muted"
            self._sync_mute_action()
            BUS.emit("voice.state", state=state, jobs=jobs)
        elif kind == "level":
            val = float(data.get("value", 0.0))
            self.hud.push_level(val)
            self.dashboard.push_level(val)
        elif kind == "user":
            txt = str(data.get("text", "")).strip()
            if txt:
                self.dashboard.append_transcript("You", txt)
        elif kind in ("silvi", "baba"):
            txt = str(data.get("text", "")).strip()
            if txt:
                self.dashboard.append_transcript("SILVI", txt)
        elif kind == "latency":
            self.dashboard.voice_latency_ms = data.get("ms")
        elif kind == "job":
            jid = data.get("id")
            status = str(data.get("status", ""))
            if jid is not None:
                self._active_jobs[int(jid)] = status
            jobs = self._active_job_count()
            self.hud.set_jobs(jobs)
            self.dashboard.set_voice_state(self.dashboard.voice_state, jobs)
        elif kind == "mcp_confirmation":
            req_id = data.get("request_id")
            req = data.get("request")
            ans = QMessageBox.question(
                self.dashboard if self.dashboard.isVisible() else None,
                "SILVI MCP Confirmation",
                f"Allow external MCP action?\n\n{req}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if self._live is not None and req_id:
                self._live.resolve_mcp_confirmation(req_id, ans == QMessageBox.StandardButton.Yes)
        elif kind == "error":
            log.warning("Voice error event: %s", data.get("error", ""))

    def _on_send_text(self, text: str) -> None:
        live = self._live
        loop = self._voice_loop
        if live is None or loop is None or loop.is_closed():
            self.dashboard.append_transcript("System", "Voice session is not connected; message not sent to LiveSilvi.")
            return
        asyncio.run_coroutine_threadsafe(live.send_text(text), loop)

    def _on_settings_changed(self, new_settings: dict[str, Any]) -> None:
        self.settings.update(new_settings)
        self.hud.settings = self.settings
        self.hud._apply_profile_timer()
        self.hud._update_visibility()
        self.hud.update()
        self._icon = build_silvi_icon(self.settings.get("theme_accent", "#35D7FF"))
        self.setWindowIcon(self._icon)
        self.dashboard.setWindowIcon(self._icon)
        self.tray.setIcon(self._icon)

    def _cleanup(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        log.info("Shutting down SILVI desktop application...")
        self.stop_voice()
        if self._server is not None:
            try:
                self._server.close()
            except Exception:
                pass
            self._server = None
        if hasattr(self, "tray"):
            self.tray.hide()
        if hasattr(self, "hud"):
            self.hud.close()
        if hasattr(self, "dashboard"):
            self.dashboard.close()

    def shutdown(self) -> None:
        self._cleanup()
        self.quit()


def main(console: bool = False) -> int:
    setup_logging(console=console)
    app = SilviApp(sys.argv)
    if app.is_secondary_instance:
        log.info("SILVI is already running; activated existing instance.")
        return 0
    app.start()
    return app.exec()
