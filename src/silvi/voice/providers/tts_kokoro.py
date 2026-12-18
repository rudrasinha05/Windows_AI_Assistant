"""Sweet Hindi female voice (Kokoro 'hf_alpha'). Devanagari text gets proper Hindi pronunciation.

Runs on the NVIDIA graphics card when its libraries are installed, otherwise on the CPU.
Fixed command replies are voiced once and kept on disk, so they play instantly.
"""
from __future__ import annotations
import hashlib
import os
import re
import threading
import time
from pathlib import Path

import numpy as np


def devanagari_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum('ऀ' <= c <= 'ॿ' for c in letters) / len(letters)


def split_sentences(text: str, min_len: int = 12) -> list[str]:
    """Short pieces so speaking can start fast; tiny fragments are merged."""
    parts = [p.strip() for p in re.split(r'(?<=[।.!?\n])\s+', text.strip()) if p.strip()]
    out: list[str] = []
    for part in parts:
        if out and len(out[-1]) < min_len:
            out[-1] = out[-1] + ' ' + part
        else:
            out.append(part)
    return out


def make_session(model_path: str, provider: str = 'auto'):
    """provider: auto | cuda | cpu. Returns (session, name of the provider really used).

    Measured on the GTX 1650 laptop: DirectML cannot run Kokoro (ConvTranspose error), so the GPU path is CUDA.
    """
    from silvi.voice.providers.stt_whisper import cuda_ready
    gpu_ok = False
    if provider in ('auto', 'cuda'):
        gpu_ok, _why = cuda_ready()          # also puts the pip NVIDIA DLL folders on the search path
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.log_severity_level = 3
    if gpu_ok and 'CUDAExecutionProvider' in ort.get_available_providers():
        try:
            ort.preload_dlls()
        except Exception:  # noqa: BLE001 - older onnxruntime
            pass
        providers = [('CUDAExecutionProvider', {'cudnn_conv_algo_search': 'HEURISTIC'}), 'CPUExecutionProvider']
    else:
        so.intra_op_num_threads = min(8, os.cpu_count() or 4)
        providers = ['CPUExecutionProvider']
    try:
        sess = ort.InferenceSession(model_path, sess_options=so, providers=providers)
    except Exception:  # noqa: BLE001 - GPU session failed: CPU still works
        so = ort.SessionOptions()
        so.log_severity_level = 3
        sess = ort.InferenceSession(model_path, sess_options=so, providers=['CPUExecutionProvider'])
    return sess, sess.get_providers()[0]


def fast_phonemizer(vocab: dict):
    """kokoro-onnx calls phonemizer.phonemize() for every sentence, which builds a new espeak backend each
    time (on Windows it even copies the espeak DLL): ~0.8 s wasted per sentence on the laptop.
    One backend per language, created once, does the same job in a few milliseconds."""
    from phonemizer.backend import EspeakBackend
    backends: dict[str, EspeakBackend] = {}
    lock = threading.Lock()

    def phonemize(text: str, lang: str = 'en-us', norm: bool = True) -> str:
        with lock:
            backend = backends.get(lang)
            if backend is None:
                backend = backends[lang] = EspeakBackend(lang, preserve_punctuation=True, with_stress=True,
                                                         language_switch='keep-flags', words_mismatch='ignore')
            phonemes = backend.phonemize([text.strip() if norm else text], strip=False, njobs=1)[0]
        return ''.join(p for p in phonemes if p in vocab).strip()
    return phonemize


class TTS:
    def __init__(self, model_path: str, voices_path: str, voice: str = 'hf_alpha', speed: float = 1.0,
                 provider: str = 'auto', cache_dir: str | None = None):
        from kokoro_onnx import Kokoro
        sess, self.provider = make_session(model_path, provider)
        self.kokoro = Kokoro.from_session(sess, voices_path)
        try:
            self.kokoro.tokenizer.phonemize = fast_phonemizer(self.kokoro.tokenizer.vocab)
        except Exception:  # noqa: BLE001 - keep kokoro's own (slower) way
            pass
        self.voice = voice
        self.speed = speed
        self._lock = threading.Lock()          # one synthesis at a time (GPU memory)
        self._memory: dict[str, tuple[np.ndarray, int]] = {}
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._key_base = f'{Path(model_path).name}|{voice}|{speed}|'
        self.kokoro.create('नमस्ते', voice=voice, speed=speed, lang='hi')  # warm-up (first run is slow)

    def _file(self, text: str) -> Path | None:
        if not self.cache_dir:
            return None
        digest = hashlib.sha1((self._key_base + text).encode('utf-8')).hexdigest()[:20]
        return self.cache_dir / f'{digest}.npy'

    def cached(self, text: str) -> tuple[np.ndarray, int] | None:
        if text in self._memory:
            return self._memory[text]
        f = self._file(text)
        if f is not None and f.is_file():
            try:
                self._memory[text] = (np.load(f), 24000)
                return self._memory[text]
            except (OSError, ValueError):
                pass
        return None

    def synth(self, text: str, keep: bool = False) -> tuple[np.ndarray, int, float]:
        """Returns (samples, sample_rate, milliseconds). keep=True stores it for instant reuse."""
        start = time.perf_counter()
        hit = self.cached(text)
        if hit is not None:
            return hit[0], hit[1], (time.perf_counter() - start) * 1000
        lang = 'hi' if devanagari_ratio(text) >= 0.3 else 'en-us'
        with self._lock:
            samples, rate = self.kokoro.create(text, voice=self.voice, speed=self.speed, lang=lang)
        samples = np.asarray(samples, dtype=np.float32)
        if keep:
            self._memory[text] = (samples, int(rate))
            f = self._file(text)
            if f is not None:
                try:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    np.save(f, samples)
                except OSError:
                    pass
        return samples, int(rate), (time.perf_counter() - start) * 1000

    def prepare(self, phrases: list[str]) -> int:
        """Voice the fixed phrases in advance (saved on disk, so only the first start takes time)."""
        made = 0
        for text in phrases:
            if self.cached(text) is None:
                self.synth(text, keep=True)
                made += 1
        return made
