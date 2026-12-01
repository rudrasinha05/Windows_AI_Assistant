"""Full end-to-end run of the REAL assistant (real models, real Windows actions, real speaker output),
with the microphone replaced by recorded commands spoken by a second (male) voice, streamed in real time.
Proves: speech detection -> hearing -> understanding -> action -> spoken reply, with timings.

python -m baba5.e2e  ->  writes e2e_logs/result.txt next to the code
"""
from __future__ import annotations
import logging
import os
import queue
import threading
import time
from pathlib import Path

import numpy as np

from . import runtime
from .config import MODELS, load

OUT = Path(__file__).resolve().parent.parent / 'e2e_logs' / 'result.txt'
COMMANDS = [
    'क्रोम खोलो।',
    'टाइम क्या हुआ है?',
    'आप कौन हो?',
    'मुझे एक छोटा सा जोक सुनाओ।',
    'मेरा नाम रुद्र है, ये याद रखना।',
    'मेरा नाम क्या है?',
    'बेंगलुरु में आज मौसम कैसा है?',
    'पाइथन में लिस्ट और टपल में क्या फ़र्क है?',
    'मुझे आज पढ़ाई में मन नहीं लग रहा, क्या करूँ?',
    'व्हाट्सएप पर मम्मी को मैसेज भेज दो।',
    'यूट्यूब पर केसरिया गाना चलाओ।',
    'गाना रोको।',
    'चुप हो जाओ।',
    'बाबा उठ जाओ।',
]


class FeedMic:
    """Behaves like audio.Microphone, but plays recorded 16 kHz speech into the queue in real time."""
    def __init__(self):
        self.queue: queue.Queue = queue.Queue(maxsize=400)
        self.muted = threading.Event()
        self.clips: queue.Queue = queue.Queue()
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._pump, daemon=True).start()

    def stop(self):
        self._stop.set()

    def drain(self):
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break

    def _pump(self):
        rng = np.random.default_rng(1)
        current = np.zeros(0, np.int16)
        while not self._stop.is_set():
            if not len(current) and not self.clips.empty():
                current = self.clips.get()
            if len(current):
                frame, current = current[:512], current[512:]
                frame = np.pad(frame, (0, 512 - len(frame)))
            else:
                frame = (rng.standard_normal(512) * 30).astype(np.int16)  # quiet room noise
            if not self.muted.is_set():
                try:
                    self.queue.put_nowait(frame)
                except queue.Full:
                    pass
            time.sleep(0.032)


def to16k(samples, rate):
    idx = np.arange(0, len(samples), rate / 16000)
    return (np.interp(idx, np.arange(len(samples)), samples) * 32767 * 0.8).clip(-32768, 32767).astype(np.int16)


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = OUT.open('w', encoding='utf-8')

    def say(msg):
        line = f'{time.strftime("%H:%M:%S")} {msg}'
        print(line, flush=True)
        out.write(line + '\n'); out.flush()

    runtime.setup_logging(console=False)
    cfg = load()
    from .__main__ import build
    from .tts import TTS
    t = time.perf_counter()
    assistant, _mic, segmenter = build(cfg, lambda s: None)
    say(f'BABA ready in {time.perf_counter() - t:.1f} s')
    voice2 = TTS(str(MODELS / 'kokoro-v1.0.onnx'), str(MODELS / 'voices-v1.0.bin'), voice='hm_omega', provider='cpu')
    clips = [(text, to16k(*voice2.synth(text)[:2])) for text in COMMANDS]
    mic = FeedMic()
    assistant.speaker.mic = mic
    stop = threading.Event()
    turns = []
    original = assistant.handle_audio

    def spy(pcm, speech_end=None):
        turn = original(pcm, speech_end)
        turns.append(turn)
        return turn
    assistant.handle_audio = spy
    worker = threading.Thread(target=assistant.listen_forever, args=(mic, segmenter, stop), daemon=True)
    worker.start()
    time.sleep(1)
    for text, pcm in clips:
        while assistant.speaker.busy:
            time.sleep(0.05)
        time.sleep(1.0)
        before = len(turns)
        assistant.speaker.first_sound_at = None
        mic.clips.put(pcm)
        said_end = time.perf_counter() + len(pcm) / 16000
        deadline = time.time() + 45
        while time.time() < deadline and len(turns) == before:
            time.sleep(0.05)
        time.sleep(0.2)
        while assistant.speaker.busy and assistant.speaker.first_sound_at is None and time.time() < deadline:
            time.sleep(0.02)
        if len(turns) == before:
            say(f'SAID {text!r} -> nothing heard (timeout)')
            continue
        turn = turns[-1]
        first = assistant.speaker.first_sound_at
        lat = f'{(first - said_end) * 1000:.0f} ms' if first else 'no sound'
        say(f'SAID {text!r} -> HEARD {turn.get("heard")!r} | {turn["route"]} {turn.get("brain", "")} | stt {turn.get("stt_ms")} ms | '
            f'decided {turn.get("decided_ms")} ms after speech end | first sound after speech end: {lat} | '
            f'reply {turn.get("reply", "")!r}')
        time.sleep(2.5)
    while assistant.speaker.busy:
        time.sleep(0.05)
    stop.set()
    say('E2E DONE')
    os._exit(0)


if __name__ == '__main__':
    raise SystemExit(main())
