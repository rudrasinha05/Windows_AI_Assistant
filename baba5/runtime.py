"""Builds the real components from settings (shared by the app and the self-test)."""
from __future__ import annotations
import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import CACHE, LOGS, MODELS


def setup_logging(console: bool = True) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(LOGS / 'baba.log', maxBytes=2_000_000, backupCount=3, encoding='utf-8')]
    if console and sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s', datefmt='%H:%M:%S', handlers=handlers,
                        force=True)
    for noisy in ('phonemizer', 'httpx', 'huggingface_hub', 'faster_whisper'):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def make_stt(cfg):
    from .stt import STT
    return STT(cfg['stt_model'], cfg['stt_device'], cfg['stt_language'], download_root=str(MODELS / 'whisper'))


def make_tts(cfg):
    from .tts import TTS
    model = MODELS / cfg['tts_model']
    if not model.is_file():  # e.g. only the small model was downloaded
        model = next((m for m in (MODELS / 'kokoro-v1.0.onnx', MODELS / 'kokoro-v1.0.fp16.onnx',
                                  MODELS / 'kokoro-v1.0.int8.onnx') if m.is_file()), model)
    return TTS(str(model), str(MODELS / cfg['tts_voices']), cfg['tts_voice'], cfg['tts_speed'],
               provider=cfg.get('tts_device', 'auto'), cache_dir=str(CACHE / 'voice'))


def make_local_brain(cfg):
    from .brain import Brain
    return Brain(cfg['ollama_url'], cfg['ollama_model'], cfg['ollama_keep_alive'])


def make_brain(cfg):
    """brain = 'claude' (smart, uses the Claude Code login on this laptop; local model as backup) or 'local'."""
    local = make_local_brain(cfg)
    if cfg.get('brain', 'claude') != 'claude':
        return local
    from pathlib import Path
    from .actions import known_folder
    from .claude_brain import ClaudeBrain, HybridBrain, find_claude
    from .config import HOME
    exe = find_claude()
    if not exe:
        logging.getLogger('baba').error('claude CLI not found: using the local model only')
        return HybridBrain(None, local)
    home = Path.home()
    dirs = [str(known_folder(n)) for n in ('Documents', 'Desktop', 'Downloads')] + \
           [str(home / d) for d in cfg.get('claude_read_dirs', [])]
    return HybridBrain(ClaudeBrain(HOME, cfg.get('claude_model', 'haiku'), exe, dirs), local)
