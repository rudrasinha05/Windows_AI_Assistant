# Visual QA Report

## Scope & Verification Method

Visual & behavioral QA of `AmbientHud`, `SilviOrb`, and `SilviCommandCenter` is grounded in `tests/test_wave2_voice_hud.py` (offscreen Qt) and `src/silvi/desktop/visualizations/theme.py`.

## Verified Behaviors

1. **HUD Auto-Hide & Reappear Regression (`test_hud_reappears_when_user_speaks_in_auto_mode`)**:
   - In `hud_mode="auto"`, HUD hides cleanly after `hud_autohide_s`.
   - When voice state transitions to `listening` with audio level input (`0.75`), HUD immediately becomes visible (`isVisible() == True`, `windowOpacity() >= 0.99`).
2. **External Hide Recovery (`test_hud_recovers_if_hidden_externally_in_always_mode`)**:
   - In `hud_mode="always"`, if the HUD is externally hidden or its opacity drops to `0.0`, transitioning to `listening` restores visibility.
3. **State Mapping & Orb Rendering (`test_all_hud_states_map_cleanly`, `test_orb_renders_and_updates_levels`)**:
   - All states (`listening`, `thinking`, `speaking`, `muted`, `reconnecting`, `error`, `standby`+active jobs -> `working`, `offline` -> `reconnecting`) map to distinct `STATE_COLORS` and `STATE_LABELS`.
   - `SilviOrb` updates `StateBlend` and renders without Qt paint errors.
4. **Theme Consistency**:
   - `SilviCommandCenter` (`1160×740`, min `860×560`) applies `DASHBOARD_QSS` with `#070B14` ink, `#101827` cards, `1px` `#1F2E4A` borders, and dynamic `ACCENT` substitution.
