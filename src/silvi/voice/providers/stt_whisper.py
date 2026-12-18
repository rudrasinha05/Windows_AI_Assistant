"""Speech-to-text with faster-whisper. Uses the NVIDIA GPU when its libraries are installed, else the CPU.

Lessons from the laptop test:
- A prompt listing commands made Whisper "hear" those commands in silence ("बढ़ाओ बढ़ाओ बढ़ाओ ..."),
  which could have changed the volume on its own. No prompt now; repeated-word junk is thrown away.
- Trying CUDA without its DLLs and falling back in the same process is fragile, so CUDA is only tried
  when cuBLAS and cuDNN are actually present.
"""
from __future__ import annotations
import ctypes
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

# Classic Whisper hallucinations on noise/silence.
JUNK = {'', 'thank you', 'thanks for watching', 'subscribe', 'you', 'bye', 'धन्यवाद', 'शुक्रिया',
        'सब्सक्राइब करें', 'सबस्क्राइब', 'thank you for watching', '.', 'हम्म', 'hmm', 'okay', 'ok',
        'like and subscribe', 'please subscribe', 'चैनल को सब्सक्राइब करें'}
MAX_TOKENS = 150  # Hindi costs ~2 tokens per letter (~6 s of speech); also caps hallucination loops


def cuda_dirs() -> list[Path]:
    """pip's nvidia-cublas-cu12 / nvidia-cudnn-cu12 keep their DLLs in site-packages/nvidia/*/bin."""
    found = []
    for base in sys.path:
        root = Path(base) / 'nvidia'
        if root.is_dir():
            found += [d for d in root.glob('*/bin') if d.is_dir()]
    return found


def cuda_ready() -> tuple[bool, str]:
    """True only if the NVIDIA libraries Whisper needs can really be loaded."""
    if os.name != 'nt':
        return False, 'not windows'
    for d in cuda_dirs():
        try:
            os.add_dll_directory(str(d))
        except OSError:
            pass
        os.environ['PATH'] = str(d) + os.pathsep + os.environ.get('PATH', '')
    for dll in ('cublas64_12.dll', 'cublasLt64_12.dll', 'cudnn64_9.dll'):
        try:
            ctypes.WinDLL(dll)
        except OSError:
            return False, f'{dll} missing (run setup_gpu_windows.bat)'
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() < 1:
            return False, 'no NVIDIA GPU visible'
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:120]
    return True, ''


_add_cuda_dlls = cuda_ready  # old name, used by tools


def is_junk(text: str) -> bool:
    t = text.strip(' .।!?,').casefold()
    if t in JUNK:
        return True
    words = [w for w in re.split(r'[\s,.।!?;:]+', t) if w]  # (\w splits Devanagari at vowel signs)
    if len(words) >= 6:
        # the same word again and again = a hallucination loop
        most = max(words.count(w) for w in set(words))
        if most / len(words) > 0.5:
            return True
    return False


class STT:
    def __init__(self, model: str = 'small', device: str = 'auto', language: str | None = 'hi',
                 download_root: str | None = None):
        from faster_whisper import WhisperModel
        self.language = language or None
        self.load_errors: list[str] = []
        use_cuda = device == 'cuda'
        if device == 'auto':
            use_cuda, why = cuda_ready()
            if not use_cuda:
                self.load_errors.append('GPU: ' + why)
        if use_cuda:
            self.device, self.compute = 'cuda', 'int8_float16'  # GTX 1650: 0.8 s vs 1.9 s for float16
        else:
            self.device, self.compute = 'cpu', 'int8'
        kwargs = dict(device=self.device, compute_type=self.compute, download_root=download_root,
                      cpu_threads=min(8, os.cpu_count() or 4))
        try:  # already downloaded: start without asking the internet (works offline, starts faster)
            self.model = WhisperModel(model, local_files_only=True, **kwargs)
        except Exception:  # noqa: BLE001
            self.model = WhisperModel(model, **kwargs)
        # warm-up on a short soft noise (pure zeros made Whisper loop for 16 s)
        rng = np.random.default_rng(0)
        self._run((rng.standard_normal(8000) * 0.003).astype(np.float32), max_tokens=4)

    def _run(self, audio: np.ndarray, max_tokens: int = MAX_TOKENS):
        segments, info = self.model.transcribe(
            # a "ट्ट्ट्ट्..." loop (seen in 2 of 26 laptop tests) fails the compression check and is retried at 0.4
            audio, language=self.language, beam_size=1, best_of=1, temperature=(0.0, 0.4),
            condition_on_previous_text=False, without_timestamps=True, vad_filter=False,
            max_new_tokens=max_tokens, compression_ratio_threshold=2.2, log_prob_threshold=-1.0,
            no_speech_threshold=0.6)
        return list(segments), info

    def transcribe(self, pcm16: np.ndarray) -> tuple[str, float]:
        """Returns (text, milliseconds). Empty text for noise and known hallucinations."""
        start = time.perf_counter()
        audio = pcm16.astype(np.float32) / 32768.0
        segments, _info = self._run(audio)
        parts = [s.text.strip() for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)]
        text = ' '.join(p for p in parts if p).strip()
        if is_junk(text):
            text = ''
        return text, (time.perf_counter() - start) * 1000
