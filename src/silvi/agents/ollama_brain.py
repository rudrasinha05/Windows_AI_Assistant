"""Conversation with local Ollama, streamed sentence by sentence so SILVI starts talking quickly."""
from __future__ import annotations
import json
import re
import time
import urllib.request

ACTIONS = {
    'open_app': {'chrome', 'notepad', 'calculator', 'explorer', 'settings', 'vscode', 'taskmanager'},
    'open_site': {'youtube', 'google', 'gmail', 'whatsapp', 'github', 'chatgpt'},
    'open_folder': {'Downloads', 'Documents', 'Desktop', 'Pictures', 'Music', 'Videos'},
    'volume': {'up', 'down', 'mute'},
    'media': {'playpause', 'next', 'previous'},
    'youtube_search': None, 'google_search': None,   # free text
    'open_url': None, 'open_path': None, 'remember': None,
    'time': set(), 'date': set(), 'screenshot': set(), 'lock': set(),
}

# Instructions in English (small models follow English rules best); answers must come out in Devanagari
# so the Hindi voice pronounces them well. A few example turns teach the style and the action format.
SYSTEM = (
    'You are SILVI, a sweet, cheerful female voice assistant running on the user\'s Windows laptop. '
    'The user talks in Hindi or Hinglish; the text comes from speech recognition, so words may be misspelled '
    '("मुजे एक चोता साजोग सूनाओ" means "मुझे एक छोटा सा जोक सुनाओ"): guess what was meant. Rules: '
    '1) Answer in simple, natural Hindi written ONLY in Devanagari script; write English words in Devanagari too '
    '(क्रोम, यूट्यूब, पाइथन). 2) Be short: one or two short sentences, at most 25 words, because it is spoken aloud. '
    '3) You are female, so use feminine verbs (मैं बता रही हूँ, मैं कर सकती हूँ). 4) No lists, markdown or emojis. '
    '5) If the user asks for a computer task from this list, reply with ONLY one line <<action|argument>> and nothing else: '
    'open_app (chrome, notepad, calculator, explorer, settings, vscode, taskmanager), '
    'open_site (youtube, google, gmail, whatsapp, github, chatgpt), youtube_search (song or video name), '
    'google_search (search words), open_folder (Downloads, Documents, Desktop, Pictures, Music, Videos), '
    'volume (up, down, mute), media (playpause, next, previous), time, date, screenshot, lock. '
    '6) If the task is not in the list, politely say you cannot do that yet. '
    '7) Questions, jokes, advice and chat are NOT tasks: just answer them in Hindi.')
SHOTS = [
    ('आप कौन हो?', 'मैं सिल्वी हूँ, आपकी अपनी वॉइस असिस्टेंट। बताइए, मैं क्या मदद करूँ?'),
    ('ek joke sunao', 'टीचर ने पूछा, होमवर्क क्यों नहीं किया? बच्चा बोला, मैडम, बिजली चली गई थी और मेरा दिमाग़ भी सोलर वाला है!'),
    ('kesariya gaana bajao', '<<youtube_search|kesariya song>>'),
    ('mujhe neend aa rahi hai par kaam baaki hai', 'पाँच मिनट उठकर पानी पी लीजिए और थोड़ा टहल लीजिए, फिर छोटे-छोटे हिस्सों में काम कीजिए।'),
    ('whatsapp pe message bhej do', 'माफ़ कीजिए, मैसेज भेजना अभी मैं नहीं कर सकती। हाँ, व्हाट्सऐप खोल सकती हूँ।'),
]
OPTIONS = {'temperature': 0.5, 'num_predict': 90, 'num_ctx': 2048}
ACTION_RE = re.compile(r'<<\s*([a-z_]+)\s*(?:\|\s*([^>]*?))?\s*>>')
# the small model sometimes forgets the brackets: "volume|down" (seen on the laptop, and it was spoken aloud)
BARE_ACTION_RE = re.compile(r'^\s*<{0,2}\s*([a-z_]+)\s*(?:\|\s*([^<>\n]*?))?\s*>{0,2}\s*[.।]?\s*$')


