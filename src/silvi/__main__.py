"""CLI entry point for `python -m silvi`."""
from __future__ import annotations
import argparse
import sys


def run_selftest() -> int:
    """Verify config, DB init, telemetry, skills, and desktop operator."""
    from silvi.agents.supervisor import TaskSupervisor
    from silvi.core.config import load as load_config
    from silvi.core.runtime import setup_logging
    from silvi.core.telemetry import TelemetrySampler
    from silvi.desktop.computer_use.operator import DesktopOperator
    from silvi.memory.store import MemoryStore
    from silvi.projects.manager import ProjectManager
    from silvi.security.secrets import get_gemini_api_key
    from silvi.tools.skills import SkillsRegistry

    try:
        setup_logging(console=True)
    except OSError:
        import logging
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    checks: list[tuple[str, bool, str]] = []

    try:
        cfg = load_config()
        ok = isinstance(cfg, dict) and "assistant_name" in cfg and "ui_mode" in cfg
        checks.append(("config", ok, f"assistant={cfg.get('assistant_name')}, profile={cfg.get('graphics_profile')}"))
    except Exception as exc:
        checks.append(("config", False, str(exc)))

    try:
        pm = ProjectManager()
        ts = TaskSupervisor()
        ms = MemoryStore()
        projs = pm.list_projects()
        tasks = ts.list_tasks()
        mems = ms.search(limit=1)
        checks.append(("db_init", True, f"projects={len(projs)}, tasks={len(tasks)}, memory_sample={len(mems)}"))
    except Exception as exc:
        checks.append(("db_init", False, str(exc)))

    try:
        snap = TelemetrySampler().snapshot()
        ok = isinstance(snap, dict) and "pid" in snap and "memory" in snap
        mem = snap.get("memory", {})
        checks.append(("telemetry", ok, f"pid={snap.get('pid')}, cpu={snap.get('cpu_percent')}%, ram={mem.get('percent')}%"))
    except Exception as exc:
        checks.append(("telemetry", False, str(exc)))

    try:
        summary = SkillsRegistry().health_summary()
        ok = summary.get("total", 0) > 0 and summary.get("healthy", 0) > 0
        checks.append(("skills", ok, f"total={summary.get('total')}, enabled={summary.get('enabled')}, healthy={summary.get('healthy')}"))
    except Exception as exc:
        checks.append(("skills", False, str(exc)))

    try:
        op = DesktopOperator()
        wins = op.list_windows()
        ok = isinstance(wins, list)
        checks.append(("desktop_operator", ok, f"windows_detected={len(wins)}"))
    except Exception as exc:
        checks.append(("desktop_operator", False, str(exc)))

    try:
        key_present = bool(get_gemini_api_key())
    except OSError as exc:
        key_present = False
        print(f"[selftest] gemini_key_check_warning={exc}")
    print(f"[selftest] gemini_key_configured={key_present}")
    all_ok = True
    for name, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        print(f"[selftest] {name}: {status} ({detail})")
        if not ok:
            all_ok = False
    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="silvi", description="SILVI — My Windows AI Assistant")
    parser.add_argument("--console", action="store_true", help="Enable console logging alongside GUI")
    parser.add_argument("--selftest", action="store_true", help="Run subsystem self-tests and exit")
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()

    from silvi.desktop.app import main as desktop_main
    return desktop_main(console=args.console)


if __name__ == "__main__":
    raise SystemExit(main())
