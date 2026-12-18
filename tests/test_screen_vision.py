"""Functional and security QA tests for SILVI Screen Vision, Live Screen tab, and Agent Constellation."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QWidget

from silvi.agents.supervisor import TaskState, TaskSupervisor
from silvi.desktop.computer_use.operator import DesktopOperator, HAS_WIN32, WindowInfo
from silvi.desktop.dashboard.command_center import AgentConstellationWidget, SilviCommandCenter
from silvi.desktop.screen_vision import ActionOverlay, LiveScreenCapturer, ScreenAnalyzer
from silvi.memory.store import MemoryStore
from silvi.projects.manager import ProjectManager
from silvi.security.permissions import PermissionManager
from silvi.tools.skills import SkillsRegistry


def _qapp() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _sample_png_bytes() -> bytes:
    img = QImage(64, 48, QImage.Format.Format_RGBA8888)
    img.fill(QColor("#102030"))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba.data())


class LiveScreenCapturerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _qapp()
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_cap_"))
        self.pm = PermissionManager(audit_path=self.tmp / "audit.jsonl")
        self.capturer = LiveScreenCapturer(permissions=self.pm)

    def tearDown(self) -> None:
        self.capturer.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_grab_once_returns_valid_qimage_and_monitors_listed(self) -> None:
        monitors = self.capturer.list_monitors()
        self.assertGreaterEqual(len(monitors), 1)
        self.assertGreater(monitors[0]["width"], 0)
        self.assertGreater(monitors[0]["height"], 0)

        img, ts = self.capturer.grab_once(monitor_index=0)
        self.assertIsNotNone(img)
        assert img is not None
        self.assertFalse(img.isNull())
        self.assertGreater(img.width(), 0)
        self.assertGreater(img.height(), 0)
        self.assertGreater(ts, 0.0)

    def test_start_emits_multiple_frames_pause_resume_and_stop(self) -> None:
        frames: list[tuple[int, int, float]] = []
        states: list[str] = []
        self.capturer.frame_ready.connect(lambda img, ts: frames.append((img.width(), img.height(), ts)))
        self.capturer.state_changed.connect(states.append)

        self.capturer.start(monitor_index=0, fps=10)
        self.assertEqual(self.capturer.state, "running")

        deadline = time.monotonic() + 1.5
        while len(frames) < 2 and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.02)

        self.assertGreaterEqual(len(frames), 2, f"Expected >= 2 frames at 10 FPS, got {len(frames)}")
        for w, h, ts in frames:
            self.assertGreater(w, 0)
            self.assertGreater(h, 0)
            self.assertGreater(ts, 0.0)

        self.capturer.pause()
        self.assertEqual(self.capturer.state, "paused")
        self.capturer.resume()
        self.assertEqual(self.capturer.state, "running")

        self.capturer.stop()
        self.assertEqual(self.capturer.state, "stopped")
        self.assertIn("running", states)
        self.assertIn("stopped", states)

    def test_real_windows_qpa_capture_dimensions(self) -> None:
        """Verify real Windows desktop capture in a non-offscreen subprocess when display is present."""
        env = os.environ.copy()
        env.pop("QT_QPA_PLATFORM", None)
        env["PYTHONPATH"] = str(SRC_DIR)
        env["SILVI_HOME"] = str(self.tmp / "home")
        code = (
            "import json, pathlib, tempfile, time\n"
            "from PySide6.QtWidgets import QApplication\n"
            "app = QApplication([])\n"
            "from silvi.security.permissions import PermissionManager\n"
            "from silvi.desktop.screen_vision import LiveScreenCapturer\n"
            "pm = PermissionManager(audit_path=pathlib.Path(tempfile.mkdtemp())/'a.jsonl')\n"
            "cap = LiveScreenCapturer(pm)\n"
            "img, ts = cap.grab_once(0)\n"
            "frames = []\n"
            "cap.frame_ready.connect(lambda i, t: frames.append((i.width(), i.height())))\n"
            "cap.start(fps=10)\n"
            "t0 = time.monotonic()\n"
            "while len(frames) < 2 and time.monotonic() - t0 < 1.5:\n"
            "    app.processEvents()\n"
            "    time.sleep(0.02)\n"
            "cap.stop()\n"
            "print(json.dumps({'platform': app.platformName(), 'ok': bool(img and not img.isNull()), "
            "'w': img.width() if img else 0, 'h': img.height() if img else 0, "
            "'frames': len(frames), 'state': cap.state}))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(res.returncode, 0, f"Real capture subprocess failed:\n{res.stderr}")
        payload = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertTrue(payload["ok"])
        self.assertGreater(payload["w"], 0)
        self.assertGreater(payload["h"], 0)
        self.assertGreaterEqual(payload["frames"], 2)
        self.assertEqual(payload["state"], "stopped")

    def test_sensitive_window_masks_captured_image(self) -> None:
        fake_win = WindowInfo(
            hwnd=999,
            title="1Password - Master Password Vault",
            class_name="VaultWin",
            pid=1234,
            rect=(0, 0, 400, 300),
        )
        with patch.object(self.capturer, "_active_window", return_value=fake_win):
            img, _ = self.capturer.grab_once(monitor_index=0)
        self.assertIsNotNone(img)
        assert img is not None
        self.assertFalse(img.isNull())
        # Corner pixel should match the solid dark mask background QColor(10, 12, 20)
        corner = img.pixelColor(2, 2)
        self.assertEqual((corner.red(), corner.green(), corner.blue()), (10, 12, 20))


class ActionOverlayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _qapp()
        self.overlay = ActionOverlay()

    def tearDown(self) -> None:
        self.overlay.clear()
        self.overlay.close()

    def test_highlight_rect_and_clear_without_stealing_focus(self) -> None:
        flags = self.overlay.windowFlags()
        self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
        self.assertTrue(bool(flags & Qt.WindowType.WindowTransparentForInput))
        self.assertTrue(bool(flags & Qt.WindowType.WindowDoesNotAcceptFocus))
        self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
        self.assertEqual(self.overlay.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertTrue(self.overlay.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
        self.assertTrue(self.overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))

        host = QWidget()
        host.setWindowTitle("Focus Anchor Window")
        host.resize(300, 200)
        host.show()
        host.activateWindow()
        host.setFocus()
        self.app.processEvents()

        fg_before = None
        if HAS_WIN32:
            import win32gui
            fg_before = win32gui.GetForegroundWindow()

        try:
            self.overlay.highlight_rect(80, 90, 280, 180, label="SILVI Target", color="#35D7FF", duration_ms=0)
            self.app.processEvents()

            self.assertTrue(self.overlay.isVisible())
            self.assertFalse(self.overlay.hasFocus())
            self.assertIsNone(self.app.focusWidget() if self.app.focusWidget() is self.overlay else None)
            if self.app.platformName() != "offscreen":
                self.assertIsNot(self.app.activeWindow(), self.overlay)

            if HAS_WIN32 and fg_before:
                import win32gui
                fg_after = win32gui.GetForegroundWindow()
                self.assertNotEqual(fg_after, int(self.overlay.winId()))

            rendered = self.overlay.grab()
            self.assertFalse(rendered.isNull())
            self.assertGreater(rendered.width(), 0)
            self.assertGreater(rendered.height(), 0)

            self.overlay.clear()
            self.app.processEvents()
            self.assertFalse(self.overlay.isVisible())
            self.assertTrue(self.overlay._rect.isNull())
        finally:
            host.close()

        # Also verify real Windows QPA window-manager focus non-stealing
        env = os.environ.copy()
        env.pop("QT_QPA_PLATFORM", None)
        env["PYTHONPATH"] = str(SRC_DIR)
        code = (
            "import json\n"
            "from PySide6.QtWidgets import QApplication, QWidget\n"
            "app = QApplication([])\n"
            "if app.platformName() == 'offscreen':\n"
            "    print(json.dumps({'skipped': True}))\n"
            "else:\n"
            "    from silvi.desktop.screen_vision import ActionOverlay\n"
            "    host = QWidget(); host.resize(260, 180); host.show(); host.activateWindow(); host.setFocus()\n"
            "    app.processEvents()\n"
            "    ov = ActionOverlay()\n"
            "    ov.highlight_rect(100, 100, 260, 180, 'QA', duration_ms=0)\n"
            "    app.processEvents()\n"
            "    stole_active = (app.activeWindow() is ov)\n"
            "    has_focus = ov.hasFocus()\n"
            "    visible = ov.isVisible()\n"
            "    ov.clear(); app.processEvents()\n"
            "    cleared = not ov.isVisible()\n"
            "    ov.close(); host.close()\n"
            "    print(json.dumps({'skipped': False, 'visible': visible, 'stole_active': stole_active, "
            "'has_focus': has_focus, 'cleared': cleared}))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        info = json.loads(res.stdout.strip().splitlines()[-1])
        if not info.get("skipped"):
            self.assertTrue(info["visible"])
            self.assertFalse(info["stole_active"])
            self.assertFalse(info["has_focus"])
            self.assertTrue(info["cleared"])


class ScreenAnalyzerSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_ana_"))
        self.pm = PermissionManager(audit_path=self.tmp / "audit.jsonl")
        self.op = DesktopOperator(permissions=self.pm)
        self.analyzer = ScreenAnalyzer(permissions=self.pm, operator=self.op)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cloud_unauthorized_denies_upload_and_returns_local_facts(self) -> None:
        png_bytes = _sample_png_bytes()
        with patch("silvi.desktop.screen_vision.analyzer.get_gemini_api_key") as mock_key:
            mock_key.return_value = "FAKE_KEY_SHOULD_NOT_BE_READ"
            res = self.analyzer.analyze(
                image_bytes=png_bytes,
                question="What buttons are visible?",
                cloud_authorized=False,
            )
            mock_key.assert_not_called()

        self.assertFalse(res["cloud_used"])
        self.assertIn("local_facts", res)
        self.assertIsInstance(res["local_facts"], dict)
        self.assertIn("window", res["local_facts"])
        self.assertIn("controls", res["local_facts"])
        self.assertIn("authorization", res["message"].lower())

    def test_sensitive_window_blocks_local_controls_and_cloud_even_when_authorized(self) -> None:
        sens_win = WindowInfo(
            hwnd=777,
            title="Windows Security - Credential Prompt",
            class_name="Credential Dialog Xaml Host",
            pid=4321,
            rect=(10, 10, 500, 400),
        )
        with patch.object(self.op, "get_active_window", return_value=sens_win), patch(
            "silvi.desktop.screen_vision.analyzer.get_gemini_api_key", return_value="TEST_KEY_NOT_USED"
        ):
            res = self.analyzer.analyze(
                image_bytes=_sample_png_bytes(),
                question="Read prompt",
                cloud_authorized=True,
            )

        self.assertFalse(res["cloud_used"])
        self.assertEqual(res["local_facts"]["window"]["title"], "[SENSITIVE WINDOW]")
        self.assertEqual(res["local_facts"]["controls"], [])
        self.assertIn("sensitive window", res["message"].lower())


class CommandCenterScreenAndConstellationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _qapp()
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_cc_"))
        db_path = self.tmp / "cc.db"
        pm = PermissionManager(audit_path=self.tmp / "audit.jsonl")
        self.sup = TaskSupervisor(db_path=db_path)
        self.win = SilviCommandCenter(
            settings={"ui_mode": "COMMAND_CENTER", "graphics_profile": "ECO"},
            projects=ProjectManager(db_path=db_path),
            supervisor=self.sup,
            memory=MemoryStore(db_path=db_path),
            skills=SkillsRegistry(),
            desktop_op=DesktopOperator(permissions=pm),
        )
        self.win.refresh_timer.stop()

    def tearDown(self) -> None:
        self.win.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_live_screen_tab_controls_privacy_and_shortcut(self) -> None:
        nav_keys = [k for _, k in self.win.NAV_ITEMS]
        self.assertEqual(len(nav_keys), 12)
        self.assertIn("screen", nav_keys)
        self.assertEqual(nav_keys.index("screen"), nav_keys.index("chat") + 1)

        self.win.show_page("screen")
        self.assertEqual(self.win.stack.currentWidget(), self.win._pages["screen"])
        self.assertFalse(self.win.chk_cloud_vision.isChecked())
        self.assertFalse(self.win.chk_action_overlay.isChecked())
        self.assertEqual(self.win.screen_privacy_badge.text(), "CAPTURE: OFF")

        # Start / Pause / Resume / Stop lifecycle
        self.win.btn_screen_start.click()
        self.assertEqual(self.win.screen_capturer.state, "running")
        self.assertEqual(self.win.screen_privacy_badge.text(), "LIVE CAPTURE ACTIVE")

        self.win.btn_screen_pause.click()
        self.assertEqual(self.win.screen_capturer.state, "paused")
        self.assertEqual(self.win.screen_privacy_badge.text(), "CAPTURE: PAUSED")

        self.win.btn_screen_resume.click()
        self.assertEqual(self.win.screen_capturer.state, "running")
        self.assertEqual(self.win.screen_privacy_badge.text(), "LIVE CAPTURE ACTIVE")

        self.win.btn_screen_stop.click()
        self.assertEqual(self.win.screen_capturer.state, "stopped")
        self.assertEqual(self.win.screen_privacy_badge.text(), "CAPTURE: OFF")

        # Single screenshot updates preview & timestamp
        self.win.btn_capture_shot.click()
        self.assertIsNotNone(self.win._last_screen_image)
        pix = self.win.screen_preview.pixmap()
        self.assertFalse(pix.isNull())
        self.assertNotEqual(self.win.screen_ts_label.text(), "Last frame: --")

        # Cloud vision denied when checkbox left unchecked
        self.win.screen_question_input.setText("What is on screen right now?")
        self.win.btn_screen_analyze.click()
        analysis_txt = self.win.screen_analysis_output.toPlainText()
        self.assertIn("Cloud Vision Used: No", analysis_txt)
        self.assertIn("authorization", analysis_txt.lower())

        # Action overlay toggle
        self.win.chk_action_overlay.setChecked(True)
        self.win.chk_action_overlay.setChecked(False)
        self.assertFalse(self.win.action_overlay.isVisible())

        # Universal search jump (Ctrl+K handler)
        self.win.show_page("home")
        self.win._focus_search()
        self.win.search_box.setText("live screen")
        self.assertEqual(self.win.stack.currentWidget(), self.win._pages["screen"])

    def test_agent_constellation_widget_offscreen_paint(self) -> None:
        task = self.sup.submit("proj-qa", "Verify Constellation", "Render active node ring")
        self.sup.transition(task.id, TaskState.RUNNING, checkpoint="painting")

        self.win.show_page("agents")
        self.assertIsInstance(self.win.agent_constellation, AgentConstellationWidget)

        pix = self.win.agent_constellation.grab()
        self.assertFalse(pix.isNull())
        self.assertGreaterEqual(pix.width(), 600)
        self.assertGreaterEqual(pix.height(), 250)

        img = pix.toImage()
        sampled_colors = {
            img.pixel(x, y)
            for x in range(20, img.width() - 20, 35)
            for y in range(20, img.height() - 20, 25)
        }
        self.assertGreater(len(sampled_colors), 3, "Constellation widget should paint hub, rings, and agent nodes")


if __name__ == "__main__":
    unittest.main(verbosity=2)
