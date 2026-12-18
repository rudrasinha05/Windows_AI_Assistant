# User Flows

## 1. Launch & Standby Flow
1. User runs `start_silvi.bat` (or `start_silvi_debug.bat`).
2. `SilviApp` acquires `silvi-desktop-v6` single-instance lock, initializes tray icon, `AmbientHud`, and `SilviCommandCenter`.
3. `get_gemini_api_key()` checks environment/keyring/key file:
   - **Key present**: `LiveSilvi` voice thread starts and transitions HUD to `listening` / `standby`.
   - **Key missing**: App logs a clear warning and sets HUD/dashboard to `standby` without crashing; local tools, Computer Use, Projects, and Memory remain usable.

## 2. Voice Interaction Flow
1. User speaks ("Hey SILVI, Chrome kholo") or presses `Ctrl+Alt+Space`.
2. `Gate` (Silero VAD + echo guard) opens on speech frames; `AmbientHud` immediately reappears at full opacity (`1.0`) if auto-hidden.
3. `LiveSilvi` streams 16 kHz PCM to Gemini Live (`gemini-3.8-live`) and plays 24 kHz audio responses while `AmbientHud` animates `listening` -> `thinking` -> `speaking`.
4. Pressing `Ctrl+Alt+M` or clicking the HUD mic icon toggles `muted`.

## 3. Command Center & AI Focus Flow
- Clicking the HUD body or selecting **Open Command Center** in the tray opens `SilviCommandCenter`.
- Selecting **AI Focus** displays the centered `SilviOrb` with minimal distractions.
- Users can manage projects (**Projects**), inspect/submit tasks (**Agents** / **Mission Timeline**), search/export facts (**Memory**), toggle capabilities (**Skills**), test Win32 automation (**Computer Use**), monitor live CPU/RAM/GPU (**System Health**), or update theme/voice/profile (**Settings**).
