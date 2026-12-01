"""BABA V5 tests. Real Silero VAD on real (synthetic) speech when espeak-ng is available."""
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

os.environ.setdefault('BABA5_HOME', tempfile.mkdtemp(prefix='baba5-test-'))

from baba5 import actions, brain as brain_module, config  # noqa: E402
from baba5.assistant import Assistant, Speaker  # noqa: E402
from baba5.brain import Brain, parse_action  # noqa: E402
from baba5.intents import match  # noqa: E402
from baba5.tts import devanagari_ratio, split_sentences  # noqa: E402


def speech(text, voice='hi'):
    path = Path(tempfile.mkdtemp()) / 's.wav'
    subprocess.run(['espeak-ng', '-v', voice, '-w', str(path), text], check=True, capture_output=True)
    with wave.open(str(path)) as w:
        rate = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    return np.interp(np.arange(0, len(a), rate / 16000), np.arange(len(a)), a)


def stream_of(*parts):
    out = []
    for p in parts:
        out.append(np.zeros(int(16000 * p)) if isinstance(p, (int, float)) else speech(p))
    a = np.concatenate(out)
    a = a + np.random.default_rng(1).normal(0, 200, len(a))
    return a.clip(-32768, 32767).astype(np.int16)


class IntentTests(unittest.TestCase):
    CASES = {
        'chrome kholo': ('open_app', 'chrome'), 'क्रोम खोलो': ('open_app', 'chrome'), 'Open Chrome.': ('open_app', 'chrome'),
        'नोटपैड खोलो': ('open_app', 'notepad'), 'calculator kholo': ('open_app', 'calculator'),
        'vs code kholo': ('open_app', 'vscode'), 'task manager kholo': ('open_app', 'taskmanager'),
        'Open YouTube.': ('open_site', 'youtube'), 'जीमेल खोलो': ('open_site', 'gmail'),
        'youtube pe kesariya chalao': ('youtube_search', 'kesariya'),
        'यूट्यूब पर अरिजीत के गाने चलाओ': ('youtube_search', 'अरिजीत के गाने'),
        'koi gaana chalao': ('youtube_search', 'hindi songs'),
        'google pe python tutorial search karo': ('google_search', 'python tutorial'),
        'गूगल पर दिल्ली का मौसम सर्च करो': ('google_search', 'दिल्ली का मौसम'),
        'टाइम क्या हुआ है': ('time', ''), 'kitne baje hain': ('time', ''), 'aaj kya date hai': ('date', ''),
        'आवाज़ बढ़ाओ': ('volume', 'up'), 'volume kam karo': ('volume', 'down'), 'म्यूट': ('volume', 'mute'),
        'downloads kholo': ('open_folder', 'Downloads'), 'डाउनलोड फोल्डर खोलो': ('open_folder', 'Downloads'),
        'gaana roko': ('media', 'playpause'), 'next song': ('media', 'next'),
        'screenshot lo': ('screenshot', ''), 'lock screen': ('lock', ''),
        'चुप हो जाओ': ('sleep', ''), 'so jao': ('sleep', ''), 'ruko': ('stop_speaking', ''),
    }

    def test_commands(self):
        for text, expected in self.CASES.items():
            m = match(text)
            self.assertIsNotNone(m, text)
            self.assertEqual((m.action, m.arg), expected, text)

    def test_conversation_is_not_a_command(self):
        for text in ('aap kaise ho', 'neural network kya hai', 'mera naam rudra hai', 'band karo chrome',
                     'आज मौसम कैसा है', 'tum kaun ho'):
            self.assertIsNone(match(text), text)

    def test_replies_are_devanagari(self):
        for text in self.CASES:
            m = match(text)
            if m.reply:
                self.assertGreaterEqual(devanagari_ratio(m.reply), 0.3, m.reply)  # the TTS Hindi threshold


