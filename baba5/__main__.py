"""Start BABA. python -m baba5            (tray icon, runs in background)
                 python -m baba5 --console  (shows live what she heard and how fast she answered)"""
from __future__ import annotations
import argparse
import logging
import threading

from .config import LOGS, load
from . import runtime

log = logging.getLogger('baba')
COLORS = {'starting': (120, 120, 120), 'listening': (14, 168, 134), 'thinking': (230, 160, 20),
          'speaking': (60, 120, 230), 'sleeping': (90, 90, 120), 'error': (200, 40, 40)}


def icon_image(state: str):
    from PIL import Image, ImageDraw
    img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=COLORS.get(state, COLORS['starting']) + (255,))
    draw.text((24, 20), 'B', fill=(255, 255, 255, 255))
    return img


GREETING = 'नमस्ते! मैं बाबा हूँ, सुन रही हूँ।'


def prepare_phrases(tts):
    """Voice every fixed reply once (kept on disk): afterwards command replies play instantly."""
    from .assistant import LOOKING, SORRY_BRAIN, THINKING, WAKE_REPLY
    from .intents import fixed_replies
    try:
        made = tts.prepare([GREETING, WAKE_REPLY, SORRY_BRAIN, THINKING, LOOKING, 'ठीक है, हो गया।', *fixed_replies()])
        log.info('fixed replies ready (%d new)', made)
    except Exception as exc:  # noqa: BLE001
        log.error('preparing replies failed: %s', exc)


def _warm(brain):
    try:
        log.info('AI ready in %.0f ms', brain.warm())
    except Exception as exc:  # noqa: BLE001
        log.error('AI not reachable yet: %s', exc)


def build(cfg, on_state):
    from .assistant import Assistant, Speaker
    from .audio import Microphone, Player, Segmenter, VAD
    log.info('loading voice, hearing and AI models ...')
    tts = runtime.make_tts(cfg)
    log.info('voice on %s', tts.provider)
    stt = runtime.make_stt(cfg)
    log.info('hearing on %s/%s %s', stt.device, stt.compute, ' '.join(stt.load_errors))
    brain = runtime.make_brain(cfg)
    threading.Thread(target=_warm, args=(brain,), name='baba-warm', daemon=True).start()
    tts.prepare([GREETING])
    threading.Thread(target=prepare_phrases, args=(tts,), name='baba-phrases', daemon=True).start()
    mic = Microphone(cfg.get('microphone_device'))
    speaker = Speaker(tts, Player(), mic, on_state)
    assistant = Assistant(cfg, stt, speaker, brain, on_state=on_state)
    segmenter = Segmenter(VAD(), cfg['vad_threshold'], cfg['min_speech_ms'], cfg['end_silence_ms'], cfg['max_utterance_s'])
    return assistant, mic, segmenter


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--console', action='store_true')
    args = ap.parse_args()
    runtime.setup_logging(console=args.console)
    cfg = load()
    stop = threading.Event()
    state = {'value': 'starting'}
    icon_ref = {}

    def on_state(new: str):
        state['value'] = new
        icon = icon_ref.get('icon')
        if icon is not None:
            icon.icon = icon_image(new)
            icon.title = f'BABA: {new}'

    try:
        assistant, mic, segmenter = build(cfg, on_state)
    except Exception as exc:  # noqa: BLE001
        log.exception('startup failed')
        _message(f'BABA start nahi hui: {str(exc)[:300]}\nLog: {LOGS / "baba.log"}')
        return 1

    def toggle_sleep():
        assistant.sleeping = not assistant.sleeping
        assistant.speaker.stop()
        on_state('sleeping' if assistant.sleeping else 'listening')
        if not assistant.sleeping:
            assistant.speaker.say('जी, बोलिए।')

    from . import hotkeys
    hotkeys.start({'B': toggle_sleep, 'S': assistant.speaker.stop})
    worker = threading.Thread(target=assistant.listen_forever, args=(mic, segmenter, stop), name='baba-listen', daemon=True)
    worker.start()
    assistant.speaker.say(GREETING)
    if args.console:
        print('\nBABA sun rahi hai. Bolo. (Ctrl+Alt+B = sula/jagao, Ctrl+Alt+S = chup, Ctrl+C = band)\n', flush=True)
        try:
            while worker.is_alive():
                worker.join(0.5)
        except KeyboardInterrupt:
            pass
        stop.set()
        return 0
    try:
        import pystray
    except ImportError:
        worker.join()
        return 0
    icon = pystray.Icon('baba5', icon_image(state['value']), 'BABA', menu=pystray.Menu(
        pystray.MenuItem(lambda item: 'Jagao (Ctrl+Alt+B)' if assistant.sleeping else 'Sula do (Ctrl+Alt+B)',
                         lambda: toggle_sleep(), default=True),
        pystray.MenuItem('Chup karao (Ctrl+Alt+S)', lambda: assistant.speaker.stop()),
        pystray.MenuItem('Log kholo', lambda: _open(LOGS / 'baba.log')),
        pystray.MenuItem('Band karo', lambda: (stop.set(), icon.stop()))))
    icon_ref['icon'] = icon
    icon.run()
    stop.set()
    return 0


def _open(path):
    import os
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def _message(text: str):
    import os
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, 'BABA', 0x10)
            return
        except Exception:  # noqa: BLE001
            pass
    print(text)


if __name__ == '__main__':
    raise SystemExit(main())
