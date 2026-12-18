# UI Performance Report

## Hardware Target & Budget

Target hardware: Intel i5-11320H, 16 GB RAM, NVIDIA GTX 1650 (4 GB VRAM).

## Graphics Profiles (`GRAPHICS_PROFILES`)

Configured in `silvi.core.config` (`ECO`, `BALANCED`, `CINEMATIC`; default `BALANCED`) and `reduced_motion` boolean:
- **`ECO`**: Reduced animation tick frequency and minimal glow effects for low CPU/GPU overhead.
- **`BALANCED`**: Smooth 200 ms `StateBlend` transitions and 21-bar `LevelTrack` audio smoothing (default).
- **`CINEMATIC`**: Full-rate orb & HUD animations.

## Optimization Patterns in Code

1. **Zero-Allocation / Bounded Audio History**: `LevelTrack` uses a fixed-length `collections.deque(maxlen=11)` with scalar decay (`current *= 0.55`).
2. **Non-Blocking Telemetry**: `TelemetrySampler.gpu_info()` caches `nvidia-smi` results for `cache_ttl_s=5.0` seconds and runs with `CREATE_NO_WINDOW` and a `1.5s` timeout so UI refreshes never stall.
3. **Focus-Safe Translucent HUD**: `AmbientHud` uses `WA_TranslucentBackground`, `WA_ShowWithoutActivating`, and `WindowDoesNotAcceptFocus`, avoiding DWM focus-switch repaints.
4. **Local Model Footprint**: Default local LLM is `qwen2.5:3b` (Ollama) and STT is `faster-whisper` `small`, fitting comfortably within the 4 GB VRAM / 16 GB RAM budget.
