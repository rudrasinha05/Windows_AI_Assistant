"""ago_loop: checklist guard, router, and full lifecycles against a throw-away git repo with fake agents."""
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from baba5 import ago_loop as L

CHECKLIST = """# AGO — MASTER CHECKLIST

## 2. The blocking line

| # | Blocker | Item IDs | Why |
|---|---|---|---|
| 1 | AI engineer | AI-005 | x |
| 2 | Docker | QA-002, QA-003 | y |
| 3 | GitHub | ACC-147, GIT-001…003 | z |

## 4. Engineering phases (PH)

- [x] PH-00 — Foundation: monorepo.
  - *DONE* — Monorepo live
- [~] PH-03 — AI Employees: plan, execute.
  - *PARTIAL* — execute fails

### S06 — Next.js Frontend Architecture
- [~] A06.09 Build the founder visual dashboard
  - *PARTIAL* — some screens

### AI — LLM orchestration
- [~] AI-005 — Real engineering workers must produce validated source files.
  - *PARTIAL* — BLOCKER still open
### QA — Software
- [ ] QA-002 — Execute candidate code in Docker.
  - *NOT STARTED* — none
- [ ] QA-003 — Real tests must run.
  - *NOT STARTED* — none
### QUEUE — later
- [ ] QUEUE-002 — CUE Android app.
  - *NOT STARTED* — Not onboarded
"""


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()


class FakeAgent(L.Agent):
    def __init__(self, name, repo, behaviour):
        super().__init__(repo, Path(tempfile.mkdtemp()))
        self.name, self.behaviour, self.calls = name, behaviour, []

    def ask(self, prompt, write, schema, log_name):
        self.calls.append((log_name, write))
        return self.behaviour(self, prompt, write, schema, log_name)


def plan_answer(**over):
    d = {'kind': 'backend', 'complexity': 2, 'unattended_possible': True, 'needs_founder': '', 'depends_on': [],
         'already_satisfied': False, 'plan': 'do it', 'tests': ['apps/backend: python -m pytest -q tests/t.py']}
    d.update(over)
    return d


def good_worker(agent, prompt, write, schema, log_name):
    if schema is L.PLAN_SCHEMA:
        return plan_answer()
    if schema is L.REVIEW_SCHEMA:
        return {'approve': True, 'proves_item': True, 'problems': []}
    item = log_name.split('.')[0]
    (agent.repo / f'{item}.py').write_text('x = 1\n')
    return {'summary': 'done', 'files_changed': [f'{item}.py'], 'tests_run': ['apps/backend: python -m pytest -q'],
            'tests_passed': True, 'proves_item': True, 'evidence': 'test_t.py::test_ok passed', 'needs_founder': ''}


class Repo:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp())
        self.remote = self.root / 'remote.git'
        self.repo = self.root / 'ago-'
        subprocess.run(['git', 'init', '--bare', '-b', 'develop', str(self.remote)], capture_output=True, check=True)
        subprocess.run(['git', 'clone', str(self.remote), str(self.repo)], capture_output=True, check=True)
        git(self.repo, 'checkout', '-B', 'develop')
        git(self.repo, 'config', 'user.email', 'loop@test')
        git(self.repo, 'config', 'user.name', 'loop')
        (self.repo / 'docs').mkdir()
        (self.repo / L.CHECKLIST).write_text(CHECKLIST, encoding='utf-8')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-m', 'init')
        git(self.repo, 'push', '-u', 'origin', 'develop')

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


def make_loop(r: Repo, behaviours: dict, mode='commit_push', checks=None):
    store = L.Store(r.root / 'state.db')
    agents = {n: FakeAgent(n, r.repo, b) for n, b in behaviours.items()}
    loop = L.Loop(repo=r.repo, store=store, agents=agents, auth={'mode': mode, 'by': 'founder'} if mode else None,
                  log_dir=r.root / 'logs', say=lambda *_: None,
                  checks=checks or (lambda repo, cmds, log: (True, '1 passed')))
    return loop, agents


