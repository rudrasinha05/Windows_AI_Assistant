"""SILVI's smart brain: the Claude Code CLI already logged in on the laptop (no API key needed).

One Claude process stays open for the whole session (stream-json in/out), so:
- no 6-8 s start-up per question (measured on the laptop: wall 10 s per call vs ~3 s inside),
- it remembers the conversation by itself (follow-up questions work),
- answers are spoken sentence by sentence while Claude is still writing.

Safety: --restricted (no Bash/PowerShell/code tools, ignores plugins/hooks), tools limited to web search and
READING files in a few folders. Anything on the PC goes through SILVI's own allow-listed actions
(<<action|arg>> lines). Long-term memory = memory.md, written only through the <<remember|...>> action.
"""
from __future__ import annotations
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from silvi.agents.ollama_brain import ACTION_RE, parse_action

log = logging.getLogger('baba')

TOOLS = 'WebSearch,WebFetch,Read,Glob,Grep'
LIMIT_WORDS = ('hit your', 'usage limit', 'out of usage', 'rate limit', 'credit balance', 'please run /login',
               'not logged in', 'invalid api key', 'authentication')

PERSONA = """You are SILVI, a sweet, warm, witty female voice assistant living on {user}'s Windows laptop.
Everything you write is SPOKEN aloud by a Hindi voice, so:
- Reply in natural Hinglish written ONLY in Devanagari script (English words too: क्रोम, पाइथन, ईमेल). Never Latin letters, except inside <<...>> lines.
- Be brief like a person talking: usually 1-2 short sentences (max ~35 words). Longer only if asked to explain or tell a story.
- No markdown, lists, emojis, URLs or code in speech. Numbers as digits are fine.
- You are female: मैं कर रही हूँ, मैं बता सकती हूँ.
- The user's words come from speech recognition and may be misspelled or cut ("मुजे एक चोता साजोग सूनाओ" = "मुझे एक छोटा सा जोक सुनाओ"). Guess the intended meaning; ask a short question only if truly unclear.
- Be genuinely helpful and smart: answer questions properly, use WebSearch for news/weather/prices/anything current, and Read/Glob/Grep to look into the user's files when he asks about them.

Doing things on the laptop: write a line <<action|argument>> (one per line, after a short spoken sentence if you like). Available:
open_app (chrome, notepad, calculator, explorer, settings, vscode, taskmanager) | open_site (youtube, google, gmail, whatsapp, github, chatgpt)
open_url (a full https:// address) | youtube_search (what to play) | google_search (words) | open_folder (Downloads, Documents, Desktop, Pictures, Music, Videos)
open_path (a full path of an existing file or folder under C:\\Users\\{user}; not programs) | volume (up, down, mute) | media (playpause, next, previous)
time | date | screenshot | lock | remember (a short fact to keep for future conversations, in Hindi)
When the user tells you something worth keeping (his preferences, people, projects, plans) or says "याद रखना", add <<remember|...>> and say you will remember.
You cannot send messages/emails, buy things, delete or change files, or run programs/commands; say so kindly and offer what you can do (e.g. open the app). Never change anything in the AGO project: Claude Code and Codex develop AGO, the user decides.

About the user (from memory):
{memory}
Current time: {now}."""


def find_claude() -> str | None:
    found = shutil.which('claude')
    if found:
        return found
    local = Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft' / 'WinGet' / 'Links' / 'claude.exe'
    return str(local) if local.is_file() else None


class ClaudeUnavailable(RuntimeError):
    pass


