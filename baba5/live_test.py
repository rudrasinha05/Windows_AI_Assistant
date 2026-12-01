"""Real end-to-end test of BABA Live on this laptop: a second voice "speaks" commands (fed in place of the
microphone, in real time), BABA answers through the speakers for real, real actions and real Hermes.
Writes e2e_logs/live_result.txt and BABA's answers as e2e_logs/live_answers.wav.

python -m baba5.live_test
"""
from __future__ import annotations
import asyncio
import threading
import time
import wave
from pathlib import Path

import numpy as np

from .config import MODELS
from .live import IN_RATE, OUT_RATE, LiveBaba, Player, read_key

OUT_DIR = Path(__file__).resolve().parent.parent / 'e2e_logs'
# (text, how to wait afterwards): 'answer' = until she finished; ('barge', s) = interrupt after s seconds of her audio
SCRIPT = [
    ('नमस्ते बाबा, कैसी हो?', 'answer'),
    ('नोटपैड खोलो।', 'answer'),
    ('आज दिल्ली में मौसम कैसा है?', 'hermes'),
    ('मुझे एक लंबी सी मज़ेदार कहानी सुनाओ।', ('barge', 2.0)),
    ('रुको रुको, बस। एक लाइन में बताओ, पाइथन क्या है?', 'answer'),
    ('मेरे डाउनलोड्स फोल्डर में कितनी पीडीएफ फाइलें हैं?', 'answer'),
    ('तब तक बताओ, आज कौन सा दिन है?', 'answer'),
    ('मेरा पसंदीदा रंग नीला है, याद रखना।', 'answer'),
]


class FeedMic:
    def __init__(self):
        self.clips: list = []
        self._stop = threading.Event()
        self.busy = threading.Event()

    def start(self, loop, frames):
        self._stop.clear()
        threading.Thread(target=self._pump, args=(loop, frames), daemon=True).start()

    def stop(self):
        self._stop.set()

    def say(self, pcm: np.ndarray):
        self.busy.set()
        self.clips.append(pcm)

    def _pump(self, loop, frames):
        rng = np.random.default_rng(3)
        cur = np.zeros(0, np.int16)
        nxt = time.perf_counter()
        while not self._stop.is_set():
            if not len(cur) and self.clips:
                cur = self.clips.pop(0)
            if len(cur):
                f, cur = cur[:512], cur[512:]
                f = np.pad(f, (0, 512 - len(f)))
                if not len(cur):
                    self.said_end = time.monotonic()
                    self.busy.clear()
            else:
                f = (rng.standard_normal(512) * 40).astype(np.int16)
            loop.call_soon_threadsafe(lambda x=f: frames.full() or frames.put_nowait(x))
            nxt += 0.032
            time.sleep(max(0, nxt - time.perf_counter()))


class TeePlayer(Player):
    """Plays for real and keeps a copy of everything she said."""
    def __init__(self):
        super().__init__()
        self.recording = bytearray()

    def add(self, pcm: bytes):
        self.recording += pcm
        super().add(pcm)


def to16k(samples, rate):
    idx = np.arange(0, len(samples), rate / IN_RATE)
    return (np.interp(idx, np.arange(len(samples)), samples) * 32767 * 0.8).clip(-32768, 32767).astype(np.int16)


async def run_script(baba: LiveBaba, mic: FeedMic, clips, say):
    async def wait_quiet(max_s=40):
        end = time.monotonic() + max_s
        await asyncio.sleep(1.0)
        while time.monotonic() < end:
            if not baba._player_override.speaking and time.monotonic() - baba._player_override.last_sound > 1.2:
                return
            await asyncio.sleep(0.1)

    while not any(e['kind'] == 'connected' for e in baba.events):
        await asyncio.sleep(0.2)
    await asyncio.sleep(1.5)
    for (text, mode), pcm in zip(SCRIPT, clips):
        n0 = len(baba.events)
        mic.say(pcm)
        while mic.busy.is_set():
            await asyncio.sleep(0.02)
        said_end = time.monotonic()
        if isinstance(mode, tuple):  # interrupt her after some seconds of speaking
            t_end = time.monotonic() + 25
            while time.monotonic() < t_end and not baba._player_override.speaking:
                await asyncio.sleep(0.05)
            await asyncio.sleep(mode[1])
            say(f'SAID {text!r} -> (interrupting after {mode[1]} s of her answer)')
            continue
        await wait_quiet(60 if mode == 'hermes' else 40)
        if mode == 'hermes':  # wait for the Hermes result to be spoken
            t_end = time.monotonic() + 600
            while time.monotonic() < t_end and not any(e['kind'] == 'tool_result'
                                                        and e['name'] in ('hermes_task', 'web_lookup')
                                                        for e in baba.events[n0:]):
                await asyncio.sleep(0.5)
            await wait_quiet(40)
        await asyncio.sleep(0.5)
        new = baba.events[n0:]
        first_audio = next((e['ms'] for e in new if e['kind'] == 'latency'), None)
        user = ' | '.join(e['text'] for e in new if e['kind'] == 'user')
        bot = ' | '.join(e['text'] for e in new if e['kind'] == 'baba')
        tools = ', '.join(f"{e['name']}{e.get('args', '')}" for e in new if e['kind'] == 'tool')
        results = ', '.join(f"{e['name']}={e['result'][:150]}" for e in new if e['kind'] == 'tool_result')
        inter = any(e['kind'] == 'interrupted' for e in new)
        say(f'SAID {text!r}\n    heard: {user!r}\n    BABA: {bot!r}\n    first sound after you stopped: '
            f'{first_audio} ms | tools: {tools or "-"} | results: {results or "-"}'
            + (' | INTERRUPTED (barge-in worked)' if inter else ''))
    baba.stop_event.set()


SHORT = [
    ('मेरे डाउनलोड्स फोल्डर में कितनी पीडीएफ फाइलें हैं?', 'hermes'),
    ('ठीक है, थैंक यू बाबा।', 'answer'),
]


def main() -> int:
    import sys
    global SCRIPT
    if '--hermes' in sys.argv:
        SCRIPT = SHORT
    from . import runtime
    from .tts import TTS
    runtime.setup_logging(console=False)
    OUT_DIR.mkdir(exist_ok=True)
    out = (OUT_DIR / 'live_result.txt').open('w', encoding='utf-8')

    def say(msg):
        line = f'{time.strftime("%H:%M:%S")} {msg}'
        print(line, flush=True)
        out.write(line + '\n')
        out.flush()

    key = read_key()
    if not key:
        say('NO KEY')
        return 1
    voice2 = TTS(str(MODELS / 'kokoro-v1.0.onnx'), str(MODELS / 'voices-v1.0.bin'), voice='hm_omega', provider='cpu')
    clips = [to16k(*voice2.synth(t)[:2]) for t, _ in SCRIPT]
    say(f'{len(clips)} test sentences ready')
    mic, player = FeedMic(), TeePlayer()
    baba = LiveBaba(key, mic=mic, player=player, echo_guard=False)

    async def go():
        runner = asyncio.create_task(baba.run())
        try:
            await asyncio.wait_for(run_script(baba, mic, clips, say), timeout=1200)
        finally:
            baba.stop_event.set()
            runner.cancel()
    try:
        asyncio.run(go())
    except Exception as exc:  # noqa: BLE001
        say(f'ERROR {exc!r}')
    for e in baba.events:
        if e['kind'] == 'error':
            say(f'connection error: {e["error"]}')
    with wave.open(str(OUT_DIR / 'live_answers.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(OUT_RATE)
        w.writeframes(bytes(player.recording))
    player.close()
    say('LIVE TEST DONE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
