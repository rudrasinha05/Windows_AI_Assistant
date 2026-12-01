"""Step-by-step diagnosis with timings, written to diag_result.txt (next to the .bat).

Every risky step runs in a child process with a time limit, so one hang cannot block the rest.
python -m baba5.diag
"""
from __future__ import annotations
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'diag_result.txt'


def log(msg: str):
    line = f'{time.strftime("%H:%M:%S")} {msg}'
    print(line, flush=True)
    with OUT.open('a', encoding='utf-8') as f:
        f.write(line + '\n')



LAB_PROMPT = (
    'You are BABA, a sweet, cheerful female voice assistant running on the user\'s Windows laptop. '
    'The user talks in Hindi or Hinglish. Rules: '
    '1) Answer in simple, natural Hindi written ONLY in Devanagari script; write English words in Devanagari too '
    '(क्रोम, यूट्यूब, पाइथन). 2) Be short: one or two short sentences, at most 25 words, because it is spoken aloud. '
    '3) You are female, so use feminine verbs (मैं बता रही हूँ, मैं कर सकती हूँ). 4) No lists, markdown or emojis. '
    '5) If the user asks for a computer task from this list, reply with ONLY one line <<action|argument>> and nothing else: '
    'open_app (chrome, notepad, calculator, explorer, settings, vscode, taskmanager), '
    'open_site (youtube, google, gmail, whatsapp, github, chatgpt), youtube_search (song or video name), '
    'google_search (search words), open_folder (Downloads, Documents, Desktop, Pictures, Music, Videos), '
    'volume (up, down, mute), media (playpause, next, previous), time, date, screenshot, lock. '
    '6) If the task is not in the list, politely say you cannot do that yet.')
LAB_SHOTS = [
    ('आप कौन हो?', 'मैं बाबा हूँ, आपकी अपनी वॉइस असिस्टेंट। बताइए, मैं क्या मदद करूँ?'),
    ('python kya hai', 'पाइथन एक आसान प्रोग्रामिंग भाषा है, जिससे वेबसाइट, ऐप और एआई बनाए जाते हैं।'),
    ('kesariya gaana bajao', '<<youtube_search|kesariya song>>'),
]