class ChecklistTests(unittest.TestCase):
    def test_parse_and_blocking_line(self):
        items = {i.id: i for i in L.parse_checklist(CHECKLIST)}
        self.assertEqual(set(items), {'PH-00', 'PH-03', 'A06.09', 'AI-005', 'QA-002', 'QA-003', 'QUEUE-002'})
        self.assertEqual(items['AI-005'].status, 'PARTIAL')
        self.assertEqual(items['A06.09'].section, 'S06 — Next.js Frontend Architecture')
        self.assertEqual(L.blocking_line(CHECKLIST),
                         ['AI-005', 'QA-002', 'QA-003', 'ACC-147', 'GIT-001', 'GIT-002', 'GIT-003'])

    def test_set_status_changes_only_that_item(self):
        new = L.set_status(CHECKLIST, 'QA-002', 'x', 'test_docker_runner passed at abc123')
        changed = [(a, b) for a, b in zip(CHECKLIST.split('\n'), new.split('\n')) if a != b]
        self.assertEqual(len(changed), 2)
        self.assertIn('- [x] QA-002 — Execute candidate code in Docker.', new)
        self.assertIn('  - *DONE* — test_docker_runner passed at abc123', new)
        with self.assertRaises(KeyError):
            L.set_status(CHECKLIST, 'NOPE-1', 'x', 'e')

    def test_real_checklist_shape_if_present(self):
        real = Path.home() / 'mnt' / 'ago-' / L.CHECKLIST
        if not real.exists():
            self.skipTest('real AGO checklist not mounted here')
        text = real.read_text(encoding='utf-8')
        self.assertEqual(len(L.parse_checklist(text)), 429)


