"""Settings live in %USERPROFILE%\\BABA-Assistant (separate from the code folder)."""
from __future__ import annotations
import copy
import json
import os
from pathlib import Path

HOME = Path(os.environ.get('BABA5_HOME', str(Path.home() / 'BABA-Assistant')))
MODELS = HOME / 'models'
LOGS = Path(os.environ.get('BABA5_LOGS', str(HOME / 'logs')))
SETTINGS = HOME / 'settings.json'
CACHE = HOME / 'cache'

DEFAULTS = {
    'version': 7,
    'assistant_name': 'BABA',
    # words that wake BABA from sleep mode ("chup ho jao" puts it to sleep)
    'wake_words': ['baba', 'jarvis', 'बाबा', 'जार्विस', 'uth jao', 'उठ जाओ'],
    'microphone_device': None,
    'vad_threshold': 0.5,
    'min_speech_ms': 250,
    'end_silence_ms': 500,
    'max_utterance_s': 15,
    'stt_model': 'small',          # tiny / base / small / medium
    'stt_device': 'auto',          # auto -> NVIDIA GPU if its libraries are installed, else cpu
    'stt_language': 'hi',          # hi = Hindi/Hinglish (English words also understood)
    'brain': 'claude',             # claude = smart (Claude Code login on this laptop), local = Ollama only
    'claude_model': 'haiku',       # haiku = fast + light on your Claude limit; sonnet = smarter, slower
    'claude_read_dirs': ['Projects'],  # extra folders (inside your user folder) Claude may READ
    'ollama_url': 'http://127.0.0.1:11434',
    'ollama_model': 'qwen2.5:3b',
    'ollama_keep_alive': '30m',
    'tts_model': 'kokoro-v1.0.onnx',   # full model: on this laptop's CPU 2x faster than the int8 one
    'tts_device': 'auto',              # auto -> NVIDIA GPU if available, else cpu
    'tts_voices': 'voices-v1.0.bin',
    'tts_voice': 'hf_alpha',       # Hindi female
    'tts_speed': 1.0,
    'speak_replies': True,
}


# keys whose defaults changed after the laptop measurements (old saved values are replaced once)
TUNED = {'tts_model', 'stt_device', 'stt_model'}


def load(path: Path = SETTINGS) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if path.is_file():
        try:
            saved = json.loads(path.read_text(encoding='utf-8'))
        except ValueError:
            saved = {}
        old = saved.get('version', 0) < DEFAULTS['version']
        for key in DEFAULTS:
            if key in saved and key != 'version':
                if old and key in TUNED:
                    continue  # values measured for V6 win over older saved defaults
                cfg[key] = saved[key]
    return cfg


def save(cfg: dict, path: Path = SETTINGS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({k: cfg[k] for k in DEFAULTS}, indent=2, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, path)