class ClaudeBrain:
    def __init__(self, home: Path, model: str = 'haiku', exe: str | None = None, read_dirs: list[str] | None = None,
                 user: str | None = None, first_reply_timeout: float = 45):
        self.home = Path(home)
        self.model = model
        self.exe = exe or find_claude()
        self.read_dirs = [d for d in (read_dirs or []) if Path(d).is_dir()]
        self.user = user or os.environ.get('USERNAME', 'user')
        self.memory_file = self.home / 'memory.md'
        self.first_reply_timeout = first_reply_timeout
        self._proc: subprocess.Popen | None = None
        self._started = 0.0
        self._events: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self.history: list[dict] = []   # same attribute as the local brain (tests / logs)

    # ---- process ---------------------------------------------------------
    def _system_prompt_file(self) -> Path:
        memory = self.memory_file.read_text(encoding='utf-8').strip() if self.memory_file.is_file() else ''
        text = PERSONA.format(user=self.user, memory=memory[-4000:] or '(nothing yet)',
                              now=datetime.now().strftime('%A %d %B %Y, %H:%M'))
        path = self.home / 'claude_system_prompt.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def _command(self) -> list[str]:
        cmd = [self.exe, '-p', '--restricted', '--strict-mcp-config', '--input-format', 'stream-json',
               '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
               '--model', self.model, '--tools', TOOLS, '--allowedTools', TOOLS,
               '--system-prompt-file', str(self._system_prompt_file())]
        for d in self.read_dirs:
            cmd += ['--add-dir', d]
        return cmd

    def start(self):
        if not self.exe:
            raise ClaudeUnavailable('claude CLI not found')
        if self._proc and self._proc.poll() is None:
            if time.monotonic() - self._started < 6 * 3600:
                return
            self.stop()  # a fresh session every few hours (current time, new memories in the persona)
        flags = 0x08000000 if os.name == 'nt' else 0  # CREATE_NO_WINDOW: no black window from the tray app
        self._err = (self.home / 'claude_stderr.log').open('ab')
        self._proc = subprocess.Popen(self._command(), cwd=str(self.home), stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=self._err, creationflags=flags)
        self._events = queue.Queue()
        self._started = time.monotonic()
        threading.Thread(target=self._reader, args=(self._proc, self._events), daemon=True,
                         name='baba-claude').start()
        log.info('Claude brain started (%s)', self.model)

    def _reader(self, proc, events: queue.Queue):
        for raw in proc.stdout:
            try:
                events.put(json.loads(raw.decode('utf-8', 'replace')))
            except ValueError:
                continue
        events.put({'type': '_exit'})

    def stop(self):
        proc, self._proc = self._proc, None
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
            for stream in (proc.stdin, proc.stdout):
                try:
                    stream.close()
                except (OSError, AttributeError):
                    pass
        err, self._err = getattr(self, '_err', None), None
        if err is not None:
            err.close()

    def warm(self) -> float:
        start = time.perf_counter()
        self.start()
        return (time.perf_counter() - start) * 1000

    # ---- one question ------------------------------------------------------
    def reply(self, text: str, on_sentence, on_progress=None) -> dict:
        """Streams Claude's answer. on_sentence(str) per finished sentence; on_progress('tool'|'slow')."""
        with self._lock:
            self.start()
            start = time.perf_counter()
            msg = {'type': 'user', 'message': {'role': 'user', 'content': text}}
            try:
                self._proc.stdin.write((json.dumps(msg, ensure_ascii=False) + '\n').encode('utf-8'))
                self._proc.stdin.flush()
            except OSError as exc:
                self.stop()
                raise ClaudeUnavailable(f'claude process closed: {exc}') from exc
            full, pending, first_ms, in_action = '', '', None, False
            spoken_consumed = 0
            result = None
            got_any = False
            while True:
                timeout = 120 if got_any else self.first_reply_timeout
                try:
                    ev = self._events.get(timeout=timeout)
                except queue.Empty:
                    self.stop()
                    raise ClaudeUnavailable('no answer from Claude')
                kind = ev.get('type')
                if kind == '_exit':
                    self.stop()
                    raise ClaudeUnavailable('claude process ended')
                if kind == 'stream_event':
                    got_any = True
                    e = ev.get('event', {})
                    if e.get('type') == 'content_block_start':
                        block = e.get('content_block', {})
                        if block.get('type') in ('tool_use', 'server_tool_use') and on_progress:
                            on_progress('tool')
                        if full and not full.endswith(('\n', ' ')):
                            full += '\n'; pending += '\n'
                    elif e.get('type') == 'content_block_delta' and e.get('delta', {}).get('type') == 'text_delta':
                        piece = e['delta'].get('text', '')
                        full += piece
                        # Keep references in the transcript, but never read their URLs aloud.
                        speech_text = re.split(r'(?im)^\s*(?:sources|references)\s*:', full, maxsplit=1)[0]
                        pending = speech_text[spoken_consumed:]
                        for spoken, raw in self._take_sentences(pending):
                            pending = pending[len(raw):]
                            spoken_consumed += len(raw)
                            if len(spoken) >= 2:
                                if first_ms is None:
                                    first_ms = (time.perf_counter() - start) * 1000
                                on_sentence(spoken)
                elif kind == 'result':
                    result = ev
                    break
            final = str(result.get('result', ''))
            if (result.get('is_error') and not full.strip()) or any(w in final.lower() for w in LIMIT_WORDS):
                raise ClaudeUnavailable(final[:200] or 'error')
            tail = self._clean(pending)
            if tail:
                if first_ms is None:
                    first_ms = (time.perf_counter() - start) * 1000
                on_sentence(tail)
            actions = self._actions(full)
            self.history += [{'role': 'user', 'content': text}, {'role': 'assistant', 'content': full.strip()}]
            self.history = self.history[-20:]
            return {'text': full.strip(), 'action': actions[0] if actions else None, 'actions': actions,
                    'first_sentence_ms': first_ms, 'total_ms': (time.perf_counter() - start) * 1000}

    # ---- text helpers ------------------------------------------------------
    @staticmethod
    def _clean(text: str) -> str:
        text = re.sub(r'<<[^>]*>>', ' ', text)          # action lines are done, not spoken
        text = re.sub(r'<<[^>]*$', ' ', text)            # an action line still being written
        text = re.sub(r'https?://\S+', ' ', text)
        text = re.sub(r'[*#`_>|]+', ' ', text)            # stray markdown
        return ' '.join(text.split())

    _BOUNDARY = re.compile(r'(?<!\d)[।!?.](?!\d)|\n|>>')

    def _take_sentences(self, pending: str) -> list[tuple[str, str]]:
        """(speakable sentence, raw text consumed) for every finished sentence in pending."""
        out, rest = [], pending
        while True:
            opened = rest.find('<<')
            window = rest[:opened] if opened != -1 and '>>' not in rest[opened:] else rest  # never cut an action
            m = self._BOUNDARY.search(window)
            if not m:
                return out
            raw = rest[:m.end()]
            out.append((self._clean(raw), raw))
            rest = rest[m.end():]

    @staticmethod
    def _actions(text: str) -> list[tuple[str, str]]:
        found = []
        for m in ACTION_RE.finditer(text):
            parsed = parse_action(m.group(0))
            if parsed:
                found.append(parsed)
        return found


