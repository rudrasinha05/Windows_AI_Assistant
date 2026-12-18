"""Branding and security verification tests for SILVI."""
from __future__ import annotations

import ast
from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_SILVI = REPO_ROOT / "src" / "silvi"
TESTS_DIR = REPO_ROOT / "tests"
DOCS_DIR = REPO_ROOT / "docs"
GITIGNORE_PATH = REPO_ROOT / ".gitignore"

SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"sk-[0-9A-Za-z]{20,}"),
    re.compile(r"ghp_[0-9A-Za-z]{20,}"),
)

ALLOWED_LEGACY_STRINGS = (
    "BABA-Assistant",
    "LiveBaba",
)


class BrandingTests(unittest.TestCase):
    def test_no_user_facing_legacy_baba_branding_in_silvi(self) -> None:
        violations: list[str] = []
        for py_file in sorted(SRC_SILVI.rglob("*.py")):
            rel = py_file.relative_to(REPO_ROOT).as_posix()
            text = py_file.read_text(encoding="utf-8", errors="replace")
            try:
                tree = ast.parse(text, filename=str(py_file))
            except SyntaxError as exc:
                violations.append(f"{rel}: SyntaxError: {exc}")
                continue

            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    val = node.value
                    if any(allowed in val for allowed in ALLOWED_LEGACY_STRINGS):
                        continue
                    if "BABA" in val or "बाबा" in val:
                        snippet = val.strip().replace("\n", " ")[:90]
                        violations.append(f"{rel}:{node.lineno}: {snippet!r}")

        self.assertEqual(
            violations,
            [],
            "Found legacy BABA/बाबा user-facing branding in src/silvi:\n" + "\n".join(violations),
        )


class SecurityAndGitignoreTests(unittest.TestCase):
    def test_no_hardcoded_api_keys_or_tokens(self) -> None:
        scan_roots = [SRC_SILVI, TESTS_DIR]
        if DOCS_DIR.is_dir():
            scan_roots.append(DOCS_DIR)

        findings: list[str] = []
        for root in scan_roots:
            for path in sorted(root.rglob("*")):
                if not path.is_file() or path.suffix not in {".py", ".md", ".txt", ".json"}:
                    continue
                rel = path.relative_to(REPO_ROOT).as_posix()
                for lineno, line in enumerate(
                    path.read_text(encoding="utf-8", errors="replace").splitlines(),
                    start=1,
                ):
                    for pat in SECRET_PATTERNS:
                        if pat.search(line):
                            findings.append(f"{rel}:{lineno}: matched {pat.pattern}")

        self.assertEqual(
            findings,
            [],
            "Found potential hardcoded API keys/tokens:\n" + "\n".join(findings),
        )

    def test_gitignore_ignores_sensitive_and_runtime_artifacts(self) -> None:
        self.assertTrue(GITIGNORE_PATH.is_file(), ".gitignore is missing")
        lines = {
            line.strip()
            for line in GITIGNORE_PATH.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        required_entries = [
            "gemini_key.txt",
            "*.dpapi",
            "*.db",
            "mcp_secrets/",
            ".venv/",
            "logs/",
            "e2e_logs/",
        ]
        missing = [entry for entry in required_entries if entry not in lines]
        self.assertEqual(missing, [], f".gitignore missing required entries: {missing}")


if __name__ == "__main__":
    unittest.main()
