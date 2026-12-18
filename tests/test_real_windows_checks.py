"""Real Windows hardware, provider, and non-offscreen GUI render verification tests for SILVI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from PySide6.QtGui import QImage

from silvi.agents.supervisor import TaskSupervisor

GUI_VERIFY_SCREENSHOT_PATH = Path(
    r"C:\Users\rudra\.gemini\antigravity\brain\0c9d32e6-fe98-4bd3-ad1f-ae4dd91dfb56\silvi_gui_verify.png"
)
QA_ARTIFACT_SCREENSHOT_PATH = Path(
    r"C:\Users\rudra\.gemini\antigravity\brain\92f391f8-927e-430a-8cdc-43e30411d4c3\silvi_gui_verify.png"
)

SECRET_LEAK_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z\-_]{20,}|ghp_[0-9A-Za-z]{20,})")


class RealWindowsAudioProbeTests(unittest.TestCase):
    def test_probe_windows_audio_devices(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            self.skipTest(f"sounddevice not installed: {exc}")

        devices = list(sd.query_devices())
        if len(devices) == 0:
            self.skipTest("0 Windows audio devices detected on host")

        input_names = [
            str(d.get("name", "")).strip()
            for d in devices
            if int(d.get("max_input_channels", 0) or 0) > 0
        ]
        output_names = [
            str(d.get("name", "")).strip()
            for d in devices
            if int(d.get("max_output_channels", 0) or 0) > 0
        ]

        print(
            f"\n[AUDIO PROBE] total={len(devices)} | "
            f"inputs={len(input_names)} ({input_names[:5]}) | "
            f"outputs={len(output_names)} ({output_names[:5]})"
        )
        self.assertGreater(len(devices), 0)
        self.assertGreater(len(input_names) + len(output_names), 0)


class RealProviderProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_prov_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_task_supervisor_probe_providers(self) -> None:
        sup = TaskSupervisor(db_path=self.tmp / "providers.db")
        providers = sup.probe_providers()

        expected = {"gemini", "ollama", "hermes", "claude", "codex"}
        self.assertEqual(set(providers.keys()), expected)

        available_names: list[str] = []
        for name in ("gemini", "ollama", "hermes", "claude", "codex"):
            info = providers[name]
            self.assertIsInstance(info, dict)
            self.assertIn("available", info)
            self.assertIsInstance(info["available"], bool)
            self.assertIn("detail", info)
            self.assertIsInstance(info["detail"], str)
            self.assertIsNone(
                SECRET_LEAK_RE.search(info["detail"]),
                f"Provider '{name}' leaked secret pattern in detail",
            )
            if info["available"]:
                available_names.append(name)

        self.assertIn("models", providers["ollama"])
        self.assertIsInstance(providers["ollama"]["models"], list)
        print(
            f"\n[PROVIDER PROBE] available={available_names} | "
            + ", ".join(f"{k}={v['available']} ({v['detail']})" for k, v in providers.items())
        )


class RealWindowsGuiRenderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_gui_real_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_real_non_offscreen_hud_and_command_center_screenshot(self) -> None:
        candidate_paths = [
            str(GUI_VERIFY_SCREENSHOT_PATH),
            str(QA_ARTIFACT_SCREENSHOT_PATH),
            str(self.tmp / "silvi_gui_verify.png"),
        ]

        script = """
import json
import pathlib
import sys
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import QApplication

app = QApplication([])
platform_name = app.platformName()
screens = QGuiApplication.screens()
if platform_name == "offscreen" or not screens:
    print(json.dumps({"status": "UNVERIFIED", "reason": f"headless platform={platform_name}, screens={len(screens)}"}))
    sys.exit(0)

from silvi.agents.supervisor import TaskState, TaskSupervisor
from silvi.desktop.computer_use.operator import DesktopOperator
from silvi.desktop.dashboard.command_center import SilviCommandCenter
from silvi.desktop.hud.ambient_hud import AmbientHud
from silvi.memory.store import MemoryStore
from silvi.projects.manager import ProjectManager
from silvi.security.permissions import PermissionManager
from silvi.tools.skills import SkillsRegistry

tmp = pathlib.Path(tempfile.mkdtemp(prefix="silvi_render_sub_"))
db = tmp / "verify.db"
pm = PermissionManager(audit_path=tmp / "audit.jsonl")
sup = TaskSupervisor(db_path=db)
t = sup.submit("silvi-qa", "Real Windows GUI Verification", "Verify live HUD, Orb, Screen & Constellation")
sup.transition(t.id, TaskState.RUNNING, checkpoint="rendering")

