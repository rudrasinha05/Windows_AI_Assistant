"""End-to-end functional tests for SILVI core, dashboard, and CLI selftest."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from PySide6.QtWidgets import QApplication

from silvi.agents.supervisor import TaskState, TaskSupervisor
from silvi.core.telemetry import TelemetrySampler
from silvi.desktop.dashboard.command_center import SilviCommandCenter
from silvi.memory.store import MemoryStore
from silvi.projects.manager import ProjectManager
from silvi.tools.skills import SkillsRegistry


def _qapp() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class ProjectManagerE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_proj_"))
        self.db_path = self.tmp / "silvi_test.db"

    def test_project_lifecycle_and_ago_guard(self) -> None:
        pm = ProjectManager(db_path=self.db_path, ago_enabled=False)

        with self.assertRaises(PermissionError):
            pm.add_project("ago-1", "Blocked AGO", str(self.tmp), adapter="ago")

        p1 = pm.add_project("alpha", "Alpha App", str(self.tmp / "alpha"))
        p2 = pm.add_project("beta", "Beta App", str(self.tmp / "beta"))
        self.assertEqual(p1.status, "active")
        self.assertEqual(len(pm.list_projects()), 2)

        self.assertTrue(pm.set_active_project("alpha"))
        self.assertFalse(pm.set_active_project("nonexistent"))
        active = pm.get_active_project()
        self.assertIsNotNone(active)
        self.assertEqual(active.id, "alpha")

        pause_msg = pm.control("pause", "alpha")
        self.assertIn("paused", pause_msg)
        self.assertEqual(pm.get_project("alpha").status, "paused")

        cont_msg = pm.control("continue", "alpha")
        self.assertIn("active", cont_msg)
        self.assertEqual(pm.get_project("alpha").status, "active")
        self.assertEqual(p2.id, "beta")


class TaskSupervisorE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_sup_"))
        self.sup = TaskSupervisor(db_path=self.tmp / "tasks.db")

    def test_submit_dedup_transition_and_recover_interrupted(self) -> None:
        t1 = self.sup.submit("proj-1", "Build UI", "Create dashboard")
        t2 = self.sup.submit("proj-1", "Build UI", "Create dashboard")
        self.assertEqual(t1.id, t2.id)
        self.assertEqual(t1.state, TaskState.PENDING)

        running = self.sup.transition(t1.id, TaskState.RUNNING, checkpoint="step-1")
        self.assertIsNotNone(running)
        self.assertEqual(running.state, TaskState.RUNNING)
        self.assertEqual(running.checkpoint, "step-1")

        recovered = self.sup.recover_interrupted()
        self.assertEqual(recovered, 1)
        after = self.sup.get(t1.id)
        self.assertIsNotNone(after)
        self.assertEqual(after.state, TaskState.PAUSED)

        done = self.sup.transition(t1.id, TaskState.COMPLETED, evidence="all tests pass")
        self.assertEqual(done.state, TaskState.COMPLETED)
        self.assertEqual(done.evidence, "all tests pass")


class MemoryStoreE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_mem_"))
        self.mem = MemoryStore(db_path=self.tmp / "memory.db")

    def test_add_search_isolation_delete_and_export(self) -> None:
        m1 = self.mem.add("Use cyan theme", category="preference", project_id="proj-a", verified=True)
        m2 = self.mem.add("Use green theme", category="preference", project_id="proj-b")

        res_a = self.mem.search(query="theme", project_id="proj-a")
        self.assertEqual(len(res_a), 1)
        self.assertEqual(res_a[0].id, m1.id)

        res_b = self.mem.search(query="theme", project_id="proj-b")
        self.assertEqual(len(res_b), 1)
        self.assertEqual(res_b[0].id, m2.id)

        export_path = self.tmp / "export.json"
        self.mem.export_json(export_path, project_id="proj-a")
        exported = json.loads(export_path.read_text(encoding="utf-8"))
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["id"], m1.id)

        self.assertTrue(self.mem.delete(m1.id))
        self.assertFalse(self.mem.delete(m1.id))
        self.assertEqual(self.mem.search(project_id="proj-a"), [])


class SkillsRegistryE2ETests(unittest.TestCase):
    def test_list_enable_disable_and_health_summary(self) -> None:
        reg = SkillsRegistry()
        skills = reg.list_skills()
        self.assertGreaterEqual(len(skills), 5)

        summary_before = reg.health_summary()
        self.assertEqual(summary_before["total"], len(skills))
        self.assertEqual(summary_before["enabled"], len(skills))

        target_id = skills[0].id
        self.assertTrue(reg.set_enabled(target_id, False))
        self.assertFalse(reg.set_enabled("unknown_skill_id", False))
        summary_after = reg.health_summary()
        self.assertEqual(summary_after["enabled"], len(skills) - 1)

        self.assertTrue(reg.set_enabled(target_id, True))


class TelemetrySamplerE2ETests(unittest.TestCase):
    def test_real_cpu_and_ram_snapshot(self) -> None:
        sampler = TelemetrySampler()
        snap = sampler.snapshot(voice_latency_ms=42.0)
        self.assertIn("cpu_percent", snap)
        self.assertIsNotNone(snap["cpu_percent"])
        self.assertGreaterEqual(snap["cpu_percent"], 0.0)
        self.assertLessEqual(snap["cpu_percent"], 100.0)

        mem = snap["memory"]
        self.assertIsInstance(mem, dict)
        self.assertGreater(mem.get("total_gb", 0), 0)
        self.assertGreaterEqual(mem.get("percent", 0), 0)
        self.assertEqual(snap["pid"], os.getpid())
        self.assertEqual(snap["voice_latency_ms"], 42.0)


class SilviCommandCenterE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _qapp()
        self.tmp = Path(tempfile.mkdtemp(prefix="silvi_ui_"))
        db_path = self.tmp / "ui.db"
        self.win = SilviCommandCenter(
            settings={"ui_mode": "COMMAND_CENTER", "graphics_profile": "ECO"},
            projects=ProjectManager(db_path=db_path),
            supervisor=TaskSupervisor(db_path=db_path),
            memory=MemoryStore(db_path=db_path),
            skills=SkillsRegistry(),
        )
        self.win.refresh_timer.stop()

    def tearDown(self) -> None:
        self.win.close()

    def test_pages_refresh_and_send_text_signal(self) -> None:
        for _, key in self.win.NAV_ITEMS:
            self.win.show_page(key)
            self.win._refresh_page(key)
            self.assertEqual(self.win.stack.currentWidget(), self.win._pages[key])

        received: list[str] = []
        self.win.send_text_requested.connect(received.append)
        self.win.chat_input.setText("Hello SILVI")
        self.win._submit_input(self.win.chat_input)
        self.assertEqual(received, ["Hello SILVI"])
        self.assertEqual(self.win.chat_input.text(), "")


class SilviCliSelftestE2ETests(unittest.TestCase):
    def test_python_m_silvi_selftest_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory(prefix="silvi_selftest_") as tmp_home:
            env = os.environ.copy()
            env["PYTHONPATH"] = str(SRC_DIR)
            env["QT_QPA_PLATFORM"] = "offscreen"
            env["SILVI_HOME"] = tmp_home
            res = subprocess.run(
                [sys.executable, "-m", "silvi", "--selftest"],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                res.returncode,
                0,
                f"python -m silvi --selftest failed (rc={res.returncode}):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
            )


if __name__ == "__main__":
    unittest.main()