class ActionTests(unittest.TestCase):
    def test_time_and_date_words(self):
        self.assertEqual(actions.time_reply(datetime(2026, 1, 1, 1, 20)), 'अभी रात के 1 बजकर 20 मिनट हुए हैं।')
        self.assertEqual(actions.time_reply(datetime(2026, 1, 1, 15, 0)), 'अभी दोपहर के 3 बजे हैं।')
        self.assertEqual(actions.time_reply(datetime(2026, 1, 1, 7, 5)), 'अभी सुबह के 7 बजकर 5 मिनट हुए हैं।')
        self.assertEqual(actions.date_reply(datetime(2026, 11, 22)), 'आज रविवार, 22 नवंबर 2026 है।')

    def test_unknown_things_refused(self):
        if os.name != 'nt':
            self.assertFalse(actions.run('open_app', 'chrome')[0])
        self.assertFalse(actions.run('format_disk', 'C:')[0])

    def test_ai_actions_are_allowlisted(self):
        self.assertEqual(parse_action('<<open_app|chrome>>'), ('open_app', 'chrome'))
        self.assertEqual(parse_action('<<open_folder|downloads>>'), ('open_folder', 'Downloads'))
        self.assertEqual(parse_action('<<time>>'), ('time', ''))
        self.assertIsNone(parse_action('<<shell|rm -rf>>'))
        self.assertIsNone(parse_action('<<open_app|cmd.exe>>'))
        self.assertIsNone(parse_action('<<youtube_search|>>'))


class TextTests(unittest.TestCase):
    def test_split_and_script(self):
        self.assertEqual(split_sentences('हाँ जी। मैं ठीक हूँ, आप बताइए क्या करूँ? ठीक।'),
                         ['हाँ जी। मैं ठीक हूँ, आप बताइए क्या करूँ?', 'ठीक।'])
        self.assertEqual(devanagari_ratio('ok'), 0.0)

    def test_config_roundtrip(self):
        path = Path(tempfile.mkdtemp()) / 's.json'
        cfg = config.load(path)
        self.assertEqual(cfg['tts_voice'], 'hf_alpha')
        cfg['tts_speed'] = 1.1
        config.save(cfg, path)
        self.assertEqual(config.load(path)['tts_speed'], 1.1)


# ---------- fakes ----------
class FakeTTS:
    def __init__(self):
        self.spoken = []

    def synth(self, text):
        self.spoken.append(text)
        return np.zeros(2400, dtype=np.float32), 24000, 1.0


class FakePlayer:
    def __init__(self, seconds=0.05):
        self.seconds, self.played, self.stopped = seconds, 0, False
        self._stop = threading.Event()

    def play(self, samples, rate):
        self._stop.clear()
        end = time.monotonic() + self.seconds
        while time.monotonic() < end:
            if self._stop.is_set():
                return False
            time.sleep(0.005)
        self.played += 1
        return True

    def stop(self):
        self.stopped = True
        self._stop.set()


class FakeMic:
    def __init__(self):
        import queue
        self.queue = queue.Queue()
        self.muted = threading.Event()
        self.started = self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def drain(self):
        while not self.queue.empty():
            self.queue.get_nowait()


class FakeBrain:
    def __init__(self, sentences=None, action=None, fail=False):
        self.sentences, self.action, self.fail, self.asked = sentences or [], action, fail, []

    def reply(self, text, on_sentence):
        self.asked.append(text)
        if self.fail:
            raise OSError('connection refused')
        for s in self.sentences:
            on_sentence(s)
        return {'text': ' '.join(self.sentences), 'action': self.action, 'first_sentence_ms': 5, 'total_ms': 10}


def make(brain=None, player=None, mic=None):
    tts = FakeTTS()
    calls = []

    def run_action(action, arg='', reply=''):
        calls.append((action, arg))
        return True, reply or 'ठीक है।'
    speaker = Speaker(tts, player or FakePlayer(), mic)
    cfg = config.load(Path('/nonexistent/settings.json'))
    return Assistant(cfg, None, speaker, brain or FakeBrain(), run_action=run_action), tts, calls