CHILD = {
    'devices': r'''
import sounddevice as sd, json
print('DEFAULT', sd.default.device)
for i, d in enumerate(sd.query_devices()):
    print('DEV', i, d['name'], 'in', d['max_input_channels'], 'out', d['max_output_channels'], 'hostapi', d['hostapi'], 'sr', d['default_samplerate'])
for i, h in enumerate(sd.query_hostapis()):
    print('HOSTAPI', i, h['name'], 'def_in', h['default_input_device'], 'def_out', h['default_output_device'])
''',
    'play_blocking': r'''
import numpy as np, sounddevice as sd, time
t = np.arange(24000) / 24000
tone = (0.15 * np.sin(2 * np.pi * 440 * t)).astype(np.float32).reshape(-1, 1)
s = time.perf_counter()
with sd.OutputStream(samplerate=24000, channels=1, dtype='float32', blocksize=1024) as st:
    for i in range(0, len(tone), 1024):
        st.write(tone[i:i+1024])
print('PLAY_OK %.0f ms for 1.0 s tone' % ((time.perf_counter() - s) * 1000))
''',
    'play_simple': r'''
import numpy as np, sounddevice as sd, time
t = np.arange(24000) / 24000
tone = (0.15 * np.sin(2 * np.pi * 660 * t)).astype(np.float32)
s = time.perf_counter()
sd.play(tone, 24000); sd.wait()
print('PLAY_SIMPLE_OK %.0f ms' % ((time.perf_counter() - s) * 1000))
''',
    'mic': r'''
import numpy as np, sounddevice as sd, time
s = time.perf_counter()
rec = sd.rec(int(1.5 * 16000), samplerate=16000, channels=1, dtype='int16'); sd.wait()
print('MIC_OK %.0f ms, peak %d, rms %.1f' % ((time.perf_counter() - s) * 1000, int(np.abs(rec).max()), float(np.sqrt((rec.astype(float) ** 2).mean()))))
''',
    'ort': r'''
import onnxruntime as ort, os
print('ORT', ort.__version__, ort.get_available_providers(), 'cpus', os.cpu_count())
''',
    'kokoro': r'''
import time, os
from baba5.config import MODELS
s = time.perf_counter()
from kokoro_onnx import Kokoro
k = Kokoro(str(MODELS / 'kokoro-v1.0.int8.onnx'), str(MODELS / 'voices-v1.0.bin'))
print('KOKORO_LOAD %.0f ms' % ((time.perf_counter() - s) * 1000))
for text in ['क्रोम खोलो।', 'नमस्ते, मैं बाबा हूँ। बताइए, आज क्या करना है?', 'क्रोम खोल दिया।', 'अभी रात के 2 बजकर 10 मिनट हुए हैं।']:
    s = time.perf_counter()
    a, r = k.create(text, voice='hf_alpha', speed=1.0, lang='hi')
    print('KOKORO %.0f ms for %.2f s audio: %s' % ((time.perf_counter() - s) * 1000, len(a) / r, text))
''',
    'whisper_cpu': r'''
import time, wave, numpy as np
from baba5.config import MODELS, LOGS
s = time.perf_counter()
from faster_whisper import WhisperModel
print('IMPORT %.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
s = time.perf_counter()
m = WhisperModel('small', device='cpu', compute_type='int8', download_root=str(MODELS / 'whisper'))
print('WHISPER_CPU_LOAD %.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
def run(a):
    s = time.perf_counter()
    seg, info = m.transcribe(a, language='hi', beam_size=1, best_of=1, temperature=0.0, condition_on_previous_text=False,
                             without_timestamps=True, vad_filter=False, max_new_tokens=64)
    txt = ' '.join(x.text for x in seg)
    return txt, (time.perf_counter() - s) * 1000
print('WARM %r %.0f ms' % run(np.zeros(16000, np.float32)), flush=True)
w = wave.open(str(LOGS / 'selftest_voice.wav'))
raw = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
rate = w.getframerate()
idx = np.arange(0, len(raw), rate / 16000)
a16 = np.interp(idx, np.arange(len(raw)), raw).astype(np.float32)
print('AUDIO %.2f s' % (len(a16) / 16000))
for i in range(3):
    print('WHISPER_CPU %r %.0f ms' % run(a16), flush=True)
''',
    'whisper_cuda': r'''
import time, numpy as np
from baba5.stt import _add_cuda_dlls
_add_cuda_dlls()
import ctranslate2
print('CT2', ctranslate2.__version__, 'cuda devices', ctranslate2.get_cuda_device_count(), flush=True)
from baba5.config import MODELS
from faster_whisper import WhisperModel
s = time.perf_counter()
m = WhisperModel('small', device='cuda', compute_type='float16', download_root=str(MODELS / 'whisper'))
print('WHISPER_CUDA_LOAD %.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
s = time.perf_counter()
seg, info = m.transcribe(np.zeros(16000, np.float32), language='hi', beam_size=1)
list(seg)
print('WHISPER_CUDA_RUN %.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
''',
    'ollama': r'''
import json, time, urllib.request
def post(path, body, timeout=120):
    req = urllib.request.Request('http://127.0.0.1:11434' + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    return urllib.request.urlopen(req, timeout=timeout)
s = time.perf_counter()
tags = json.load(urllib.request.urlopen('http://127.0.0.1:11434/api/tags', timeout=5))
print('OLLAMA_MODELS', [m['name'] for m in tags.get('models', [])])
s = time.perf_counter()
post('/api/generate', {'model': 'qwen2.5:3b', 'prompt': '', 'keep_alive': '30m'}).read()
print('OLLAMA_WARM %.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
from baba5.brain import Brain
b = Brain('http://127.0.0.1:11434', 'qwen2.5:3b', '30m')
for q in ['आप कौन हो?', 'मुझे एक छोटा सा जोक सुनाओ', 'python kya hai, ek line me batao']:
    r = b.reply(q, lambda s: None)
    print('OLLAMA first %.0f ms total %.0f ms action %s text %r' % (r['first_sentence_ms'] or -1, r['total_ms'], r['action'], r['text'][:150]), flush=True)
ps = json.load(urllib.request.urlopen('http://127.0.0.1:11434/api/ps', timeout=5))
print('OLLAMA_PS', [(m['name'], m.get('size_vram'), m.get('size')) for m in ps.get('models', [])])
''',
    'stt_compare': r"""
import time, numpy as np, subprocess
from baba5.stt import cuda_ready
print('cuda', cuda_ready(), flush=True)
from baba5.config import MODELS
from baba5.tts import TTS
from baba5.e2e import COMMANDS, to16k
extra = ['यूट्यूब पर अरिजीत सिंह के गाने चलाओ।', 'आवाज़ थोड़ी कम करो।', 'गूगल पर आज का मौसम सर्च करो।', 'स्क्रीनशॉट लो।']
clips = []
for v in ('hm_omega', 'hf_beta'):
    t = TTS(str(MODELS / 'kokoro-v1.0.onnx'), str(MODELS / 'voices-v1.0.bin'), voice=v, provider='cuda')
    for c in COMMANDS[:9] + extra:
        a, r, _ = t.synth(c)
        clips.append((v, c, (to16k(a, r) / 32768).astype(np.float32)))
    del t
print('clips', len(clips), flush=True)
from faster_whisper import WhisperModel
PROMPT = 'बाबा, क्रोम खोलो, यूट्यूब पर गाना चलाओ, नोटपैड, डाउनलोड्स फोल्डर, टाइम क्या हुआ है, चुप हो जाओ।'
for name in ('small', 'large-v3-turbo'):
    s = time.perf_counter()
    m = WhisperModel(name, device='cuda', compute_type='int8_float16', download_root=str(MODELS / 'whisper'))
    print('LOAD', name, '%.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
    print(subprocess.run(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip())
    for prompt in (None, PROMPT):
        tot = 0
        for v, c, a in clips:
            s = time.perf_counter()
            seg, info = m.transcribe(a, language='hi', beam_size=1, best_of=1, temperature=0.0, condition_on_previous_text=False,
                                     without_timestamps=True, vad_filter=False, max_new_tokens=200, initial_prompt=prompt)
            txt = ' '.join(x.text for x in seg).strip()
            ms = (time.perf_counter() - s) * 1000; tot += ms
            print('  %s %s %s %.0f ms | %s => %s' % (name, 'P' if prompt else '-', v, ms, c, txt), flush=True)
        print('AVG', name, 'P' if prompt else '-', '%.0f ms' % (tot / len(clips)), flush=True)
    del m
""",
    'tts_real': r"""
import time
from baba5.config import MODELS
from baba5.tts import TTS
texts = ['क्रोम खोलो।', 'नमस्ते, मैं बाबा हूँ। बताइए, आज क्या करना है?', 'क्रोम खोल दिया।', 'अभी रात के 2 बजकर 10 मिनट हुए हैं।',
         'पाइथन एक आसान प्रोग्रामिंग भाषा है, जिससे वेबसाइट, ऐप और एआई बनाए जाते हैं।']
for prov in ('cuda', 'cpu'):
    s = time.perf_counter()
    t = TTS(str(MODELS / 'kokoro-v1.0.onnx'), str(MODELS / 'voices-v1.0.bin'), provider=prov)
    print('TTS', prov, t.provider, 'load+warm %.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
    for x in texts:
        s = time.perf_counter(); ph = t.kokoro.tokenizer.phonemize(x, 'hi'); pm = (time.perf_counter() - s) * 1000
        a, r, ms = t.synth(x)
        print('  %s phonemes %.0f ms, total %.0f ms for %.2f s: %s | %s' % (prov, pm, ms, len(a) / r, x, ph[:60]), flush=True)
""",
    'nvsmi': r"""
import subprocess
print(subprocess.run(['nvidia-smi', '--query-gpu=name,driver_version,memory.used,memory.total', '--format=csv'], capture_output=True, text=True).stdout)
""",
    'whisper_gpu': r"""
import time, wave, numpy as np, subprocess
from baba5.stt import _add_cuda_dlls
_add_cuda_dlls()
from baba5.config import MODELS, LOGS
from faster_whisper import WhisperModel
w = wave.open(str(LOGS / 'selftest_voice.wav'))
raw = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
idx = np.arange(0, len(raw), w.getframerate() / 16000)
a16 = np.interp(idx, np.arange(len(raw)), raw).astype(np.float32)
for model, compute in (('small', 'float16'), ('small', 'int8_float16')):
    s = time.perf_counter()
    try:
        m = WhisperModel(model, device='cuda', compute_type=compute, download_root=str(MODELS / 'whisper'))
    except Exception as e:
        print('LOAD_FAIL', model, compute, str(e)[:200]); continue
    print('LOAD', model, compute, '%.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
    for i in range(3):
        s = time.perf_counter()
        seg, info = m.transcribe(a16, language='hi', beam_size=1, best_of=1, temperature=0.0, condition_on_previous_text=False,
                                 without_timestamps=True, vad_filter=False, max_new_tokens=60)
        txt = ' '.join(x.text for x in seg)
        print('RUN', model, compute, '%.0f ms' % ((time.perf_counter() - s) * 1000), repr(txt), flush=True)
    print(subprocess.run(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip())
    del m
""",
    'kokoro_lab': r"""
import time, numpy as np
from baba5.stt import cuda_ready
print('cuda_ready', cuda_ready())
import onnxruntime as ort
try:
    ort.preload_dlls()
except Exception as e:
    print('preload_dlls', e)
from baba5.config import MODELS
from kokoro_onnx import Kokoro
print('providers', ort.get_available_providers(), ort.__version__)
texts = ['क्रोम खोलो।', 'नमस्ते, मैं बाबा हूँ। बताइए, आज क्या करना है?', 'क्रोम खोल दिया।', 'अभी रात के 2 बजकर 10 मिनट हुए हैं।']
combos = []
avail = ort.get_available_providers()
for name in ('kokoro-v1.0.fp16.onnx', 'kokoro-v1.0.onnx', 'kokoro-v1.0.int8.onnx'):
    if 'CUDAExecutionProvider' in avail:
        combos.append((name, 'cuda'))
    if 'DmlExecutionProvider' in avail:
        combos.append((name, 'dml'))
    if name != 'kokoro-v1.0.int8.onnx':
        combos.append((name, 'cpu4'))
for name, dev in combos:
    path = MODELS / name
    if not path.is_file():
        print('MISSING', name); continue
    so = ort.SessionOptions()
    so.log_severity_level = 3
    prov = ['CPUExecutionProvider']
    if dev == 'cpu4':
        so.intra_op_num_threads = 4
    if dev == 'cuda':
        prov = [('CUDAExecutionProvider', {'cudnn_conv_algo_search': 'HEURISTIC'}), 'CPUExecutionProvider']
    if dev == 'dml':
        so.enable_mem_pattern = False
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        prov = ['DmlExecutionProvider', 'CPUExecutionProvider']
    s = time.perf_counter()
    try:
        sess = ort.InferenceSession(str(path), sess_options=so, providers=prov)
        k = Kokoro.from_session(sess, str(MODELS / 'voices-v1.0.bin'))
        k.create('नमस्ते', voice='hf_alpha', speed=1.0, lang='hi')
    except Exception as e:
        print('FAIL', name, dev, str(e)[:200]); continue
    print('LOAD+WARM', name, dev, sess.get_providers()[0], '%.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
    tot_a = tot_t = 0
    for t in texts:
        s = time.perf_counter()
        a, r = k.create(t, voice='hf_alpha', speed=1.0, lang='hi')
        el = time.perf_counter() - s
        tot_a += len(a) / r; tot_t += el
        print('  %s %s %.0f ms for %.2f s' % (name, dev, el * 1000, len(a) / r), flush=True)
    print('RTF', name, dev, '%.2f' % (tot_t / tot_a), flush=True)
    import subprocess
    print('VRAM', subprocess.run(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip())
    del k, sess
""",
    'ollama_lab': r"""
import json, time, urllib.request
from baba5.diag import LAB_PROMPT, LAB_SHOTS
def post(path, body, timeout=180):
    req = urllib.request.Request('http://127.0.0.1:11434' + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    return urllib.request.urlopen(req, timeout=timeout)
print('VERSION', json.load(urllib.request.urlopen('http://127.0.0.1:11434/api/version')))
qs = ['आप कौन हो?', 'मुझे एक छोटा सा जोक सुनाओ', 'आज मुझे पढ़ाई में मन नहीं लग रहा, क्या करूँ?', 'mera downloads folder kholo',
      'arijit singh ke gaane chalao', 'AGO project kya hota hai ek line me', 'email bhej do boss ko']
for model in ('qwen2.5:3b', 'qwen3:4b'):
    opts = {'temperature': 0.5, 'num_predict': 80, 'num_ctx': 2048}
    base = [{'role': 'system', 'content': LAB_PROMPT}]
    for u, a in LAB_SHOTS:
        base += [{'role': 'user', 'content': u}, {'role': 'assistant', 'content': a}]
    extra = {'think': False} if model.startswith('qwen3') else {}
    s = time.perf_counter()
    try:
        post('/api/chat', {'model': model, 'messages': base + [{'role': 'user', 'content': 'hi'}], 'stream': False,
                           'keep_alive': '5m', 'options': dict(opts, num_predict=1), **extra}).read()
    except Exception as e:
        print('FAIL', model, e); continue
    print('WARM', model, '%.0f ms' % ((time.perf_counter() - s) * 1000), flush=True)
    for q in qs:
        s = time.perf_counter(); first = None; text = ''
        with post('/api/chat', {'model': model, 'messages': base + [{'role': 'user', 'content': q}], 'stream': True,
                                'keep_alive': '5m', 'options': opts, **extra}) as r:
            for line in r:
                if not line.strip(): continue
                piece = json.loads(line).get('message', {}).get('content', '')
                if piece and first is None: first = time.perf_counter() - s
                text += piece
        print('  %s first-token %.0f ms total %.0f ms | %s => %r' % (model, (first or 0) * 1000, (time.perf_counter() - s) * 1000, q, text.strip()[:160]), flush=True)
    ps = json.load(urllib.request.urlopen('http://127.0.0.1:11434/api/ps', timeout=5))
    print('PS', [(m['name'], m.get('size_vram'), m.get('size')) for m in ps.get('models', [])])
    post('/api/generate', {'model': model, 'keep_alive': 0}).read()
""",
}