def parse_action(text: str) -> tuple[str, str] | None:
    m = ACTION_RE.search(text) or BARE_ACTION_RE.match(text)
    if not m:
        return None
    name, arg = m.group(1), (m.group(2) or '').strip()
    allowed = ACTIONS.get(name, 'missing')
    if allowed == 'missing':
        return None
    if allowed is None:
        return (name, arg) if arg else None
    if allowed and arg not in allowed:
        fixed = {a.casefold(): a for a in allowed}.get(arg.casefold())
        return (name, fixed) if fixed else None
    return name, ('' if not allowed else arg)


class Brain:
    def __init__(self, url: str = 'http://127.0.0.1:11434', model: str = 'qwen2.5:3b', keep_alive: str = '30m'):
        self.url = url.rstrip('/')
        self.model = model
        self.keep_alive = keep_alive
        self.history: list[dict] = []

    def _post(self, path: str, payload: dict, timeout: float = 120):
        req = urllib.request.Request(self.url + path, data=json.dumps(payload).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)

    def _base(self) -> list[dict]:
        msgs = [{'role': 'system', 'content': SYSTEM}]
        for user, assistant in SHOTS:
            msgs += [{'role': 'user', 'content': user}, {'role': 'assistant', 'content': assistant}]
        return msgs

    def _payload(self, messages: list[dict], stream: bool, options: dict) -> dict:
        payload = {'model': self.model, 'messages': messages, 'stream': stream, 'keep_alive': self.keep_alive,
                   'options': options}
        if self.model.startswith(('qwen3', 'deepseek-r1')):
            payload['think'] = False  # no hidden "thinking": answer straight away
        return payload

    def warm(self) -> float:
        """Load the model AND process the fixed instructions now (same options as real questions, otherwise
        Ollama reloads the model), so the first real question is fast."""
        start = time.perf_counter()
        msgs = self._base() + [{'role': 'user', 'content': 'नमस्ते'}]
        with self._post('/api/chat', self._payload(msgs, False, dict(OPTIONS, num_predict=1)), 300) as r:
            r.read()
        return (time.perf_counter() - start) * 1000

    def reply(self, text: str, on_sentence) -> dict:
        """Streams the answer. on_sentence(str) is called for each finished sentence.
        Returns {'text', 'action', 'first_sentence_ms', 'total_ms'}."""
        start = time.perf_counter()
        messages = [*self._base(), *self.history[-6:], {'role': 'user', 'content': text}]
        payload = self._payload(messages, True, OPTIONS)
        full, pending, first_ms = '', '', None
        with self._post('/api/chat', payload) as resp:
            for raw in resp:
                if not raw.strip():
                    continue
                piece = json.loads(raw).get('message', {}).get('content', '')
                full += piece
                head = full.lstrip()
                if head.startswith('<') or (head[:1].isascii() and head[:1].islower()):
                    if '>>' in full:
                        break  # an action line: no speech needed
                    continue      # maybe a bare action ("volume|down"): decide when the answer is complete
                pending += piece
                while True:
                    m = re.search(r'[।.!?\n]', pending)
                    if not m or len(pending[:m.end()].strip()) < 4:
                        break
                    sentence, pending = pending[:m.end()].strip(), pending[m.end():]
                    if first_ms is None:
                        first_ms = (time.perf_counter() - start) * 1000
                    on_sentence(sentence)
        action = parse_action(full)
        head = full.lstrip()
        if not action and (head.startswith('<') or (head[:1].isascii() and head[:1].islower())):
            pending = re.sub(r'<<?[^>]*>>?|\b[a-z_]+\|\S*', '', full).strip()  # never read out tags or code
        if not action and pending.strip():
            if first_ms is None:
                first_ms = (time.perf_counter() - start) * 1000
            on_sentence(pending.strip())
        self.history += [{'role': 'user', 'content': text}, {'role': 'assistant', 'content': full.strip()}]
        return {'text': full.strip(), 'action': action, 'first_sentence_ms': first_ms,
                'total_ms': (time.perf_counter() - start) * 1000}
