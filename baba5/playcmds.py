"""End-to-end test through the air: a second (male) voice speaks commands from the speaker while BABA,
running normally, listens with the real microphone. Proves mic -> speech detection -> hearing -> action.

python -m baba5.playcmds            (start BABA first: run_console.bat)
"""
from __future__ import annotations
import sys
import time

from .config import MODELS
from .tts import TTS
from .audio import Player

COMMANDS = [
    ('क्रोम खोलो।', 8),
    ('मेरा डाउनलोड्स फोल्डर खोलो।', 8),
    ('टाइम क्या हुआ है?', 8),
    ('नोटपैड खोलो।', 8),
    ('आप कौन हो?', 12),
    ('यूट्यूब पर केसरिया गाना चलाओ।', 14),
    ('गाना रोको।', 8),
    ('चुप हो जाओ।', 10),
    ('क्रोम खोलो।', 8),   # asleep: must be ignored
    ('बाबा उठ जाओ।', 8),
]


def main() -> int:
    voice = sys.argv[1] if len(sys.argv) > 1 else 'hm_omega'
    tts = TTS(str(MODELS / 'kokoro-v1.0.onnx'), str(MODELS / 'voices-v1.0.bin'), voice=voice, provider='cpu')
    player = Player()
    clips = [(text, wait, *tts.synth(text)[:2]) for text, wait in COMMANDS]  # prepare first: no gaps
    for text, wait, samples, rate in clips:
        print(time.strftime('%H:%M:%S'), 'SAY', text, flush=True)
        player.play(samples * 1.0, rate)
        time.sleep(wait)
    print('done')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