class AssistantTests(unittest.TestCase):
    def test_instant_command_skips_ai(self):
        brain = FakeBrain(['नहीं।'])
        a, tts, calls = make(brain)
        turn = a.handle_text('chrome kholo')
        a.speaker.wait(5)
        self.assertEqual(calls, [('open_app', 'chrome')])
        self.assertEqual(brain.asked, [])
        self.assertEqual(tts.spoken, ['क्रोम खोल दिया।'])
        self.assertEqual(turn['route'], 'instant:open_app')
        self.assertLess(turn['decided_ms'], 100)

    def test_conversation_streams_sentences_in_order(self):
        a, tts, calls = make(FakeBrain(['मैं बाबा हूँ।', 'आपकी असिस्टेंट।']))
        a.handle_text('tum kaun ho')
        a.speaker.wait(5)
        self.assertEqual(tts.spoken, ['मैं बाबा हूँ।', 'आपकी असिस्टेंट।'])
        self.assertEqual(calls, [])

    def test_ai_chosen_action_runs(self):
        a, tts, calls = make(FakeBrain(action=('open_folder', 'Documents')))
        turn = a.handle_text('mere kaam wali files dikhao')
        self.assertEqual(calls, [('open_folder', 'Documents')])
        self.assertEqual(turn['route'], 'ai-action:open_folder')

    def test_ollama_down_is_spoken_not_silent(self):
        a, tts, calls = make(FakeBrain(fail=True))
        turn = a.handle_text('kuch batao')
        a.speaker.wait(5)
        self.assertEqual(turn['route'], 'ai-error')
        self.assertIn('दिमाग़ जवाब नहीं दे रहा', tts.spoken[0])

    def test_sleep_and_wake(self):
        brain = FakeBrain(['हाँ।'])
        a, tts, calls = make(brain)
        a.handle_text('chup ho jao')
        self.assertTrue(a.sleeping)
        self.assertEqual(a.handle_text('tv par koi bol raha hai')['route'], 'ignored')
        self.assertEqual(a.handle_text('chrome kholo')['route'], 'ignored')
        self.assertEqual(brain.asked, [])
        self.assertEqual(a.handle_text('baba').get('route'), 'wake')
        self.assertFalse(a.sleeping)
        self.assertEqual(a.handle_text('बाबा').get('route'), 'wake')  # awake: just her name -> "जी, बोलिए"
        self.assertEqual(a.handle_text('अगर')['route'], 'ignored-short')  # lone fragment heard on the laptop
        self.assertEqual(a.handle_text('बाबा उते जायो')['route'], 'wake')  # awake + "baba uth jao": no AI rambling
        self.assertEqual(a.handle_text('बाबा एक जोक सुनाओ ना')['route'], 'ai')

    def test_mic_muted_while_speaking_and_back_after(self):
        mic = FakeMic()
        a, tts, calls = make(player=FakePlayer(0.3), mic=mic)
        a.handle_text('chrome kholo')
        time.sleep(0.1)
        self.assertTrue(mic.muted.is_set())
        self.assertTrue(a.speaker.wait(5))
        self.assertFalse(mic.muted.is_set())

    def test_stop_cuts_speech(self):
        player = FakePlayer(2.0)
        a, tts, calls = make(FakeBrain(['पहला वाक्य।', 'दूसरा वाक्य।', 'तीसरा वाक्य।']), player=player)
        a.handle_text('lambi kahani sunao')
        time.sleep(0.2)
        a.handle_text('ruko')
        self.assertTrue(a.speaker.wait(3))
        self.assertTrue(player.stopped)
        self.assertLess(player.played, 3)


FAKE_CLAUDE = r"""#!/usr/bin/env python3
import json, sys, time
def ev(e):
    print(json.dumps(e, ensure_ascii=False), flush=True)
print(json.dumps({'type': 'system', 'subtype': 'init', 'args': sys.argv[1:]}), flush=True)
turn = 0
for line in sys.stdin:
    msg = json.loads(line)['message']['content']
    turn += 1
    if 'limit' in msg:
        ev({'type': 'result', 'is_error': True, 'result': "You've hit your 5-hour limit"}); continue
    if 'mausam' in msg:
        ev({'type': 'stream_event', 'event': {'type': 'content_block_start', 'content_block': {'type': 'server_tool_use', 'name': 'web_search'}}})
        time.sleep(0.1)
        chunks = ['आज दिल्ली में ', 'धूप है, 24 डिग्री। ', 'छाता नहीं चाहिए।', '\n\nSources: [timeanddate](https://timeanddate.com/x), ', '[IMD](https://mausam.imd.gov.in)']
    elif 'chrome' in msg:
        chunks = ['जी, खोल रही हूँ।\n<<open_', 'app|chrome>>\n<<remember|उन्हें क्रोम पसंद है>>']
    else:
        chunks = ['तुमने पूछा था: ', msg[:10], f'। ये बारी {turn} है। 3.5 सही है।']
    for c in chunks:
        ev({'type': 'stream_event', 'event': {'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': c}}})
        time.sleep(0.01)
    ev({'type': 'result', 'is_error': False, 'result': ''.join(chunks)})
"""