LIMITS = {'devices': 30, 'play_blocking': 20, 'play_simple': 20, 'mic': 20, 'ort': 30, 'kokoro': 240,
          'whisper_cpu': 300, 'whisper_cuda': 120, 'ollama': 300,
          'nvsmi': 20, 'tts_real': 300, 'stt_compare': 1500, 'whisper_gpu': 600, 'kokoro_lab': 600, 'ollama_lab': 600}


def run_child(name: str):
    log(f'--- {name} (limit {LIMITS[name]} s)')
    start = time.perf_counter()
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONFAULTHANDLER='1')
    code = 'import faulthandler, sys; faulthandler.dump_traceback_later(%d, exit=False, file=sys.stderr)\n' % (LIMITS[name] - 5)
    try:
        proc = subprocess.run([sys.executable, '-X', 'utf8', '-c', code + CHILD[name]], cwd=str(ROOT), env=env,
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=LIMITS[name])
        for line in (proc.stdout or '').splitlines():
            log('   ' + line)
        err = [l for l in (proc.stderr or '').splitlines() if l.strip() and 'symlink' not in l.lower() and 'warn' not in l.lower()]
        for line in err[-25:]:
            log('   ERR ' + line)
        log(f'   exit {proc.returncode} after {time.perf_counter() - start:.1f} s')
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode('utf-8', 'replace') if isinstance(exc.stdout, bytes) else (exc.stdout or '')
        err = exc.stderr.decode('utf-8', 'replace') if isinstance(exc.stderr, bytes) else (exc.stderr or '')
        for line in out.splitlines():
            log('   ' + line)
        for line in err.splitlines()[-40:]:
            log('   ERR ' + line)
        log(f'   HANG: killed after {LIMITS[name]} s')


def main():
    OUT.write_text('', encoding='utf-8')
    log(f'python {sys.version.split()[0]} {platform.platform()} exe {sys.executable}')
    names = sys.argv[1:] or ['ort', 'devices', 'play_simple', 'play_blocking', 'mic', 'kokoro', 'whisper_cpu',
                             'whisper_cuda', 'ollama']
    for name in names:
        run_child(name)
    log('DIAG DONE')


if __name__ == '__main__':
    main()
