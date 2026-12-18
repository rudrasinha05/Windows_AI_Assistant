"""Centralized configuration for SILVI — My Windows AI Assistant."""
from __future__ import annotations
import copy
import json
import os
from pathlib import Path

LEGACY_HOME = Path.home() / "BABA-Assistant"
HOME = Path(os.environ.get("SILVI_HOME", str(Path.home() / "SILVI-Assistant")))
MODELS = Path(os.environ.get("SILVI_MODELS", str(LEGACY_HOME / "models" if (LEGACY_HOME / "models").is_dir() else HOME / "models")))
LOGS = Path(os.environ.get("SILVI_LOGS", str(HOME / "logs")))
SETTINGS = HOME / "settings.json"
DESKTOP_SETTINGS = HOME / "desktop_settings.json"
CACHE = HOME / "cache"
DB_PATH = HOME / "silvi.db"

GRAPHICS_PROFILES = ("ECO", "BALANCED", "CINEMATIC")
UI_MODES = ("AMBIENT_HUD", "AI_FOCUS", "COMMAND_CENTER")

DEFAULTS = {
    "version": 8,
    "assistant_name": "SILVI",
    "wake_words": ["silvi", "सिल्वी", "hey silvi", "ok silvi", "uth jao", "उठ जाओ"],
    "custom_wake_phrases": [],
    "always_listening": True,
    "push_to_talk_hotkey": "Ctrl+Alt+Space",
    "mute_hotkey": "Ctrl+Alt+M",
    "microphone_device": None,
    "speaker_device": None,
    "vad_threshold": 0.5,
    "min_speech_ms": 250,
    "end_silence_ms": 500,
    "max_utterance_s": 15,
    "headphones": False,
    "stt_model": "small",
    "stt_device": "auto",
    "stt_language": "hi",
    "voice_provider": "gemini_live",
    "voice_name": "Aoede",
    "brain": "gemini",
    "claude_model": "haiku",
    "claude_read_dirs": ["Projects"],
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen2.5:3b",
    "ollama_keep_alive": "30m",
    "tts_model": "kokoro-v1.0.onnx",
    "tts_device": "auto",
    "tts_voices": "voices-v1.0.bin",
    "tts_voice": "hf_alpha",
    "tts_speed": 1.0,
    "speak_replies": True,
    "hud_mode": "always",
    "hud_autohide_s": 4.0,
    "graphics_profile": "BALANCED",
    "ui_mode": "AMBIENT_HUD",
    "reduced_motion": False,
    "theme_accent": "#35D7FF",
    "text_scale": 1.0,
    "language": "hinglish",
    "ago_enabled": False,
    "quiet_hours_enabled": False,
    "quiet_hours_start": "23:00",
    "quiet_hours_end": "07:00",
    "dnd_mode": False,
    "startup_with_windows": False,
}


def load(path: Path = SETTINGS) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if path.is_file():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            saved = {}
        for key in DEFAULTS:
            if key in saved and key != "version":
                cfg[key] = saved[key]
    if cfg.get("graphics_profile") not in GRAPHICS_PROFILES:
        cfg["graphics_profile"] = "BALANCED"
    if cfg.get("ui_mode") not in UI_MODES:
        cfg["ui_mode"] = "AMBIENT_HUD"
    return cfg


def save(cfg: dict, path: Path = SETTINGS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    payload = {k: cfg.get(k, DEFAULTS[k]) for k in DEFAULTS}
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