hud = AmbientHud({"hud_mode": "always", "graphics_profile": "BALANCED"})
hud.set_voice_state("listening")
hud.push_level(0.75)
hud._tick()
hud.show()
app.processEvents()
hud_pix = hud.grab()

win = SilviCommandCenter(
    settings={"ui_mode": "COMMAND_CENTER", "graphics_profile": "BALANCED"},
    projects=ProjectManager(db_path=db),
    supervisor=sup,
    memory=MemoryStore(db_path=db),
    skills=SkillsRegistry(),
    desktop_op=DesktopOperator(permissions=pm),
)
win.refresh_timer.stop()
win.set_voice_state("listening", jobs_active=1)
win.push_level(0.7)
win.show()
app.processEvents()

# Render Home (SilviOrb), Live Screen (real desktop frame), and Agents (AgentConstellationWidget)
win.show_page("home")
app.processEvents()
home_pix = win.grab()

win.show_page("screen")
win._capture_single_screenshot()
app.processEvents()
screen_pix = win.grab()

win.show_page("agents")
app.processEvents()
agents_pix = win.grab()

# Compose verification sheet with AmbientHud + Home + Live Screen + Agent Constellation
w = max(home_pix.width(), 1160)
pad = 18
header_h = hud_pix.height() + 36
canvas_h = header_h + home_pix.height() + screen_pix.height() + agents_pix.height() + pad * 4
canvas = QImage(w + pad * 2, canvas_h, QImage.Format.Format_ARGB32)
canvas.fill(QColor("#050811"))

p = QPainter(canvas)
p.setPen(QColor("#E8F2FF"))
f = QFont("Segoe UI", 11)
f.setBold(True)
p.setFont(f)
p.drawText(pad, 24, f"SILVI Real Windows GUI Verification (QPA={platform_name})")
p.drawPixmap(pad + (w - hud_pix.width()) // 2, 32, hud_pix)

y = header_h + pad
for pix in (home_pix, screen_pix, agents_pix):
    p.drawPixmap(pad, y, pix)
    y += pix.height() + pad
p.end()

saved = False
saved_file = None
for cand in sys.argv[1:]:
    cand_path = pathlib.Path(cand)
    try:
        cand_path.parent.mkdir(parents=True, exist_ok=True)
        if canvas.save(str(cand_path), "PNG") and cand_path.is_file():
            saved = True
            saved_file = cand_path
            break
    except OSError:
        continue

win.close()
hud.close()
app.processEvents()

print(json.dumps({
    "status": "PASS" if saved and saved_file is not None else "FAIL",
    "platform": platform_name,
    "path": str(saved_file) if saved_file else sys.argv[1],
    "width": canvas.width(),
    "height": canvas.height(),
    "hud_size": [hud_pix.width(), hud_pix.height()],
}))
"""
        env = os.environ.copy()
        env.pop("QT_QPA_PLATFORM", None)
        env["PYTHONPATH"] = str(SRC_DIR)
        env["SILVI_HOME"] = str(self.tmp / "silvi_home")

        res = subprocess.run(
            [sys.executable, "-c", script, *candidate_paths],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

        self.assertEqual(
            res.returncode,
            0,
            f"Non-offscreen GUI render subprocess crashed (rc={res.returncode}):\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
        )
        self.assertNotIn(
            "Error calling Python override",
            res.stderr,
            f"Qt virtual override raised Python exception during GUI render:\n{res.stderr}",
        )
        self.assertNotIn(
            "Traceback (most recent call last)",
            res.stderr,
            f"Unexpected Python traceback during GUI render:\n{res.stderr}",
        )

        payload = json.loads(res.stdout.strip().splitlines()[-1])
        if payload.get("status") == "UNVERIFIED":
            self.skipTest(f"UNVERIFIED: {payload.get('reason')}")

        self.assertEqual(payload.get("status"), "PASS", payload)
        saved_path = Path(payload["path"])
        self.assertTrue(saved_path.is_file(), f"Screenshot not found at {saved_path}")
        self.assertGreater(saved_path.stat().st_size, 10_000)
        verify_img = QImage(str(saved_path))
        self.assertFalse(verify_img.isNull())
        self.assertGreater(verify_img.width(), 1000)
        self.assertGreater(verify_img.height(), 1000)
        print(
            f"\n[GUI RENDER] PASS ({payload['platform']}) -> {saved_path} "
            f"({verify_img.width()}x{verify_img.height()}, {saved_path.stat().st_size} bytes)"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
