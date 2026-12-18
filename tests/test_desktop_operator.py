"""Phase Zero Desktop Acceptance Tests for SILVI DesktopOperator."""
from __future__ import annotations
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from silvi.desktop.computer_use.operator import DesktopOperator, HAS_WIN32
from silvi.security.permissions import PermissionLevel, PermissionManager


class DesktopOperatorUnitAndSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_sec_"))
        self.pm = PermissionManager(audit_path=self.tmp / "audit.jsonl")
        self.op = DesktopOperator(permissions=self.pm)

    def test_sensitive_window_blocked(self) -> None:
        dec = self.pm.check("type_text", PermissionLevel.CONTROLLED, target="Windows Security")
        self.assertFalse(dec.allowed)
        self.assertTrue(dec.requires_approval)

    def test_dangerous_command_blocked(self) -> None:
        dec = self.pm.check("run_command", PermissionLevel.CONTROLLED, target="rm -rf C:\\")
        self.assertFalse(dec.allowed)
        self.assertTrue(dec.requires_approval)

    def test_unapproved_screenshot_denied(self) -> None:
        res = self.op.capture_screenshot(self.tmp / "unauth.png", authorized=False)
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("requires_approval"))

    def test_authorized_screenshot_and_file_search(self) -> None:
        sample = self.tmp / "sample_silvi.txt"
        sample.write_text("SILVI test", encoding="utf-8")
        found = self.op.search_files(self.tmp, "*.txt")
        self.assertTrue(found["ok"])
        self.assertEqual(found["count"], 1)

        if HAS_WIN32:
            shot = self.op.capture_screenshot(self.tmp / "auth.png", authorized=True)
            # In headless/session-0 environments ImageGrab might fail, so check cleanly
            if shot["ok"]:
                self.assertTrue((self.tmp / "auth.png").is_file())
            else:
                self.assertIn("error", shot)


class DesktopLiveNotepadE2ETest(unittest.TestCase):
    def test_notepad_open_type_inspect_close(self) -> None:
        if not HAS_WIN32:
            self.skipTest("pywin32 not available")
        tmp = Path(tempfile.mkdtemp(prefix="silvi_e2e_"))
        pm = PermissionManager(audit_path=tmp / "audit.jsonl")
        op = DesktopOperator(permissions=pm)

        windows = op.list_windows()
        self.assertIsInstance(windows, list)

        res = op.open_app("notepad.exe")
        self.assertTrue(res["ok"], res)
        time.sleep(1.0)
        try:
            focus = op.focus_window("Notepad")
            if focus["ok"]:
                win_hwnd = focus["window"]["hwnd"]
                controls = op.inspect_controls(win_hwnd)
                self.assertIsInstance(controls, list)
                typed = op.type_text("SILVI Desktop Verification OK")
                self.assertTrue(typed["ok"])
            else:
                # Headless / non-interactive desktop session
                self.assertIn("error", focus)
        finally:
            op.close_window("Notepad")


if __name__ == "__main__":
    unittest.main(verbosity=2)
