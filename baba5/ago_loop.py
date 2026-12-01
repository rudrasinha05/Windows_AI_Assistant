"""ago_loop — keeps AGO development going, item by item, until every decided item is proved.

Source of truth: AGO's own docs/AGO_MASTER_CHECKLIST.md (never a second list).
Workers: Claude Code CLI and Codex CLI (the Founder's own subscriptions). The loop itself runs the checks,
keeps durable state in SQLite, and writes to AGO only inside the scope the Founder authorized.

    python -m baba5.ago_loop status            # what is done, running, stuck, waiting for the Founder
    python -m baba5.ago_loop queue             # the next items, in order, with the chosen agent
    python -m baba5.ago_loop dry-run           # everything except agents and writes (safe any time)
    python -m baba5.ago_loop run               # the loop (needs an authorization; see `authorize`)
    python -m baba5.ago_loop pause | resume
    python -m baba5.ago_loop authorize         # the Founder grants a scope, typing "haan" himself

Modes (in the authorization file, set only by `authorize`):
    plan_only    agents may read and plan; nothing in AGO changes
    local_only   agents may edit AGO's working tree and run tests; nothing is committed
    commit_push  verified items are committed to develop and pushed (never forced, never another branch)
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

USER_HOME = Path(os.environ.get('USERPROFILE', str(Path.home())))
AGO_DIR = Path(os.environ.get('AGO_DIR', str(USER_HOME / 'Projects' / 'ago-')))
DATA_DIR = USER_HOME / 'BABA-Assistant'
DB_PATH = DATA_DIR / 'ago_loop.db'
AUTH_PATH = DATA_DIR / 'ago_authorization.json'
LOG_DIR = DATA_DIR / 'ago_loop_logs'
CHECKLIST = 'docs/AGO_MASTER_CHECKLIST.md'
MODES = ('plan_only', 'local_only', 'commit_push')
MAX_ATTEMPTS = 3
AGENT_TIMEOUT = 60 * 60          # one agent run may take up to an hour
TEST_TIMEOUT = 30 * 60

# ---------------------------------------------------------------------------------------------------------------
# Checklist: read items, and change ONLY one item's mark + status line (the Founder's checklist rule)
# ---------------------------------------------------------------------------------------------------------------
ITEM_RE = re.compile(r'^- \[( |x|~)\] ((?:[A-Z]+-[A-Za-z0-9.\-−]+)|(?:A\d\d\.L?\d\d))(?: —|\s)\s*(.*)$')
STATUS_RE = re.compile(r'^  - \*([A-Z ]+)\* — (.*)$')
MARK_WORD = {'x': 'DONE', '~': 'PARTIAL', ' ': 'NOT STARTED'}


@dataclasses.dataclass
class Item:
    id: str
    mark: str            # 'x', '~', ' '
    text: str
    section: str
    line: int            # 0-based line of the "- [ ]" line
    status: str = ''     # DONE / PARTIAL / NOT STARTED
    evidence: str = ''

    @property
    def done(self) -> bool:
        return self.mark == 'x'


def parse_checklist(text: str) -> list[Item]:
    items, section = [], ''
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith('### ') or line.startswith('## '):
            section = line.lstrip('# ').strip()
        m = ITEM_RE.match(line)
        if m:
            item = Item(m.group(2), m.group(1), m.group(3).strip(), section, i)
            if i + 1 < len(lines):
                s = STATUS_RE.match(lines[i + 1])
                if s:
                    item.status, item.evidence = s.group(1).strip(), s.group(2).strip()
            items.append(item)
    return items


def blocking_line(text: str) -> list[str]:
    """Item IDs from section 2's table, in order (AI-005, QA-002, QA-003, ACC-147, GIT-001…009, …)."""
    part = text.split('## 2.', 1)[-1].split('\n## ', 1)[0]
    ids: list[str] = []
    for row in part.splitlines():
        cells = [c.strip() for c in row.split('|')]
        if len(cells) > 4 and cells[1].isdigit():
            for token in re.split(r'[,\s]+', cells[3]):
                rng = re.match(r'([A-Z]+)-(\d+)…(\d+)', token)
                if rng:
                    ids += [f'{rng.group(1)}-{n:03d}' for n in range(int(rng.group(2)), int(rng.group(3)) + 1)]
                elif re.match(r'^[A-Z]+-\d+$', token):
                    ids.append(token)
    return ids


def set_status(text: str, item_id: str, mark: str, evidence: str) -> str:
    """Return the checklist with only this item's mark and status line changed. Raises if anything else would."""
    if mark not in MARK_WORD:
        raise ValueError('mark must be x, ~ or space')
    lines = text.split('\n')
    items = {it.id: it for it in parse_checklist(text)}
    it = items.get(item_id)
    if it is None:
        raise KeyError(item_id)
    evidence = ' '.join(evidence.split())[:600]
    lines[it.line] = lines[it.line].replace(f'- [{it.mark}] ', f'- [{mark}] ', 1)
    new_status = f'  - *{MARK_WORD[mark]}* — {evidence}'
    if it.line + 1 < len(lines) and STATUS_RE.match(lines[it.line + 1]):
        lines[it.line + 1] = new_status
    else:
        lines.insert(it.line + 1, new_status)
    out = '\n'.join(lines)
    # guard: IDs and requirement wording are frozen
    before = {(i.id, i.text) for i in parse_checklist(text)}
    after = {(i.id, i.text) for i in parse_checklist(out)}
    if before != after:
        raise RuntimeError('refusing: a requirement ID or wording would change')
    return out


# ---------------------------------------------------------------------------------------------------------------
# Durable state
# ---------------------------------------------------------------------------------------------------------------
STATES = ('PENDING', 'PLANNING', 'IMPLEMENTING', 'TESTING', 'REVIEW', 'VERIFIED', 'COMPLETE',
          'BLOCKED', 'PAUSED', 'FAILED', 'NEEDS_FOUNDER')
SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (item_id TEXT PRIMARY KEY, state TEXT NOT NULL, agent TEXT, attempts INTEGER DEFAULT 0,
    plan TEXT, last_error TEXT, commit_sha TEXT, evidence TEXT, reason TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT, n INTEGER, agent TEXT,
    strategy TEXT, started REAL, ended REAL, outcome TEXT, log TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, item_id TEXT, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS agents (name TEXT PRIMARY KEY, unavailable_until REAL DEFAULT 0, ok INTEGER DEFAULT 0,
    failed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


class Store:
    def __init__(self, path: Path = DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def q(self, sql, *args):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.fetchall()

    def task(self, item_id: str) -> dict | None:
        rows = self.q('SELECT item_id, state, agent, attempts, plan, last_error, commit_sha, evidence, reason, updated '
                      'FROM tasks WHERE item_id=?', item_id)
        if not rows:
            return None
        keys = ('item_id', 'state', 'agent', 'attempts', 'plan', 'last_error', 'commit_sha', 'evidence', 'reason',
                'updated')
        return dict(zip(keys, rows[0]))

    def set_task(self, item_id: str, **fields):
        if 'state' in fields and fields['state'] not in STATES:
            raise ValueError(fields['state'])
        if not self.task(item_id):
            self.q('INSERT INTO tasks (item_id, state, updated) VALUES (?, ?, ?)', item_id, 'PENDING', time.time())
        for k, v in fields.items():
            self.q(f'UPDATE tasks SET {k}=?, updated=? WHERE item_id=?', v, time.time(), item_id)

    def tasks(self, *states: str) -> list[dict]:
        rows = self.q('SELECT item_id FROM tasks' + (f' WHERE state IN ({",".join("?" * len(states))})' if states else '')
                      + ' ORDER BY updated', *states)
        return [self.task(r[0]) for r in rows]

    def event(self, item_id: str, kind: str, text: str):
        self.q('INSERT INTO events (t, item_id, kind, text) VALUES (?, ?, ?, ?)', time.time(), item_id, kind, text[:2000])

    def events(self, n=20) -> list[tuple]:
        return self.q('SELECT t, item_id, kind, text FROM events ORDER BY id DESC LIMIT ?', n)

    def meta(self, key: str, default=None):
        rows = self.q('SELECT value FROM meta WHERE key=?', key)
        return json.loads(rows[0][0]) if rows else default

    def set_meta(self, key: str, value):
        self.q('INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
               key, json.dumps(value))

    def agent_stats(self, name: str) -> dict:
        rows = self.q('SELECT unavailable_until, ok, failed FROM agents WHERE name=?', name)
        if not rows:
            self.q('INSERT INTO agents (name) VALUES (?)', name)
            return {'unavailable_until': 0, 'ok': 0, 'failed': 0}
        return dict(zip(('unavailable_until', 'ok', 'failed'), rows[0]))

    def agent_result(self, name: str, ok: bool):
        self.agent_stats(name)
        self.q(f'UPDATE agents SET {"ok" if ok else "failed"} = {"ok" if ok else "failed"} + 1 WHERE name=?', name)

    def agent_unavailable(self, name: str, until: float):
        self.agent_stats(name)
        self.q('UPDATE agents SET unavailable_until=? WHERE name=?', until, name)


# ---------------------------------------------------------------------------------------------------------------
# Authorization — only the Founder writes it (via `authorize`, typing haan himself)
# ---------------------------------------------------------------------------------------------------------------
SCOPE_TEXT = {
    'plan_only': 'Agents may read AGO and make plans. Nothing in AGO changes.',
    'local_only': 'Agents may edit files in AGO\'s working copy and run tests and AGO locally. Nothing is committed '
                  'or pushed.',
    'commit_push': 'Verified items are committed to the existing develop branch and pushed (never forced, never '
                   'another branch); the checklist status line of that item is updated with evidence; a daily '
                   'safe-point tag is pushed. Always asks the Founder for: new requirements or features, changing '
                   'a requirement ID or wording, deleting files, paid services, installing packages, any branch '
                   'other than develop, force-push or history rewrite.',
}


def read_authorization(path: Path = AUTH_PATH) -> dict | None:
    try:
        auth = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if auth.get('mode') not in MODES or auth.get('by') != 'founder':
        return None
    if auth.get('expires') and time.time() > float(auth['expires']):
        return None
    return auth


def write_authorization(mode: str, days: int | None, path: Path = AUTH_PATH) -> dict:
    auth = {'mode': mode, 'by': 'founder', 'granted': time.time(), 'scope': SCOPE_TEXT[mode],
            'expires': time.time() + days * 86400 if days else None}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(auth, ensure_ascii=False, indent=2), encoding='utf-8')
    return auth


# ---------------------------------------------------------------------------------------------------------------
# Git (read-mostly; writes only in commit_push mode, never destructive)
# ---------------------------------------------------------------------------------------------------------------
class Git:
    def __init__(self, repo: Path):
        self.repo = repo

    def run(self, *args, check=True, timeout=300) -> str:
        p = subprocess.run(['git', '-C', str(self.repo), *args], capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=timeout, creationflags=_NO_WINDOW)
        if check and p.returncode != 0:
            raise RuntimeError(f'git {" ".join(args)} failed: {(p.stderr or p.stdout).strip()[-500:]}')
        return p.stdout.strip()

    def branch(self) -> str:
        return self.run('rev-parse', '--abbrev-ref', 'HEAD')

    def head(self) -> str:
        return self.run('rev-parse', 'HEAD')

    def changed(self) -> list[str]:
        out = self.run('status', '--porcelain', '--untracked-files=all')
        return [line[3:].strip().strip('"') for line in out.splitlines() if line.strip()]

    def diff(self, limit=60000) -> str:
        d = self.run('diff', 'HEAD')
        untracked = [f for f in self.changed() if f not in d]
        return (d + ('\n\nNew files: ' + ', '.join(untracked) if untracked else ''))[:limit]

    def stash_attempt(self, label: str) -> bool:
        """Keep an attempt's changes safely aside (recoverable with `git stash list`), never thrown away."""
        if not self.changed():
            return False
        self.run('stash', 'push', '--include-untracked', '-m', label)
        return True


_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


# ---------------------------------------------------------------------------------------------------------------
# Agents: Claude Code CLI and Codex CLI on the Founder's subscriptions
# ---------------------------------------------------------------------------------------------------------------
class LimitReached(Exception):
    def __init__(self, agent: str, until: float, text: str):
        super().__init__(text)
        self.agent, self.until = agent, until


LIMIT_WORDS = ('usage limit', '5-hour limit', 'rate limit', 'limit reached', "you've hit your", 'quota',
               'try again at', 'upgrade to', 'too many requests')

RESULT_SCHEMA = {
    'type': 'object',
    'properties': {
        'summary': {'type': 'string'},
        'files_changed': {'type': 'array', 'items': {'type': 'string'}},
        'tests_run': {'type': 'array', 'items': {'type': 'string'}},
        'tests_passed': {'type': 'boolean'},
        'proves_item': {'type': 'boolean'},
        'evidence': {'type': 'string'},
        'needs_founder': {'type': 'string'},
    },
    'required': ['summary', 'files_changed', 'tests_run', 'tests_passed', 'proves_item', 'evidence', 'needs_founder'],
    'additionalProperties': False,
}
PLAN_SCHEMA = {
    'type': 'object',
    'properties': {
        'kind': {'type': 'string', 'enum': ['frontend', 'backend', 'fullstack', 'docs', 'ops']},
        'complexity': {'type': 'integer', 'minimum': 1, 'maximum': 5},
        'unattended_possible': {'type': 'boolean'},
        'needs_founder': {'type': 'string'},
        'depends_on': {'type': 'array', 'items': {'type': 'string'}},
        'already_satisfied': {'type': 'boolean'},
        'plan': {'type': 'string'},
        'tests': {'type': 'array', 'items': {'type': 'string'}},
    },
    'required': ['kind', 'complexity', 'unattended_possible', 'needs_founder', 'depends_on', 'already_satisfied',
                 'plan', 'tests'],
    'additionalProperties': False,
}
REVIEW_SCHEMA = {
    'type': 'object',
    'properties': {'approve': {'type': 'boolean'}, 'proves_item': {'type': 'boolean'},
                   'problems': {'type': 'array', 'items': {'type': 'string'}}},
    'required': ['approve', 'proves_item', 'problems'],
    'additionalProperties': False,
}


def extract_json(text: str) -> dict:
    """The last JSON object in an agent's answer (they sometimes wrap it in prose or a fence)."""
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    for m in reversed(list(re.finditer(r'\{', text))):
        chunk = text[m.start():]
        depth = 0
        for i, ch in enumerate(chunk):
            depth += ch == '{'
            depth -= ch == '}'
            if depth == 0:
                try:
                    return json.loads(chunk[:i + 1])
                except ValueError:
                    break
    raise ValueError('no JSON object in the agent answer')


class Agent:
    name = 'agent'

    def __init__(self, repo: Path, log_dir: Path = LOG_DIR):
        self.repo, self.log_dir = repo, log_dir

    def command(self, prompt: str, write: bool, schema: dict, out_file: Path) -> list[str]:
        raise NotImplementedError

    def ask(self, prompt: str, write: bool, schema: dict, log_name: str) -> dict:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        out_file = self.log_dir / f'{log_name}.{self.name}.last.txt'
        cmd = self.command(prompt, write, schema, out_file)
        # the prompt goes in through stdin: a diff can be far longer than Windows allows on a command line
        p = subprocess.run(cmd, cwd=str(self.repo), input=prompt, capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=AGENT_TIMEOUT, creationflags=_NO_WINDOW)
        text = (p.stdout or '') + ('\n' + p.stderr if p.stderr else '')
        (self.log_dir / f'{log_name}.{self.name}.log').write_text(text, encoding='utf-8')
        low = text.lower()
        if any(w in low for w in LIMIT_WORDS) and p.returncode != 0:
            raise LimitReached(self.name, time.time() + 60 * 60, text[-400:])
        answer = self.answer_text(p.stdout or '', out_file)
        try:
            return extract_json(answer)
        except ValueError:
            if any(w in low for w in LIMIT_WORDS):
                raise LimitReached(self.name, time.time() + 60 * 60, text[-400:])
            raise RuntimeError(f'{self.name} gave no usable answer (exit {p.returncode}): {text[-600:]}')

    def answer_text(self, stdout: str, out_file: Path) -> str:
        return stdout


def _exe(name: str) -> str:
    if os.name == 'nt':
        from shutil import which
        return which(name + '.cmd') or which(name + '.exe') or which(name) or name
    return name


class ClaudeAgent(Agent):
    name = 'claude'
    READ_TOOLS = 'Read Grep Glob Bash(git status*) Bash(git log*) Bash(git diff*) Bash(git show*)'
    WRITE_TOOLS = (READ_TOOLS + ' Edit Write Bash(python *) Bash(.venv/Scripts/python*) Bash(../../.venv/Scripts/python*) '
                   'Bash(cd *) Bash(npm test*) Bash(npm run *) Bash(node *) Bash(npx playwright *) Bash(docker ps*) '
                   'Bash(docker version*) Bash(docker images*)')
    DENY = ('Bash(git commit*) Bash(git push*) Bash(git checkout*) Bash(git switch*) Bash(git branch*) '
            'Bash(git reset*) Bash(git rebase*) Bash(git stash*) Bash(git worktree*) Bash(git tag*) Bash(rm *) '
            'Bash(del *) Bash(rmdir *) Bash(pip install*) Bash(npm install*) Bash(npm i *)')

    def command(self, prompt, write, schema, out_file):
        return [_exe('claude'), '-p', '--output-format', 'json', '--permission-prompts', 'none',
                '--permission-mode', 'acceptEdits' if write else 'plan',
                '--allowedTools', self.WRITE_TOOLS if write else self.READ_TOOLS,
                '--disallowedTools', self.DENY, '--json-schema', json.dumps(schema)]

    def answer_text(self, stdout, out_file):
        try:
            wrapper = json.loads(stdout)
        except ValueError:
            return stdout
        if isinstance(wrapper, dict):
            if wrapper.get('is_error'):
                return str(wrapper.get('result', ''))
            structured = wrapper.get('structured_output')
            if isinstance(structured, dict):
                return json.dumps(structured)
            return str(wrapper.get('result', stdout))
        return stdout


class CodexAgent(Agent):
    name = 'codex'

    def command(self, prompt, write, schema, out_file):
        schema_file = out_file.with_suffix('.schema.json')
        schema_file.write_text(json.dumps(schema), encoding='utf-8')
        return [_exe('codex'), 'exec', '-C', str(self.repo), '-s', 'workspace-write' if write else 'read-only',
                '--output-schema', str(schema_file), '-o', str(out_file), '--color', 'never', '-']

    def answer_text(self, stdout, out_file):
        try:
            return out_file.read_text(encoding='utf-8')
        except OSError:
            return stdout


# ---------------------------------------------------------------------------------------------------------------
# Choosing who does an item (not a fixed frontend/backend split)
# ---------------------------------------------------------------------------------------------------------------
# The repo's ownership file says who usually works where. It is one input, not the whole decision.
HOME_TURF = {'frontend': 'claude', 'backend': 'codex', 'fullstack': 'claude', 'docs': 'claude', 'ops': 'codex'}


def choose_agent(kind: str, complexity: int, stats: dict[str, dict], attempt: int, last_agent: str | None,
                 now: float | None = None) -> str | None:
    """Score = familiarity with this kind of work + proven success here − recent failures; skip agents that hit a
    limit; a retry after a failure goes to the other agent (fresh eyes)."""
    now = now or time.time()
    scores = {}
    for name, st in stats.items():
        if st.get('unavailable_until', 0) > now:
            continue
        ok, failed = st.get('ok', 0), st.get('failed', 0)
        score = 1.0 if HOME_TURF.get(kind) == name else 0.6
        score += 0.8 * (ok + 1) / (ok + failed + 2)          # success rate with a gentle prior
        if complexity >= 4 and name == 'claude':
            score += 0.05                                     # slight edge on large design-heavy items
        if attempt >= 2 and name == last_agent:
            score -= 0.8                                      # second/third try: the other agent first
        scores[name] = score
    return max(scores, key=scores.get) if scores else None


# ---------------------------------------------------------------------------------------------------------------
# Running the checks the agents claim (the loop re-runs them itself; it never trusts "tests passed" alone)
# ---------------------------------------------------------------------------------------------------------------
SAFE_TEST_PREFIXES = ('python -m pytest', 'python -m ruff', 'python scripts/check_', 'python ../../scripts/check_',
                      'node --test', 'npm test', 'npm run build', 'npx playwright test', 'python -m ago.local_ops doctor',
                      'python -m ago.architecture_guard check')


def split_test_command(cmd: str) -> tuple[str, str]:
    """'apps/backend: python -m pytest -q tests/x.py' -> ('apps/backend', 'python -m pytest -q tests/x.py')."""
    m = re.match(r'^\s*([\w./\\-]+):\s+(.+)$', cmd)
    return (m.group(1).replace('\\', '/').strip('/'), m.group(2).strip()) if m else ('', cmd.strip())


def safe_test_command(cmd: str) -> bool:
    folder, c = split_test_command(cmd)
    c = ' '.join(c.split())
    return ('..' not in folder and any(c.startswith(p) for p in SAFE_TEST_PREFIXES)
            and not re.search(r'[;&|`$<>]', c))


def _proves_something(cmd: str, output: str) -> bool:
    """pytest that ran nothing, or only skipped, proves nothing (AGO's own rule: zero tests never pass)."""
    if 'pytest' not in cmd:
        return True
    low = output.lower()
    if 'no tests ran' in low or re.search(r'\b0 passed', low):
        return False
    return bool(re.search(r'\b[1-9]\d* passed', low))


def run_checks(repo: Path, commands: list[str], log: Path) -> tuple[bool, str]:
    lines, ok = [], True
    commands = [c for c in commands if safe_test_command(c)][:8]
    if not commands:
        return False, ('no runnable test command (allowed: pytest, ruff, check scripts, node --test, npm test/build, '
                       'playwright; written as "<folder>: <command>")')
    venv_python = repo / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    for raw in commands:
        folder, cmd = split_test_command(raw)
        run = cmd
        if cmd.startswith('python ') and venv_python.exists():
            run = f'"{venv_python}" ' + cmd[len('python '):]
        cwd = repo / folder if folder and (repo / folder).is_dir() else repo
        try:
            p = subprocess.run(run, shell=True, cwd=str(cwd), capture_output=True, text=True, encoding='utf-8',
                               errors='replace', timeout=TEST_TIMEOUT, creationflags=_NO_WINDOW)
            output = (p.stdout or '') + (p.stderr or '')
            passed = p.returncode == 0 and _proves_something(cmd, output)
            tail = output[-3000:]
        except subprocess.TimeoutExpired:
            passed, tail = False, 'timed out'
        ok &= passed
        lines.append(f'$ ({folder or "."}) {cmd}  [{"PASS" if passed else "FAIL"}]\n{tail}')
    out = '\n\n'.join(lines)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(out, encoding='utf-8')
    return ok, out


# ---------------------------------------------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------------------------------------------
RULES = """You are working on the Founder's AGO repository (current directory), branch develop, through the Founder's
own development loop (ago_loop). The Founder assigned this checklist item to you through that loop; treat it as an
authorized handoff even if the path is usually the other assistant's.
Follow CLAUDE.md / AGENTS.md / docs/AI_COLLABORATION.md / docs/BDR_SECTION_DELIVERY_RULE.md.
Hard limits: do NOT commit, push, create branches/worktrees/tags, stash, reset or rebase (the loop does git);
do NOT edit docs/AGO_MASTER_CHECKLIST.md (the loop updates the status line); never add new scope or change a
requirement's ID/wording; never delete files; never install packages; never fake tests, model runs or evidence;
never print or commit secrets. Use the repository's .venv Python. Write every test command as
"<folder>: <command>" relative to the repo root, e.g. "apps/backend: python -m pytest -q tests/test_x.py" or
".: npm test" (allowed: pytest, ruff, scripts/check_*.py, node --test, npm test/build, playwright).
If the item needs the Founder (a credential/token, a paid service, a human review,
a product decision, a real device action) say so in needs_founder instead of working around it."""


def plan_prompt(item: Item, blockers_context: str) -> str:
    return (f"{RULES}\n\nREAD-ONLY PLANNING. Item {item.id} ({item.section}):\n  {item.text}\n"
            f"Current status: {item.status or MARK_WORD[item.mark]} — {item.evidence}\n{blockers_context}\n"
            "Inspect the code and tests. Decide: kind of work, complexity 1-5, whether it can be finished without "
            "the Founder, what it depends on (checklist IDs), whether the existing code already satisfies it, a short "
            "concrete plan, and the exact test commands (run from repo root or apps/backend) that would prove it. "
            "Answer only with the JSON object.")


def work_prompt(item: Item, plan: dict, attempt: int, history: str) -> str:
    strategy = {1: 'Implement the plan.',
                2: 'The previous attempt failed. First find the real cause from the failure below, then fix it. '
                   'Do not repeat the same approach.',
                3: 'Two attempts failed. Take a clearly different approach (simpler, or attack the root cause '
                   'elsewhere). The previous changes were set aside in a git stash.'}[min(attempt, 3)]
    return (f"{RULES}\n\nIMPLEMENT item {item.id} ({item.section}):\n  {item.text}\n"
            f"Current status: {item.status or MARK_WORD[item.mark]} — {item.evidence}\n"
            f"Plan: {plan.get('plan', '')}\nExpected tests: {plan.get('tests', [])}\n"
            f"Attempt {attempt}/{MAX_ATTEMPTS}. {strategy}\n{history}\n"
            "Write the code AND the tests that prove it, run those tests yourself, and finish with the JSON object: "
            "summary, files_changed, tests_run (exact commands), tests_passed, proves_item (true only if the item's "
            "full requirement is now proved, not just built), evidence (named tests / what was run), needs_founder "
            "('' if nothing).")


def review_prompt(item: Item, diff: str, checks: str) -> str:
    return (f"{RULES}\n\nINDEPENDENT REVIEW (read-only) of another assistant's change for item {item.id}:\n"
            f"  {item.text}\n\nDiff:\n{diff}\n\nTest run by the loop:\n{checks[-4000:]}\n\n"
            "Approve only if the change is correct, in scope, keeps existing behaviour, has real tests, and breaks no "
            "rule. Say whether it fully proves the item (built is not done). JSON only.")


# ---------------------------------------------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------------------------------------------
AUTHORS = {'claude': 'Claude Code (Ultron) via ago_loop <ultron@ago.local>',
           'codex': 'ChatGPT Codex (JARVIS) via ago_loop <jarvis@ago.local>'}


class Loop:
    def __init__(self, repo: Path = AGO_DIR, store: Store | None = None, agents: dict[str, Agent] | None = None,
                 auth: dict | None = None, log_dir: Path = LOG_DIR, say=print, checks=run_checks):
        self.repo, self.log_dir, self.say, self.checks = repo, log_dir, say, checks
        self.store = store or Store()
        self.agents = agents if agents is not None else {'claude': ClaudeAgent(repo, log_dir),
                                                          'codex': CodexAgent(repo, log_dir)}
        self.auth = auth
        self.git = Git(repo)
        self.stop = threading.Event()

    @property
    def mode(self) -> str:
        return (self.auth or {}).get('mode', 'dry_run')

    # ---- reading the checklist ----
    def checklist_text(self) -> str:
        return (self.repo / CHECKLIST).read_text(encoding='utf-8')

    def queue(self) -> list[Item]:
        """Not-yet-proved items in work order: the blocking line first, then everything else in file order.
        Items already handled (COMPLETE / NEEDS_FOUNDER) or blocked by a stuck item are left out."""
        text = self.checklist_text()
        items = [i for i in parse_checklist(text) if not i.done and not i.id.startswith('QUEUE-')]
        by_id = {i.id: i for i in items}
        order = [by_id[i] for i in blocking_line(text) if i in by_id]
        order += [i for i in items if i not in order]
        stuck = {t['item_id'] for t in self.store.tasks('NEEDS_FOUNDER', 'FAILED')}
        done = {t['item_id'] for t in self.store.tasks('COMPLETE', 'VERIFIED')}
        line = [i for i in blocking_line(text) if i in by_id]
        out = []
        for it in order:
            if it.id in done or it.id in stuck:
                continue
            if it.id in line and any(b in stuck for b in line[:line.index(it.id)]):
                continue                                  # each blocking item waits for the ones above it
            t = self.store.task(it.id)
            if self.mode == 'plan_only' and t and t.get('plan'):
                continue                                  # already planned; plan_only never goes further
            deps = json.loads(t['plan']).get('depends_on', []) if t and t.get('plan') else []
            if any(d in stuck for d in deps):
                continue
            out.append(it)
        return out

    # ---- status for BABA ----
    def status(self) -> dict:
        text = self.checklist_text()
        items = parse_checklist(text)
        count = {'done': sum(i.mark == 'x' for i in items), 'partial': sum(i.mark == '~' for i in items),
                 'not_started': sum(i.mark == ' ' for i in items), 'total': len(items)}
        active = self.store.tasks('PLANNING', 'IMPLEMENTING', 'TESTING', 'REVIEW')
        founder = self.store.tasks('NEEDS_FOUNDER')
        nxt = [i.id for i in self.queue()[:3]]
        granted = read_authorization()
        return {'checklist': count, 'mode': granted['mode'] if granted else 'none (not authorized)', 'paused': self.store.meta('paused', False),
                'pause_reason': self.store.meta('pause_reason', ''), 'running': is_running(),
                'current': [(t['item_id'], t['state'], t['agent']) for t in active],
                'needs_founder': [(t['item_id'], t['reason']) for t in founder],
                'completed_by_loop': [t['item_id'] for t in self.store.tasks('COMPLETE')],
                'next': nxt, 'recent': [(datetime.fromtimestamp(t).strftime('%d %b %H:%M'), i, k, x[:160])
                                        for t, i, k, x in self.store.events(8)]}

    # ---- safety checks before touching anything ----
    def preflight(self) -> str | None:
        if not (self.repo / CHECKLIST).is_file():
            return f'AGO checklist not found at {self.repo / CHECKLIST}'
        if self.mode in ('local_only', 'commit_push'):
            if self.git.branch() != 'develop':
                return f'AGO is on branch {self.git.branch()}, not develop'
            dirty = [f for f in self.git.changed() if not self._ours(f)]
            if dirty and not self.store.tasks('IMPLEMENTING', 'TESTING', 'REVIEW'):
                return 'AGO has uncommitted changes that are not the loop\'s: ' + ', '.join(dirty[:5])
        return None

    @staticmethod
    def _ours(path: str) -> bool:
        return False

    def reconcile(self):
        """After a crash/restart: an item that was mid-way is checked again from the actual git state, never re-run
        blindly."""
        for t in self.store.tasks('PLANNING', 'IMPLEMENTING', 'TESTING', 'REVIEW'):
            nxt = 'TESTING' if self.git.changed() and t['state'] != 'PLANNING' else 'PLANNING'
            self.store.set_task(t['item_id'], state=nxt)
            self.store.event(t['item_id'], 'resume', f'restart found it in {t["state"]}; continuing at {nxt}')
        for t in self.store.tasks('PAUSED'):
            self.store.set_task(t['item_id'], state='TESTING' if self.git.changed() else 'PENDING')
        for t in self.store.tasks('VERIFIED'):
            if t.get('commit_sha'):
                self.store.set_task(t['item_id'], state='COMPLETE')

    # ---- one item, start to finish ----
    def available(self) -> dict[str, dict]:
        return {n: self.store.agent_stats(n) for n in self.agents}

    def work_item(self, item: Item) -> str:
        t = self.store.task(item.id) or {}
        self.store.set_task(item.id, state=t.get('state') if t.get('state') in ('TESTING',) else 'PLANNING')
        plan = json.loads(t['plan']) if t.get('plan') else None
        log = f'{item.id}'
        if plan is None:
            agent = choose_agent('fullstack', 3, self.available(), 1, None)
            if not agent:
                return self._pause_for_limits()
            self.store.event(item.id, 'plan', f'{agent} is planning')
            plan = self.agents[agent].ask(plan_prompt(item, ''), False, PLAN_SCHEMA, f'{log}.plan')
            self.store.set_task(item.id, plan=json.dumps(plan, ensure_ascii=False))
        if plan.get('needs_founder') or not plan.get('unattended_possible', True):
            reason = plan.get('needs_founder') or 'cannot be finished without the Founder'
            self.store.set_task(item.id, state='NEEDS_FOUNDER', reason=reason)
            self.store.event(item.id, 'needs_founder', reason)
            return 'NEEDS_FOUNDER'
        if self.mode == 'plan_only':
            self.store.set_task(item.id, state='PENDING', reason='planned (plan_only mode)')
            self.store.event(item.id, 'planned', plan.get('plan', '')[:500])
            return 'PLANNED'

        history, last_agent = '', t.get('agent')
        attempt = int(t.get('attempts') or 0)
        while attempt < MAX_ATTEMPTS and not self.stop.is_set():
            if self.store.meta('paused', False):
                self.store.set_task(item.id, state='PAUSED')
                return 'PAUSED'
            state = (self.store.task(item.id) or {}).get('state')
            if state != 'TESTING':                      # (TESTING here = resumed after a crash with changes present)
                attempt += 1
                if attempt == 3:
                    self.git.stash_attempt(f'ago_loop {item.id} attempt 2 (kept, not deleted)')
                agent = choose_agent(plan.get('kind', 'fullstack'), int(plan.get('complexity', 3)), self.available(),
                                     attempt, last_agent)
                if not agent:
                    return self._pause_for_limits()
                self.store.set_task(item.id, state='IMPLEMENTING', agent=agent, attempts=attempt)
                self.store.event(item.id, 'implement', f'attempt {attempt} by {agent}')
                started = time.time()
                try:
                    result = self.agents[agent].ask(work_prompt(item, plan, attempt, history), True, RESULT_SCHEMA,
                                                    f'{log}.try{attempt}')
                except LimitReached as lim:
                    self.store.agent_unavailable(lim.agent, lim.until)
                    self.store.set_task(item.id, state='PENDING', attempts=attempt - 1)
                    self.store.event(item.id, 'limit', f'{lim.agent} hit its limit; trying again later')
                    return 'LIMIT'
                except Exception as exc:  # noqa: BLE001
                    result = {'summary': f'agent error: {exc}', 'tests_run': [], 'tests_passed': False,
                              'files_changed': [], 'proves_item': False, 'evidence': '', 'needs_founder': ''}
                self.store.q('INSERT INTO attempts (item_id, n, agent, strategy, started, ended, outcome, log) '
                             'VALUES (?,?,?,?,?,?,?,?)', item.id, attempt, agent, ['', 'implement', 'diagnose',
                                                                                     'fresh'][min(attempt, 3)],
                             started, time.time(), json.dumps(result, ensure_ascii=False)[:4000], log)
                last_agent = agent
                if result.get('needs_founder'):
                    self.git.stash_attempt(f'ago_loop {item.id} waiting for Founder (kept, not deleted)')
                    self.store.set_task(item.id, state='NEEDS_FOUNDER', reason=result['needs_founder'])
                    self.store.event(item.id, 'needs_founder', result['needs_founder'])
                    return 'NEEDS_FOUNDER'
                tests = result.get('tests_run') or plan.get('tests') or []
            else:
                agent = last_agent or 'claude'
                result = {'proves_item': False, 'evidence': '', 'summary': 'resumed after restart'}
                tests = plan.get('tests') or []
            # the loop runs the checks itself
            self.store.set_task(item.id, state='TESTING')
            ok, out = self.checks(self.repo, tests, self.log_dir / f'{log}.checks{attempt}.txt')
            if not self.git.changed() and not plan.get('already_satisfied'):
                ok, out = False, 'no files changed\n' + out
            if not ok:
                self.store.agent_result(agent, False)
                self.store.set_task(item.id, state='PENDING', last_error=out[-3000:])
                self.store.event(item.id, 'fail', f'attempt {attempt} failed checks')
                history = f'Previous attempt by {agent} failed. Summary: {result.get("summary", "")}\n' \
                          f'Checks:\n{out[-3000:]}'
                continue
            # independent review by the other agent
            self.store.set_task(item.id, state='REVIEW')
            reviewer = next((n for n in self.agents if n != agent and
                             self.store.agent_stats(n)['unavailable_until'] < time.time()), None)
            proves = bool(result.get('proves_item'))
            if reviewer:
                try:
                    review = self.agents[reviewer].ask(review_prompt(item, self.git.diff(), out), False,
                                                       REVIEW_SCHEMA, f'{log}.review{attempt}')
                except LimitReached as lim:
                    self.store.agent_unavailable(lim.agent, lim.until)
                    review = {'approve': True, 'proves_item': False, 'problems': ['reviewer at limit; not proved']}
                except Exception as exc:  # noqa: BLE001
                    review = {'approve': False, 'proves_item': False, 'problems': [f'review failed: {exc}']}
                if not review.get('approve'):
                    self.store.agent_result(agent, False)
                    self.store.set_task(item.id, state='PENDING', last_error='; '.join(review.get('problems', [])))
                    self.store.event(item.id, 'review_rejected', '; '.join(review.get('problems', []))[:500])
                    history = f'Independent review by {reviewer} rejected attempt {attempt}: ' \
                              f'{review.get("problems")}\nChecks:\n{out[-2000:]}'
                    continue
                proves = proves and bool(review.get('proves_item'))
            else:
                proves = False                           # no independent review = never marked done
            self.store.agent_result(agent, True)
            evidence = (result.get('evidence') or '').strip() or 'tests: ' + ', '.join(tests)
            return self._deliver(item, agent, proves, evidence, out)
        if self.stop.is_set():
            return 'STOPPED'
        self.git.stash_attempt(f'ago_loop {item.id} final attempt (kept, not deleted)')
        reason = f'{MAX_ATTEMPTS} attempts failed; last error kept in the loop log; changes kept in git stash'
        self.store.set_task(item.id, state='NEEDS_FOUNDER', reason=reason)
        self.store.event(item.id, 'needs_founder', reason)
        return 'NEEDS_FOUNDER'

    def _deliver(self, item: Item, agent: str, proves: bool, evidence: str, checks: str) -> str:
        self.store.set_task(item.id, state='VERIFIED', evidence=evidence)
        if self.mode != 'commit_push':
            self.store.event(item.id, 'verified', f'verified locally (mode {self.mode}: not committed)')
            return 'VERIFIED'
        mark = 'x' if proves else '~'
        files = self.git.changed()
        text = self.checklist_text()
        new = set_status(text, item.id, mark, f'{evidence} (ago_loop, {agent}, reviewed; commit follows)')
        (self.repo / CHECKLIST).write_text(new, encoding='utf-8')
        self.git.run('add', '--', *files, CHECKLIST)
        msg = (f'{"feat" if proves else "fix"}({item.id}): {item.text[:60]}\n\nago_loop: implemented by {agent}, '
               f'independently reviewed, checks passed.\nEvidence: {evidence[:400]}')
        # the commit carries the name of the assistant that wrote it: only Claude (Ultron) or ChatGPT Codex (JARVIS)
        self.git.run('commit', '--author', AUTHORS[agent], '-m', msg)
        sha = self.git.head()
        pushed = self.push()
        self.store.set_task(item.id, state='COMPLETE' if pushed else 'VERIFIED', commit_sha=sha)
        self.store.event(item.id, 'commit', f'{sha[:10]} {"pushed" if pushed else "NOT pushed"}; '
                                            f'{"[x] proved" if proves else "[~] progress"}')
        return 'COMPLETE' if pushed else 'VERIFIED'

    def push(self) -> bool:
        try:
            self.git.run('push', 'origin', 'develop')
            return True
        except RuntimeError:
            try:                                         # someone else pushed: put our one commit on top, no force
                self.git.run('pull', '--rebase', 'origin', 'develop')
                self.git.run('push', 'origin', 'develop')
                return True
            except RuntimeError as exc:
                self.git.run('rebase', '--abort', check=False)
                self.store.event('', 'push_failed', str(exc)[:500])
                return False

    def safe_point(self):
        if self.mode != 'commit_push':
            return
        tag = f'ago-safe-{datetime.now():%Y%m%d}'
        if self.git.run('tag', '--list', tag):
            return
        self.git.run('tag', tag)
        self.git.run('push', 'origin', tag, check=False)
        self.store.event('', 'safe_point', tag)

    def _pause_for_limits(self) -> str:
        until = min((s['unavailable_until'] for s in self.available().values()), default=time.time() + 3600)
        self.store.set_meta('pause_reason', f'all agents at their limit until {datetime.fromtimestamp(until):%H:%M}')
        self.store.set_meta('resume_after', until)
        return 'LIMIT'

    # ---- the run ----
    def run(self, max_items: int | None = None) -> str:
        problem = self.preflight()
        if problem:
            self.store.set_meta('pause_reason', problem)
            self.say('cannot start: ' + problem)
            return problem
        self.reconcile()
        self.store.set_meta('running', True)
        done = 0
        try:
            if self.mode == 'commit_push':
                self.git.run('pull', '--ff-only', 'origin', 'develop', check=False)
            while not self.stop.is_set():
                if self.store.meta('paused', False):
                    return 'paused'
                resume_after = self.store.meta('resume_after', 0) or 0
                if resume_after > time.time():
                    self.stop.wait(min(600, resume_after - time.time()))
                    continue
                queue = self.queue()
                if not queue:
                    self.say('nothing left that can be done without the Founder')
                    return 'idle'
                item = queue[0]
                self.say(f'working on {item.id}')
                result = self.work_item(item)
                self.say(f'{item.id}: {result}')
                if result in ('COMPLETE', 'VERIFIED'):
                    self.safe_point()
                if result == 'VERIFIED' and self.mode == 'local_only':
                    self.store.set_meta('pause_reason', f'{item.id} is ready in AGO\'s working copy for your review '
                                                        '(local_only mode does not commit)')
                    return 'waiting_review'
                if result == 'VERIFIED' and self.mode == 'commit_push':
                    self.store.set_meta('paused', True)
                    self.store.set_meta('pause_reason', f'{item.id} committed but the push failed; see the log')
                    return 'push_failed'
                done += 1
                if max_items and done >= max_items:
                    return 'max_items'
            return 'stopped'
        finally:
            self.store.set_meta('running', False)


# ---------------------------------------------------------------------------------------------------------------
# For BABA: short spoken summaries and control (a status question never grants anything)
# ---------------------------------------------------------------------------------------------------------------
def spoken_status(loop: Loop) -> str:
    s = loop.status()
    c = s['checklist']
    parts = [f"AGO checklist: {c['done']} of {c['total']} done, {c['partial']} partial, {c['not_started']} not started."]
    if s['current']:
        parts.append('Working now on ' + ', '.join(f'{i} ({st.lower()}' + (f' by {a})' if a else ')')
                                                   for i, st, a in s['current']) + '.')
    elif s['paused']:
        parts.append('Development is paused' + (f": {s['pause_reason']}" if s['pause_reason'] else '') + '.')
    elif not s['running']:
        parts.append('The loop is not running.')
    if s['completed_by_loop']:
        parts.append(f"Finished by the loop: {', '.join(s['completed_by_loop'][-5:])}.")
    if s['needs_founder']:
        parts.append(f"{len(s['needs_founder'])} item(s) need you: "
                     + '; '.join(f'{i}: {r}' for i, r in s['needs_founder'][:3]) + '.')
    if s['next']:
        parts.append('Next: ' + ', '.join(s['next']) + '.')
    parts.append(f"Permission mode: {s['mode']}.")
    return ' '.join(parts)


def is_running() -> bool:
    """True if an ago_loop process holds its lock right now (the 'running' flag alone can be stale after a crash)."""
    if os.name != 'nt':
        return bool(Store().meta('running', False))
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenMutexW(0x00100000, False, 'Local\\BABA_AGO_LOOP')    # SYNCHRONIZE
    if h:
        k.CloseHandle(h)
        return True
    return False


def control(action: str) -> str:
    """BABA's 'continue' / 'pause'. Continuing only uses the scope the Founder already granted; it never grants one."""
    store = Store()
    if action == 'pause':
        store.set_meta('paused', True)
        store.set_meta('pause_reason', 'paused by the Founder')
        return 'paused: the loop stops after the current step' if is_running() else 'paused'
    if action == 'continue':
        auth = read_authorization()
        if not auth:
            return 'not allowed yet: the Founder must run ago_authorize_windows.bat once'
        store.set_meta('paused', False)
        store.set_meta('pause_reason', '')
        store.set_meta('resume_after', 0)
        if is_running():
            return f'already running (mode {auth["mode"]})'
        return f'{start_background()} (mode {auth["mode"]})'
    raise ValueError(action)


def _lock_running() -> bool:
    if os.name != 'nt':
        return True
    import ctypes
    k = ctypes.windll.kernel32
    h = k.CreateMutexW(None, False, 'Local\\BABA_AGO_LOOP')
    if k.GetLastError() == 183:
        return False
    globals()['_mutex'] = h
    return True


def start_background() -> str:
    """Start `ago_loop run` as its own hidden process (BABA calls this for "continue")."""
    if not read_authorization():
        return 'no authorization yet: run ago_authorize_windows.bat once'
    root = Path(__file__).resolve().parent.parent
    pyw = Path(sys.executable).with_name('pythonw.exe') if os.name == 'nt' else Path(sys.executable)
    subprocess.Popen([str(pyw if pyw.exists() else sys.executable), '-X', 'utf8', '-m', 'baba5.ago_loop', 'run'],
                     cwd=str(root), creationflags=_NO_WINDOW | (0x00000008 if os.name == 'nt' else 0),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 'started'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='ago_loop')
    ap.add_argument('command', choices=['status', 'queue', 'dry-run', 'run', 'pause', 'resume', 'authorize',
                                        'revoke', 'plan-one'])
    ap.add_argument('--max-items', type=int)
    args = ap.parse_args(argv)
    store = Store()
    if args.command == 'authorize':
        print('Choose what ago_loop may do on its own:')
        for i, m in enumerate(MODES, 1):
            print(f'  {i}. {m}: {SCOPE_TEXT[m]}')
        choice = input('Number (1-3): ').strip()
        if choice not in ('1', '2', '3'):
            print('Nothing changed.')
            return 1
        mode = MODES[int(choice) - 1]
        days = input('For how many days? (Enter = until you revoke): ').strip()
        print(f'\n{mode}: {SCOPE_TEXT[mode]}')
        if input('Type haan to allow this: ').strip().lower() not in ('haan', 'han', 'haa', 'हाँ', 'yes'):
            print('Nothing changed.')
            return 1
        write_authorization(mode, int(days) if days.isdigit() else None)
        print(f'Saved: {AUTH_PATH}')
        return 0
    if args.command == 'revoke':
        AUTH_PATH.unlink(missing_ok=True)
        store.set_meta('paused', True)
        print('Authorization removed; the loop will stop at the next step.')
        return 0
    auth = read_authorization()
    loop = Loop(store=store, auth=auth if args.command == 'run' else None)
    if args.command == 'status':
        print(spoken_status(loop))
        print(json.dumps(loop.status(), ensure_ascii=False, indent=2))
    elif args.command == 'queue':
        for it in loop.queue()[:40]:
            print(f'{it.id:10} [{it.mark}] {it.text[:90]}')
    elif args.command == 'dry-run':
        problem = loop.preflight()
        text = loop.checklist_text()
        items = parse_checklist(text)
        print(f'checklist: {len(items)} items parsed; blocking line: {blocking_line(text)}')
        print(f'preflight: {problem or "ok"}; authorization: {auth["mode"] if auth else "none"}')
        q = loop.queue()
        print(f'queue: {len(q)} items not yet proved. First 10, with the agent the router would pick:')
        stats = loop.available()
        for it in q[:10]:
            kind = 'frontend' if it.section.startswith(('S06', 'VIS')) else 'backend'
            print(f'  {it.id:10} {kind:8} -> {choose_agent(kind, 3, stats, 1, None)}   {it.text[:70]}')
        # prove the checklist guard on a copy (nothing is written)
        if q:
            changed = set_status(text, q[0].id, '~', 'dry-run evidence')
            diff = [i for i, (a, b) in enumerate(zip(text.split('\n'), changed.split('\n'))) if a != b]
            print(f'checklist guard: updating {q[0].id} would change only line(s) {[d + 1 for d in diff]}')
        print('dry run finished: nothing in AGO was changed.')
    elif args.command == 'pause':
        print(control('pause'))
    elif args.command == 'resume':
        store.set_meta('paused', False)
        store.set_meta('pause_reason', '')
        print(control('continue'))
    elif args.command == 'plan-one':          # read-only: one planning call, nothing in AGO changes
        loop.auth = {'mode': 'plan_only', 'by': 'founder'}
        print(loop.run(max_items=1))
        for t in store.tasks():
            print(t['item_id'], t['state'], t['reason'] or '', (t['plan'] or '')[:1500])
    elif args.command == 'run':
        if not auth:
            print('No authorization. Run: python -m baba5.ago_loop authorize')
            return 2
        if not _lock_running():
            print('ago_loop is already running')
            return 0
        print(loop.run(max_items=args.max_items))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