class ClaudeBrainTests(unittest.TestCase):
    def setUp(self):
        from baba5.claude_brain import ClaudeBrain
        self.tmp = tempfile.TemporaryDirectory()
        exe = Path(self.tmp.name) / 'claude'
        exe.write_text(FAKE_CLAUDE, encoding='utf-8')
        exe.chmod(0o755)
        self.brain = ClaudeBrain(Path(self.tmp.name), 'haiku', str(exe), user='rudra')
        # Windows cannot execute the fixture's POSIX shebang; keep real CLI flags intact.
        import sys
        command = self.brain._command
        self.brain._command = lambda: [sys.executable, '-X', 'utf8', str(exe)] + command()[1:]


    def tearDown(self):
        self.brain.stop()
        self.tmp.cleanup()

    def test_one_process_keeps_the_conversation(self):
        got = []
        self.brain.reply('pehla sawaal', got.append)
        pid = self.brain._proc.pid
        r = self.brain.reply('doosra sawaal', got.append)
        self.assertEqual(self.brain._proc.pid, pid)          # no new start-up per question
        self.assertIn('ये बारी 2 है।', r['text'])
        self.assertIn('3.5 सही है।', got)                    # "3.5" is not cut as a sentence end

    def test_safe_flags_and_persona(self):
        cmd = self.brain._command()
        for flag in ('--restricted', '--strict-mcp-config', '--input-format', '--system-prompt-file'):
            self.assertIn(flag, cmd)
        self.assertNotIn('Bash', cmd[cmd.index('--tools') + 1])
        prompt = (Path(self.tmp.name) / 'claude_system_prompt.md').read_text(encoding='utf-8')
        self.assertIn('BABA', prompt)

    def test_actions_run_and_are_not_spoken(self):
        got = []
        r = self.brain.reply('chrome khol do', got.append)
        self.assertEqual(got, ['जी, खोल रही हूँ।'])
        self.assertEqual(r['actions'], [('open_app', 'chrome'), ('remember', 'उन्हें क्रोम पसंद है')])

    def test_search_reports_progress(self):
        progress, got = [], []
        self.brain.reply('aaj ka mausam', got.append, on_progress=progress.append)
        self.assertEqual(progress, ['tool'])
        self.assertEqual(got, ['आज दिल्ली में धूप है, 24 डिग्री।', 'छाता नहीं चाहिए।'])  # source list not read out

    def test_limit_falls_back_to_local_model(self):
        from baba5.claude_brain import HybridBrain
        local = FakeBrain(['लोकल जवाब।'])
        hybrid = HybridBrain(self.brain, local)
        got = []
        hybrid.reply('limit test', got.append)
        self.assertIn('लिमिट', got[0])
        self.assertEqual(got[-1], 'लोकल जवाब।')
        self.assertEqual(hybrid.last_source, 'local')
        got.clear()
        hybrid.reply('kuch aur', got.append)   # stays local for a while, no new notice
        self.assertEqual(got, ['लोकल जवाब।'])

    def test_remember_writes_memory(self):
        from baba5.claude_brain import remember
        f = Path(self.tmp.name) / 'memory.md'
        remember(f, 'उनका प्रोजेक्ट AGO है')
        self.assertIn('उनका प्रोजेक्ट AGO है', f.read_text(encoding='utf-8'))
        self.brain.stop()
        self.brain._command()   # the next start puts memory into the persona
        self.assertIn('AGO', (Path(self.tmp.name) / 'claude_system_prompt.md').read_text(encoding='utf-8'))


