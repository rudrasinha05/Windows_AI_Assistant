"""Microphone, Silero VAD speech segmentation, and interruptible playback.

Speech is cut into utterances by Silero VAD (the model bundled with faster-whisper):
it starts after ~min_speech_ms of voice and ends after ~end_silence_ms of silence.
Nothing is saved to disk.
"""
from __future__ import annotations
import queue
import threading
from pathlib import Path

import numpy as np

RATE = 16000
FRAME = 512  # 32 ms, what Silero VAD expects at 16 kHz
CONTEXT = 64


def silero_path() -> str:
    import faster_whisper
    return str(Path(faster_whisper.__file__).resolve().parent / 'assets' / 'silero_vad_v6.onnx')


class VAD:
    """Streaming Silero VAD: probability of speech for each 512-sample frame."""
    def __init__(self, path: str | None = None):
        import onnxruntime
        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self.session = onnxruntime.InferenceSession(path or silero_path(), providers=['CPUExecutionProvider'],
                                                    sess_options=opts)
        self.reset()

    def reset(self):
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.context = np.zeros(CONTEXT, dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = np.concatenate([self.context, frame.astype(np.float32)])[None, :]
        prob, self.h, self.c = self.session.run(None, {'input': x, 'h': self.h, 'c': self.c})
        self.context = frame[-CONTEXT:].astype(np.float32)
        return float(np.asarray(prob).reshape(-1)[0])


class Segmenter:
    """Feed int16 audio; get back complete utterances (int16 arrays)."""
    def __init__(self, vad, threshold: float = 0.5, min_speech_ms: int = 250, end_silence_ms: int = 600,
                 max_utterance_s: float = 15, preroll_ms: int = 300):
        self.vad = vad
        self.on = threshold
        self.off = max(0.15, threshold - 0.15)
        self.min_frames = max(1, int(min_speech_ms / 32))
        self.end_frames = max(1, int(end_silence_ms / 32))
        self.max_frames = int(max_utterance_s * 1000 / 32)
        self.pre = max(1, int(preroll_ms / 32))
        self.reset()

    def reset(self):
        self.vad.reset()
        self._pending = np.zeros(0, dtype=np.int16)
        self._history: list[np.ndarray] = []
        self._speech: list[np.ndarray] = []
        self._voiced = 0
        self._silence = 0
        self.active = False

    def feed(self, pcm: np.ndarray) -> list[np.ndarray]:
        out = []
        self._pending = np.concatenate([self._pending, pcm.astype(np.int16)])
        while len(self._pending) >= FRAME:
            frame, self._pending = self._pending[:FRAME], self._pending[FRAME:]
            prob = self.vad(frame.astype(np.float32) / 32768.0)
            if not self.active:
                self._history.append(frame)
                self._history = self._history[-(self.pre + self.min_frames):]
                self._voiced = self._voiced + 1 if prob >= self.on else 0
                if self._voiced >= self.min_frames:
                    self.active = True
                    self._speech = list(self._history)
                    self._silence = 0
            else:
                self._speech.append(frame)
                self._silence = self._silence + 1 if prob < self.off else 0
                if self._silence >= self.end_frames or len(self._speech) >= self.max_frames:
                    keep = len(self._speech) - max(0, self._silence - 3)  # trim most of the trailing silence
                    out.append(np.concatenate(self._speech[:keep]))
                    self.active = False
                    self._speech, self._history, self._voiced, self._silence = [], [], 0, 0
        return out


class Microphone:
    """16 kHz mono capture into a queue. While muted, audio is dropped (used while SILVI speaks)."""
    def __init__(self, device=None):
        self.device = device
        self.queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=400)
        self.muted = threading.Event()
        self._stream = None

    def start(self):
        import sounddevice as sd

        def callback(indata, frames, time_info, status):
            if self.muted.is_set():
                return
            try:
                self.queue.put_nowait(indata[:, 0].copy())
            except queue.Full:
                pass
        self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype='int16', blocksize=FRAME,
                                      device=self.device, callback=callback)
        self._stream.start()

    def stop(self):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def drain(self):
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break


class Player:
    """Plays float32 audio; stop() cuts it off immediately.

    The output stream stays open between sentences: opening a new one costs ~300 ms on the laptop
    (measured with its Bluetooth headphones), which would be added before every sentence.
    """
    def __init__(self, idle_close_s: float = 20.0):
        self._stop = threading.Event()
        self._stream = None
        self._rate = None
        self._lock = threading.Lock()
        self._last_use = 0.0
        self.idle_close_s = idle_close_s

    def _open(self, rate: int):
        import sounddevice as sd
        if self._stream is not None and self._rate == rate:
            return self._stream
        self._close()
        self._stream = sd.OutputStream(samplerate=rate, channels=1, dtype='float32', blocksize=1024)
        self._stream.start()
        self._rate = rate
        return self._stream

    def _close(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._stream, self._rate = None, None

    def play(self, samples: np.ndarray, rate: int) -> bool:
        """Blocking play. Returns False if it was interrupted."""
        import time as _time
        self._stop.clear()
        data = np.asarray(samples, dtype=np.float32).reshape(-1, 1)
        with self._lock:
            for attempt in (1, 2):
                try:
                    stream = self._open(rate)
                    pos, block = 0, 1024
                    while pos < len(data):
                        if self._stop.is_set():
                            return False
                        stream.write(data[pos:pos + block])
                        pos += block
                    # let the last block leave the speaker before the mic is opened again
                    stream.write(np.zeros((block, 1), dtype=np.float32))
                    self._last_use = _time.monotonic()
                    return True
                except Exception:  # noqa: BLE001 - device changed (headphones off?): reopen once
                    self._close()
                    if attempt == 2:
                        raise
        return True

    def close_if_idle(self):
        import time as _time
        if self._stream is not None and _time.monotonic() - self._last_use > self.idle_close_s:
            with self._lock:
                self._close()

    def stop(self):
        self._stop.set()
