"""Self-test without a microphone: BABA speaks a Hindi command, then listens to her own recording.

python -m baba5.selftest              voice + hearing + command + AI, with timings
python -m baba5.selftest --speak      also plays the voice on the speakers
python -m baba5.selftest --actions    also really runs a few safe Windows actions
"""
from __future__ import annotations
import argparse
import time
import wave

import numpy as np

from .config import LOGS, load
from . import runtime

RESULTS: list[tuple[bool, str, str]] = []


def step(ok: bool, name: str, detail: str = ''):
    RESULTS.append((ok, name, detail))
    print(f'{"[OK]" if ok else "[!!]"} {name}  {detail}', flush=True)


def to16k(samples: np.ndarray, rate: int) -> np.ndarray:
    idx = np.arange(0, len(samples), rate / 16000)
    return (np.interp(idx, np.arange(len(samples)), samples) * 32767).clip(-32768, 32767).astype(np.int16)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--speak', action='store_true')
    ap.add_argument('--actions', action='store_true')
    a = ap.parse_args()
    runtime.setup_logging(console=False)
    cfg = load()
    LOGS.mkdir(parents=True, exist_ok=True)
    import faulthandler
    import sys
    # if anything hangs, show where (instead of a silent frozen window)
    faulthandler.dump_traceback_later(90, repeat=True, file=sys.stderr)
    print('BABA V5 self-test\n')
    # 1. voice
    try:
        t = time.perf_counter()
        tts = runtime.make_tts(cfg)
        step(True, 'Voice model loaded', f'{tts.provider}, {(time.perf_counter() - t) * 1000:.0f} ms')
        samples, rate, ms = tts.synth('क्रोम खोलो।')
        step(len(samples) > rate * 0.3, 'Voice speaks a short sentence', f'{ms:.0f} ms to make {len(samples) / rate:.1f} s of audio')
        greet, grate, gms = tts.synth('नमस्ते, मैं बाबा हूँ। बताइए, आज क्या करना है?')
        step(True, 'Voice speaks a greeting', f'{gms:.0f} ms')
        with wave.open(str(LOGS / 'selftest_voice.wav'), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(grate)
            w.writeframes((greet * 32767).clip(-32768, 32767).astype(np.int16).tobytes())
        if a.speak:
            from .audio import Player
            Player().play(greet, grate)
    except Exception as exc:  # noqa: BLE001
        step(False, 'Voice', str(exc)[:200])
        samples = None
    # 2. hearing (on her own recording)
    pcm = None
    try:
        t = time.perf_counter()
        stt = runtime.make_stt(cfg)
        step(True, 'Hearing model loaded', f'{stt.device}/{stt.compute}, {(time.perf_counter() - t) * 1000:.0f} ms'
             + (f'  (GPU not used: {stt.load_errors[0][:90]})' if stt.load_errors else ''))
        if samples is not None:
            pcm = to16k(samples, rate)
            text, ms = stt.transcribe(pcm)
            step(bool(text), 'Hears the sentence', f'{text!r} in {ms:.0f} ms')
            from .intents import match
            intent = match(text)
            step(bool(intent and intent.action == 'open_app' and intent.arg == 'chrome'), 'Understands the command',
                 f'{intent.action}:{intent.arg}' if intent else 'no command found')
    except Exception as exc:  # noqa: BLE001
        step(False, 'Hearing', str(exc)[:200])
    # 3. speech detection
    if pcm is not None:
        try:
            from .audio import VAD, Segmenter
            seg = Segmenter(VAD(), cfg['vad_threshold'], cfg['min_speech_ms'], cfg['end_silence_ms'])
            stream = np.concatenate([np.zeros(8000, np.int16), pcm, np.zeros(24000, np.int16)])
            found = [u for i in range(0, len(stream), 512) for u in seg.feed(stream[i:i + 512])]
            step(len(found) == 1, 'Detects when speech starts and ends', f'{len(found)} utterance(s)')
        except Exception as exc:  # noqa: BLE001
            step(False, 'Speech detection', str(exc)[:200])
    # 4. AI
    try:
        brain = runtime.make_brain(cfg)
        step(True, 'AI model loaded (Ollama)', f'{cfg["ollama_model"]}, {brain.warm():.0f} ms')
        sentences: list[str] = []
        result = brain.reply('आप कौन हो?', sentences.append)
        from .tts import devanagari_ratio
        step(bool(result['text']), 'AI answers', f'first sentence {result["first_sentence_ms"] or 0:.0f} ms: {result["text"][:80]!r}')
        step(devanagari_ratio(result['text']) >= 0.5, 'AI answers in Devanagari (for the Hindi voice)',
             f'{devanagari_ratio(result["text"]) * 100:.0f}% Devanagari')
    except Exception as exc:  # noqa: BLE001
        step(False, 'AI (Ollama)', f'{str(exc)[:160]}  -> is Ollama running? is {cfg["ollama_model"]} pulled?')
    # 5. real actions (optional)
    if a.actions:
        from .actions import run
        for action, arg in (('time', ''), ('open_app', 'notepad'), ('open_folder', 'Downloads'), ('open_site', 'youtube')):
            ok, reply = run(action, arg, 'ok')
            step(ok, f'Action {action} {arg}', reply)
            time.sleep(1.5)
    bad = [r for r in RESULTS if not r[0]]
    print('\n' + ('SAB THEEK: ' if not bad else f'{len(bad)} PROBLEM(S): ') + ', '.join(r[1] for r in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
