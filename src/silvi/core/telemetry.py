"""Real Windows system telemetry (CPU, RAM, GPU when available) — never fabricated."""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import os
import subprocess
import time
from typing import Any


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _ft_to_int(ft: _FILETIME) -> int:
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


class TelemetrySampler:
    """Samples genuine Windows CPU, RAM, and optional NVIDIA GPU metrics."""

    def __init__(self) -> None:
        self._prev_idle: int | None = None
        self._prev_kernel: int | None = None
        self._prev_user: int | None = None
        self._last_gpu_ts: float = 0.0
        self._cached_gpu: dict[str, Any] | None = None

    def cpu_percent(self) -> float | None:
        try:
            idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
            ok = ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
            )
            if not ok:
                return None
            i, k, u = _ft_to_int(idle), _ft_to_int(kernel), _ft_to_int(user)
            if self._prev_idle is None:
                self._prev_idle, self._prev_kernel, self._prev_user = i, k, u
                return 0.0
            di = i - self._prev_idle
            dk = k - self._prev_kernel
            du = u - self._prev_user
            self._prev_idle, self._prev_kernel, self._prev_user = i, k, u
            total = dk + du
            if total <= 0:
                return 0.0
            return round(max(0.0, min(100.0, (total - di) * 100.0 / total)), 1)
        except Exception:
            return None

    def memory_info(self) -> dict[str, Any]:
        try:
            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return {}
            total_gb = round(stat.ullTotalPhys / (1024 ** 3), 2)
            avail_gb = round(stat.ullAvailPhys / (1024 ** 3), 2)
            used_gb = round(total_gb - avail_gb, 2)
            return {
                "percent": float(stat.dwMemoryLoad),
                "used_gb": used_gb,
                "total_gb": total_gb,
                "avail_gb": avail_gb,
            }
        except Exception:
            return {}

    def gpu_info(self, cache_ttl_s: float = 5.0) -> dict[str, Any] | None:
        now = time.monotonic()
        if self._cached_gpu is not None and (now - self._last_gpu_ts) < cache_ttl_s:
            return self._cached_gpu
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=1.5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                if len(parts) >= 5:
                    self._cached_gpu = {
                        "name": parts[0],
                        "util_percent": float(parts[1]),
                        "vram_used_mb": float(parts[2]),
                        "vram_total_mb": float(parts[3]),
                        "temp_c": float(parts[4]),
                    }
                    self._last_gpu_ts = now
                    return self._cached_gpu
        except Exception:
            pass
        self._last_gpu_ts = now
        return self._cached_gpu

    def snapshot(self, voice_latency_ms: float | None = None) -> dict[str, Any]:
        return {
            "cpu_percent": self.cpu_percent(),
            "memory": self.memory_info(),
            "gpu": self.gpu_info(),
            "pid": os.getpid(),
            "voice_latency_ms": voice_latency_ms,
            "ts": time.time(),
        }