class LiveTests(unittest.TestCase):
    def test_tools_map_to_safe_actions(self):
        from baba5.live import call_tool, tool_declarations
        calls = []
        run = lambda a, arg, r: (calls.append((a, arg)), (True, r))[1]  # noqa: E731
        call_tool('open_app', {'app': 'chrome'}, run)
        call_tool('open_website', {'site': 'https://example.com/x'}, run)
        call_tool('open_website', {'site': 'YouTube'}, run)
        call_tool('play_youtube', {'query': 'kesariya'}, run)
        call_tool('set_volume', {'direction': 'down'}, run)
        self.assertEqual(calls, [('open_app', 'chrome'), ('open_url', 'https://example.com/x'),
                                 ('open_site', 'youtube'), ('youtube_search', 'kesariya'), ('volume', 'down')])
        self.assertFalse(call_tool('format_disk', {}, run)['ok'])
        names = {d['name']: d for d in tool_declarations()}
        self.assertEqual(names['hermes_task']['behavior'], 'NON_BLOCKING')   # she keeps talking meanwhile

    def test_gate_sends_only_speech_and_guards_echo(self):
        from baba5.live import Gate
        probs = iter([0.0] * 5 + [0.9] * 10 + [0.0] * 60)

        class FakeVad:
            def __call__(self, f):
                return next(probs)
        gate = Gate(FakeVad(), echo_guard=True, tail_s=0.5)
        quiet = np.zeros(512, np.int16)
        loud = (np.ones(512) * 4000).astype(np.int16)
        sent, ended = 0, False
        for i in range(75):
            out, e = gate.feed(loud if 5 <= i < 15 else quiet, bot_speaking=False)
            sent += len(out)
            ended = ended or e
            if e:
                break
            time.sleep(0.01)
        self.assertTrue(ended)
        self.assertGreater(sent, 10)                  # speech + pre-roll went out
        gate2 = Gate(type('V', (), {'__call__': lambda s, f: 0.9})(), echo_guard=True)
        soft = (np.ones(512) * 300).astype(np.int16)  # her own voice coming back through the speaker
        self.assertEqual(sum(len(gate2.feed(soft, True)[0]) for _ in range(10)), 0)


class SoundAlikeTests(unittest.TestCase):
    """Exact strings Whisper wrote in the laptop end-to-end test."""
    def test_misheard_commands_still_work(self):
        cases = {'ग्राम ख्लोए': ('open_app', 'chrome'), 'मेरा डाउन्लोट्स पुल्टर कोलो': ('open_folder', 'Downloads'),
                 'ताईम क्या हुए है': ('time', ''), 'नोट पेर खोलोई': ('open_app', 'notepad'),
                 'गना रुकोई': ('media', 'playpause'), 'जुप वो जाओ': ('sleep', ''),
                 'क्रोम खोलोई': ('open_app', 'chrome'), 'मेरा डाउनलोज पूल्टर कोलो': ('open_folder', 'Downloads'),
                 'अवास थोडी कम करो': ('volume', 'down'), 'ताईम क्या हुआ है': ('time', ''),
                 'जुप वो जाएउ': ('sleep', '')}
        for heard, want in cases.items():
            got = match(heard)
            self.assertEqual((got.action, got.arg) if got else None, want, heard)
        for heard in ('यूट्टूप पर केस्रिया गाना चलाओ', 'यूट्टुप पर केस्रिया गाना चलाओ'):
            yt = match(heard)
            self.assertEqual((yt.action, yt.reply), ('youtube_search', 'जी, यूट्यूब पर चला रही हूँ।'), heard)
            self.assertEqual(yt.arg, 'केस्रिया गाना')

    def test_normal_talk_is_not_a_command(self):
        for talk in ['कल का मौसम कैसा रहेगा', 'मैंने कल गूगल पर पढ़ा', 'कल मिलते हैं', 'चलो खाना खाते हैं',
                     'ये गाना बहुत अच्छा है', 'आप कोन होए?', 'मुझे एक कहानी सुनाओ', 'मेरे दोस्त को बुलाओ',
                     'तुम क्या कर रही हो', 'क्या तुम मेरी मदद करोगी', 'मेरा टाइम खराब चल रहा है', 'गोलगप्पे खाने चलें',
                     'मेरा दिमाग काम नहीं कर रहा', 'मैं थोड़ा थक गया हूँ', 'क्रिकेट मैच कब है']:
            self.assertIsNone(match(talk), talk)

    def test_misheard_name_wakes_her(self):
        a, tts, calls = make(FakeBrain(['x।']))
        a.handle_text('chup ho jao')
        self.assertEqual(a.handle_text('बाभा उते जायो')['route'], 'wake')


