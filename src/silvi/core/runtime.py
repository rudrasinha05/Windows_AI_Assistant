"""Shared runtime builders and logging setup for SILVI."""
from __future__ import annotations
import logging
from logging.handlers import RotatingFileHandler
import sys

from .config import CACHE, LOGS, MODELS
from ..security.secrets import redact_secrets


class _RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        return True


def setup_logging(console: bool = True) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(LOGS / "silvi.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.addFilter(_RedactingFilter())
    handlers: list[logging.Handler] = [file_handler]
    if console and sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
        sh = logging.StreamHandler(sys.stdout)
        sh.addFilter(_RedactingFilter())
        handlers.append(sh)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )
    for noisy in ("phonemizer", "httpx", "huggingface_hub", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def make_stt(cfg: dict):
    from silvi.voice.providers.stt_whisper import STT
    return STT(cfg["stt_model"], cfg["stt_device"], cfg["stt_language"], download_root=str(MODELS / "whisper"))


def make_tts(cfg: dict):
    from silvi.voice.providers.tts_kokoro import TTS
    model = MODELS / cfg["tts_model"]
    if not model.is_file():
        model = next(
            (m for m in (MODELS / "kokoro-v1.0.onnx", MODELS / "kokoro-v1.0.fp16.onnx", MODELS / "kokoro-v1.0.int8.onnx") if m.is_file()),
            model,
        )
    return TTS(
        str(model),
        str(MODELS / cfg["tts_voices"]),
        cfg["tts_voice"],
        cfg["tts_speed"],
        provider=cfg.get("tts_device", "auto"),
        cache_dir=str(CACHE / "voice"),
    )


def make_local_brain(cfg: dict):
    from silvi.agents.ollama_brain import Brain
    return Brain(cfg["ollama_url"], cfg["ollama_model"], cfg["ollama_keep_alive"])