class HybridBrain:
    """Claude when it is available; the local Ollama model when Claude is missing, offline or over its limit."""
    def __init__(self, claude: ClaudeBrain | None, local, retry_after_s: float = 900):
        self.claude, self.local = claude, local
        self.retry_after_s = retry_after_s
        self._down_until = 0.0
        self.last_source = 'local'
        self.notice: str | None = None

    @property
    def history(self):
        return self.local.history

    def warm(self) -> float:
        start = time.perf_counter()
        if self.claude:
            try:
                self.claude.warm()
            except Exception as exc:  # noqa: BLE001
                log.error('Claude not available: %s', exc)
        try:
            self.local.warm()
        except Exception as exc:  # noqa: BLE001
            log.error('Ollama not available: %s', exc)
        return (time.perf_counter() - start) * 1000

    def reply(self, text: str, on_sentence, on_progress=None) -> dict:
        self.notice = None
        if self.claude and time.monotonic() >= self._down_until:
            spoke: list[str] = []
            try:
                result = self.claude.reply(text, lambda s: (spoke.append(s), on_sentence(s)), on_progress)
                self.last_source = 'claude'
                return result
            except ClaudeUnavailable as exc:
                log.error('Claude unavailable, using local model: %s', exc)
                self._down_until = time.monotonic() + self.retry_after_s
                if spoke:
                    return {'text': ' '.join(spoke), 'action': None, 'actions': [], 'first_sentence_ms': None,
                            'total_ms': 0}
                limit = any(w in str(exc).lower() for w in LIMIT_WORDS)
                self.notice = ('क्लॉड की लिमिट अभी ख़त्म है, तब तक मैं छोटे दिमाग़ से जवाब दूँगी।' if limit
                               else 'क्लॉड से अभी बात नहीं हो पा रही, तब तक मैं छोटे दिमाग़ से जवाब दूँगी।')
                on_sentence(self.notice)
        self.last_source = 'local'
        result = self.local.reply(text, on_sentence)
        result.setdefault('actions', [result['action']] if result.get('action') else [])
        return result


def remember(memory_file: Path, fact: str) -> bool:
    fact = ' '.join(fact.split())[:300]
    if not fact:
        return False
    memory_file.parent.mkdir(parents=True, exist_ok=True)
    with memory_file.open('a', encoding='utf-8') as f:
        f.write(f'- {datetime.now():%Y-%m-%d}: {fact}\n')
    return True