class VoiceCacheTests(unittest.TestCase):
    def test_command_replies_are_all_prepared(self):
        from baba5.intents import fixed_replies
        fixed = set(fixed_replies())
        for said in ['chrome kholo', 'youtube pe kesariya chalao', 'volume badhao', 'awaaz kam karo', 'downloads kholo',
                     'google pe weather search karo', 'screenshot lo', 'gaana roko', 'next song', 'chup ho jao',
                     'notepad kholo', 'whatsapp kholo', 'calculator kholo', 'task manager kholo', 'vs code kholo']:
            intent = match(said)
            self.assertIsNotNone(intent, said)
            self.assertIn(intent.reply, fixed, said)

    def test_cache_returns_saved_voice_without_synthesis(self):
        from baba5.tts import TTS
        calls = []

        class FakeKokoro:
            def create(self, text, voice, speed, lang):
                calls.append(text)
                return np.ones(2400, np.float32) * 0.1, 24000
        with tempfile.TemporaryDirectory() as d:
            t = TTS.__new__(TTS)
            t.kokoro, t.voice, t.speed = FakeKokoro(), 'hf_alpha', 1.0
            t._lock, t._memory, t.cache_dir, t._key_base = threading.Lock(), {}, Path(d), 'm|v|1|'
            self.assertEqual(t.prepare(['क्रोम खोल दिया।']), 1)
            t2 = TTS.__new__(TTS)  # a new start: comes from disk
            t2.kokoro, t2.voice, t2.speed = FakeKokoro(), 'hf_alpha', 1.0
            t2._lock, t2._memory, t2.cache_dir, t2._key_base = threading.Lock(), {}, Path(d), 'm|v|1|'
            samples, rate, ms = t2.synth('क्रोम खोल दिया।')
            self.assertEqual((len(samples), rate), (2400, 24000))
            self.assertEqual(calls, ['क्रोम खोल दिया।'])


class SttFilterTests(unittest.TestCase):
    def test_hallucination_loops_are_dropped(self):
        from baba5.stt import is_junk
        self.assertTrue(is_junk(' बढ़ाओ, बढ़ाओ, बढ़ाओ, बढ़ाओ, बढ़ाओ, बढ़ाओ, बढ़ाओ, बढ़ाओ'))  # seen on the laptop
        self.assertTrue(is_junk('Thank you.'))
        self.assertFalse(is_junk('क्रोम खोलो'))
        self.assertFalse(is_junk('यूट्यूब पर अरिजीत सिंह के गाने चलाओ'))


class FakeOllama(http.server.BaseHTTPRequestHandler):
    chunks = ['मैं ', 'बाबा ', 'हूँ।', ' आप', 'की मदद ', 'करती हूँ।']

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(200)
        self.end_headers()
        if self.path == '/api/generate':
            self.wfile.write(b'{"done":true}')
            return
        last = body['messages'][-1]['content']
        if 'chrome' in last:
            chunks = ['<<open_', 'app|chrome>>']
        elif 'awaaz' in last:
            chunks = ['volume', '|', 'down']          # the bracket-less answer qwen2.5:3b gave on the laptop
        else:
            chunks = self.chunks
        for c in chunks:
            self.wfile.write((json.dumps({'message': {'content': c}}) + '\n').encode())
            self.wfile.flush()
            time.sleep(0.02)

    def log_message(self, *a):
        pass


class BrainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeOllama)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f'http://127.0.0.1:{cls.server.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_streaming_sentences(self):
        brain = Brain(self.url)
        got = []
        result = brain.reply('tum kaun ho', got.append)
        self.assertEqual(got, ['मैं बाबा हूँ।', 'आपकी मदद करती हूँ।'])
        self.assertIsNone(result['action'])
        self.assertLess(result['first_sentence_ms'], result['total_ms'])
        self.assertEqual(len(brain.history), 2)
        self.assertGreater(brain.warm(), 0)

    def test_warm_uses_same_context_as_questions(self):
        # a different num_ctx makes Ollama reload the model -> 17 s first answer (seen on the laptop)
        brain = Brain(self.url, model='qwen3:4b')
        warm = brain._payload(brain._base(), False, dict(brain_module.OPTIONS, num_predict=1))
        real = brain._payload(brain._base(), True, brain_module.OPTIONS)
        self.assertEqual(warm['options']['num_ctx'], real['options']['num_ctx'])
        self.assertIs(real['think'], False)
        self.assertNotIn('think', Brain(self.url, model='qwen2.5:3b')._payload([], True, {}))

    def test_bare_action_is_run_not_spoken(self):
        got = []
        result = Brain(self.url).reply('awaaz thodi kam karo', got.append)
        self.assertEqual(got, [])
        self.assertEqual(result['action'], ('volume', 'down'))

    def test_action_line_is_not_spoken(self):
        got = []
        result = Brain(self.url).reply('chrome chalu kar do yaar', got.append)
        self.assertEqual(got, [])
        self.assertEqual(result['action'], ('open_app', 'chrome'))


@unittest.skipUnless(shutil.which('espeak-ng'), 'espeak-ng not installed')
class RealSpeechTests(unittest.TestCase):
    def test_vad_splits_two_sentences(self):
        from baba5.audio import VAD, Segmenter
        audio = stream_of(1.0, 'क्रोम खोलो', 1.2, 'आज मौसम कैसा है, मुझे बताओ', 1.5)
        seg = Segmenter(VAD())
        found = [u for i in range(0, len(audio), 512) for u in seg.feed(audio[i:i + 512])]
        self.assertEqual(len(found), 2)
        self.assertTrue(0.6 < len(found[0]) / 16000 < 2.0)

    def test_silence_and_noise_make_no_utterance(self):
        from baba5.audio import VAD, Segmenter
        noise = (np.random.default_rng(3).normal(0, 300, 16000 * 4)).astype(np.int16)
        seg = Segmenter(VAD())
        self.assertEqual([u for i in range(0, len(noise), 512) for u in seg.feed(noise[i:i + 512])], [])

    def test_full_loop_with_fake_microphone(self):
        """Real VAD on real speech -> (fake) hearing -> instant actions, through listen_forever."""
        from baba5.audio import VAD, Segmenter
        audio = stream_of(0.8, 'क्रोम खोलो', 1.2, 'यूट्यूब पर गाना चलाओ', 1.5)
        texts = iter(['क्रोम खोलो', 'यूट्यूब पर गाना चलाओ'])

        class STT:
            def transcribe(self, pcm):
                return next(texts), 1.0
        mic = FakeMic()
        a, tts, calls = make(mic=mic)
        a.stt = STT()

        def realtime_mic():  # like the real Microphone: 32 ms frames, dropped while muted
            for i in range(0, len(audio), 512):
                if not mic.muted.is_set():
                    mic.queue.put(audio[i:i + 512])
                time.sleep(512 / 16000)
        threading.Thread(target=realtime_mic, daemon=True).start()
        stop = threading.Event()
        worker = threading.Thread(target=a.listen_forever, args=(mic, Segmenter(VAD()), stop), daemon=True)
        worker.start()
        deadline = time.monotonic() + 15
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        stop.set()
        worker.join(3)
        self.assertEqual(calls, [('open_app', 'chrome'), ('youtube_search', 'गाना')])