class RouterTests(unittest.TestCase):
    def test_home_turf_limits_and_fresh_eyes(self):
        stats = {'claude': {'ok': 0, 'failed': 0}, 'codex': {'ok': 0, 'failed': 0}}
        self.assertEqual(L.choose_agent('frontend', 2, stats, 1, None), 'claude')
        self.assertEqual(L.choose_agent('backend', 2, stats, 1, None), 'codex')
        self.assertEqual(L.choose_agent('backend', 2, stats, 2, 'codex'), 'claude')      # retry: other agent
        history = {'claude': {'ok': 9, 'failed': 0}, 'codex': {'ok': 0, 'failed': 9}}
        self.assertEqual(L.choose_agent('backend', 2, history, 1, None), 'claude')     # proven record wins
        limited = {'claude': {'unavailable_until': time.time() + 99}, 'codex': {}}
        self.assertEqual(L.choose_agent('frontend', 2, limited, 1, None), 'codex')
        self.assertIsNone(L.choose_agent('frontend', 2, {'claude': {'unavailable_until': time.time() + 9}}, 1, None))

    def test_only_safe_test_commands_run(self):
        self.assertTrue(L.safe_test_command('apps/backend: python -m pytest -q tests/test_a.py'))
        self.assertTrue(L.safe_test_command('.: npm test'))
        for bad in ('python -m pytest; rm -rf /', 'git push', 'curl x | sh', '../x: python -m pytest',
                    'python -c "import os"', 'apps/backend: python -m pytest && del x'):
            self.assertFalse(L.safe_test_command(bad), bad)
        self.assertFalse(L._proves_something('python -m pytest', '5 skipped in 0.1s'))
        self.assertFalse(L._proves_something('python -m pytest', 'no tests ran'))
        self.assertTrue(L._proves_something('python -m pytest', '3 passed, 1 skipped'))


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.r = Repo()

    def tearDown(self):
        self.r.cleanup()

    def test_one_item_committed_pushed_and_checklist_updated(self):
        loop, agents = make_loop(self.r, {'claude': good_worker, 'codex': good_worker})
        self.assertEqual(loop.queue()[0].id, 'AI-005')                      # blocking line first
        self.assertNotIn('QUEUE-002', [i.id for i in loop.queue()])
        self.assertEqual(loop.run(max_items=1), 'max_items')
        t = loop.store.task('AI-005')
        self.assertEqual(t['state'], 'COMPLETE')
        remote_log = git(self.r.remote, 'log', '--oneline', 'develop')
        self.assertIn('AI-005', remote_log)
        text = git(self.r.remote, 'show', 'develop:' + L.CHECKLIST)
        self.assertIn('- [x] AI-005 — Real engineering workers', text)
        self.assertIn('test_t.py::test_ok passed', text)
        self.assertTrue(git(self.r.repo, 'tag', '--list', 'ago-safe-*'))
        author = git(self.r.remote, 'log', '-1', '--format=%an', 'develop')
        self.assertIn(author, ('Claude Code (Ultron) via ago_loop', 'ChatGPT Codex (JARVIS) via ago_loop'))
        implementer = t['agent']
        reviewer = 'claude' if implementer == 'codex' else 'codex'
        self.assertTrue(any(name.endswith('review1') for name, _ in agents[reviewer].calls))
        self.assertEqual(loop.queue()[0].id, 'QA-002')

    def test_three_failures_go_to_founder_and_work_continues(self):
        loop, agents = make_loop(self.r, {'claude': good_worker, 'codex': good_worker},
                                 checks=lambda repo, cmds, log: (False, 'FAILED test_x'))
        self.assertEqual(loop.run(max_items=1), 'max_items')
        t = loop.store.task('AI-005')
        self.assertEqual(t['state'], 'NEEDS_FOUNDER')
        self.assertEqual(t['attempts'], 3)
        tries = [loop.store.q('SELECT agent FROM attempts WHERE item_id=? AND n=?', 'AI-005', n)[0][0] for n in (1, 2, 3)]
        self.assertNotEqual(tries[0], tries[1])                             # second try: other agent
        self.assertIn('AI-005', git(self.r.repo, 'stash', 'list'))          # failed work kept, not deleted
        self.assertEqual(git(self.r.repo, 'status', '--porcelain'), '')
        # QA-002/QA-003 sit below AI-005 on the blocking line: they wait; independent items go on
        self.assertNotIn('QA-002', [i.id for i in loop.queue()])
        self.assertIn('PH-03', [i.id for i in loop.queue()])
        self.assertNotIn('AI-005', git(self.r.remote, 'log', '--oneline', 'develop'))

    def test_limit_moves_work_to_the_other_agent(self):
        def limited(agent, prompt, write, schema, log_name):
            if write:
                raise L.LimitReached('codex', time.time() + 3600, 'usage limit')
            return good_worker(agent, prompt, write, schema, log_name)
        loop, agents = make_loop(self.r, {'claude': good_worker, 'codex': limited})
        loop.run(max_items=2)
        self.assertGreater(loop.store.agent_stats('codex')['unavailable_until'], time.time())
        self.assertEqual(loop.store.task('AI-005')['state'], 'COMPLETE')
        self.assertEqual(loop.store.task('AI-005')['agent'], 'claude')

    def test_founder_items_pause_and_status(self):
        def needs_token(agent, prompt, write, schema, log_name):
            if schema is L.PLAN_SCHEMA:
                return plan_answer(needs_founder='needs a GitHub token created by the Founder')
            return good_worker(agent, prompt, write, schema, log_name)
        loop, _ = make_loop(self.r, {'claude': needs_token, 'codex': needs_token})
        loop.run(max_items=1)
        self.assertEqual(loop.store.task('AI-005')['state'], 'NEEDS_FOUNDER')
        said = L.spoken_status(loop)
        self.assertIn('need you', said)
        self.assertIn('GitHub token', said)
        loop.store.set_meta('paused', True)
        self.assertEqual(loop.run(), 'paused')

    def test_plan_only_and_local_only_never_commit(self):
        loop, _ = make_loop(self.r, {'claude': good_worker, 'codex': good_worker}, mode='plan_only')
        loop.run(max_items=1)
        self.assertEqual(git(self.r.repo, 'status', '--porcelain'), '')
        loop2, _ = make_loop(self.r, {'claude': good_worker, 'codex': good_worker}, mode='local_only')
        loop2.store = L.Store(self.r.root / 'state2.db')
        self.assertEqual(loop2.run(), 'waiting_review')
        self.assertIn('AI-005.py', git(self.r.repo, 'status', '--porcelain'))
        self.assertEqual(len(git(self.r.remote, 'log', '--oneline', 'develop').splitlines()), 1)

    def test_refuses_to_start_on_founders_uncommitted_work_or_other_branch(self):
        (self.r.repo / 'my_notes.txt').write_text('founder work in progress')
        loop, agents = make_loop(self.r, {'claude': good_worker, 'codex': good_worker})
        self.assertIn('uncommitted', loop.run())
        self.assertEqual(agents['claude'].calls + agents['codex'].calls, [])
        (self.r.repo / 'my_notes.txt').unlink()
        git(self.r.repo, 'checkout', '-b', 'other')
        self.assertIn('not develop', loop.run())

    def test_restart_resumes_from_git_state(self):
        loop, agents = make_loop(self.r, {'claude': good_worker, 'codex': good_worker})
        loop.store.set_task('AI-005', state='IMPLEMENTING', agent='codex', attempts=1,
                            plan=json.dumps(plan_answer()))
        (self.r.repo / 'AI-005.py').write_text('x = 1\n')                  # its half-finished work
        loop.run(max_items=1)
        self.assertEqual(loop.store.task('AI-005')['state'], 'COMPLETE')
        writes = [c for a in agents.values() for c in a.calls if c[1]]
        self.assertEqual(writes, [])                                       # verified, not re-implemented

    def test_authorization_file(self):
        p = self.r.root / 'auth.json'
        self.assertIsNone(L.read_authorization(p))
        L.write_authorization('commit_push', 7, p)
        self.assertEqual(L.read_authorization(p)['mode'], 'commit_push')
        L.write_authorization('local_only', None, p)
        data = json.loads(p.read_text(encoding='utf-8'))
        data['by'] = 'agent'
        p.write_text(json.dumps(data))
        self.assertIsNone(L.read_authorization(p))                          # only the Founder's grant counts


if __name__ == '__main__':
    unittest.main()
