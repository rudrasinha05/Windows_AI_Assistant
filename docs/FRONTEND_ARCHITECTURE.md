# Frontend Architecture

SILVI's desktop frontend is built with **PySide6** (`PySide6-Essentials>=6.8`) in `src/silvi/desktop/`.

## Components

1. **`SilviApp` (`desktop/app.py`)**:
   - Enforces single instance via `QLocalServer` / `QLocalSocket` (`silvi-desktop-v6`).
   - Owns `QSystemTrayIcon` (custom PIL/QPixmap cyan `#35D7FF` icon) with menu: *Open Command Center*, *AI Focus Mode*, *Mute/Unmute Mic*, *Restart Voice Session*, *Settings*, *Quit*.
   - Bridges background voice/worker events to Qt widgets via thread-safe `Signal`s.

2. **`AmbientHud` & `SilviOrb` (`desktop/hud/ambient_hud.py`)**:
   - Top-center frameless capsule (`276×50`, 21-bar visualizer) with `WindowStaysOnTopHint`, `WindowDoesNotAcceptFocus`, `WA_TranslucentBackground`, and `WA_ShowWithoutActivating`.
   - `StateBlend` cross-fades state colors over 200 ms; `LevelTrack` smooths audio amplitude with 0.55 decay.
   - Supports `hud_mode` (`always` or `auto` with `hud_autohide_s` timeout) and `graphics_profile` (`ECO`, `BALANCED`, `CINEMATIC`).
   - `SilviOrb` is a reusable animated orb widget embedded in AI Focus Mode.

3. **`SilviCommandCenter` (`desktop/dashboard/command_center.py`)**:
   - `QMainWindow` (`1160×740`, min `860×560`) with left sidebar (`NAV_ITEMS`) and `QStackedWidget` body.
   - **11 Pages**: `Home`, `AI Focus`, `Conversation`, `Projects`, `Agents`, `Mission Timeline`, `Memory`, `Skills`, `Computer Use`, `System Health`, `Settings`.
   - Connects directly to `ProjectManager`, `TaskSupervisor`, `MemoryStore`, `SkillsRegistry`, `DesktopOperator`, and `TelemetrySampler`.