class JobManagerTests(unittest.TestCase):
    def test_queue_cancel_and_done(self):
        import threading, time
        from baba5.live import JobManager
        gate = threading.Event()
        done, changes = [], []
        def runner(job):
            if job.task == 'slow':
                gate.wait(5)
            return f'ok {job.task}'
        jm = JobManager(runner=runner, on_change=lambda j: changes.append((j.id, j.status)),
                        on_done=done.append, max_parallel=1)
        a = jm.submit('slow')
        b = jm.submit('fast')
        self.assertEqual(a.status, 'running')
        self.assertEqual(b.status, 'queued')
        self.assertTrue(jm.cancel(b.id))
        c = jm.submit('fast2')
        gate.set()
        for _ in range(100):
            if c.status == 'done':
                break
            time.sleep(0.02)
        self.assertEqual(a.status, 'done')
        self.assertEqual(b.status, 'cancelled')
        self.assertEqual(c.result, 'ok fast2')
        self.assertEqual([j.id for j in done], [a.id, c.id])
        self.assertFalse(jm.cancel(a.id))
        self.assertEqual(len(jm.summary()), 3)

    def test_state_events_reach_listeners(self):
        from baba5.live import LiveBaba
        baba = LiveBaba('k', hermes=lambda t, a: 'x')
        seen = []
        baba.listeners.append(lambda kind, data: seen.append((kind, data.get('state'))))
        baba.muted = True
        baba.muted = True
        baba.muted = False
        self.assertEqual([s for k, s in seen if k == 'state'], ['muted', 'idle'])

    def test_jobs_through_livebaba_emit_events(self):
        import time
        from baba5.live import LiveBaba
        baba = LiveBaba('k', hermes=lambda t, a: f'result for {t}')
        seen = []
        baba.listeners.append(lambda kind, data: seen.append((kind, data.get('status'))))
        job = baba.jobs.submit('count pdfs', False)
        for _ in range(100):
            if job.status == 'done':
                break
            time.sleep(0.02)
        self.assertEqual(job.result, 'result for count pdfs')
        self.assertEqual([s for k, s in seen if k == 'job'], ['queued', 'running', 'done'])


if __name__ == '__main__':
    unittest.main()


class DesktopTests(unittest.TestCase):
    def test_hotkey_parse_and_tool_lines(self):
        try:
            from baba5.desktop import parse_hotkey, tool_line
        except ImportError:
            self.skipTest('PySide6 not installed')
        self.assertEqual(parse_hotkey('Ctrl+Alt+M'), (0x3, ord('M')))
        self.assertEqual(parse_hotkey('Ctrl+Shift+F9'), (0x6, 0x78))
        self.assertIsNone(parse_hotkey('M'))
        self.assertIsNone(parse_hotkey('Hyper+M'))
        self.assertIn('approved by you', tool_line('hermes_task', {'task': 'make repo', 'approved': True}))
        self.assertEqual(tool_line('open_app', {'app': 'notepad'}), 'Opened: notepad')

    def test_display_state(self):
        try:
            from baba5.hud import display_state
        except ImportError:
            self.skipTest('PySide6 not installed')
        self.assertEqual(display_state('idle', 2), 'working')
        self.assertEqual(display_state('speaking', 2), 'speaking')
        self.assertEqual(display_state('muted', 1), 'muted')
        self.assertEqual(display_state('idle', 0), 'idle')


class VoiceStabilityTests(unittest.TestCase):
    def test_gate_learns_echo_level(self):
        import numpy as np
        from baba5.live import Gate
        g = Gate(lambda f: 0.9, echo_guard=True)
        loud_echo = (np.ones(512) * 4000).astype(np.int16)
        for _ in range(60):                       # she talks through speakers, the mic hears 4000 rms
            frames, _ = g.feed(loud_echo, bot_speaking=True)
            self.assertEqual(frames, [])          # never mistaken for the user
        self.assertGreater(g.barge_threshold(), 9000)
        shout = (np.ones(512) * 12000).astype(np.int16)
        opened = False
        for _ in range(6):
            frames, _ = g.feed(shout, bot_speaking=True)
            opened = opened or bool(frames)
        self.assertTrue(opened)                   # clearly louder than her echo: barge-in still works
        self.assertTrue(g.barge)

    def test_voice_report(self):
        from baba5.voice_report import report
        rows = [('21:00:01', 'baba', {'text': 'जी?'}), ('21:00:02', 'voice_start', {'barge': False, 'rms': 900, 'echo': 0, 'since_her': 0.9}),
                ('21:00:03', 'user', {'text': 'जी'}), ('21:00:05', 'voice_start', {'barge': True, 'rms': 9000, 'echo': 3000, 'since_her': 0}),
                ('21:00:05', 'interrupted', {})]
        r = report(rows)
        self.assertIn('Likely echo (you "said" words she had just said): 1', r)
        self.assertIn('barge-in): 1; Gemini actually stopped her: 1', r)

    def test_new_tools_declared(self):
        from baba5.live import tool_declarations
        names = {t['name'] for t in tool_declarations()}
        self.assertTrue({'chat_type', 'chat_send', 'mic_off'} <= names)
        from baba5 import winchat
        if __import__('os').name != 'nt':
            self.assertFalse(winchat.type_into('chatgpt', 'x')['ok'])
