"""Wave 2 tests: Ambient HUD disappearing-bug regression, SilviOrb, WakeWord, Gate, LiveSilvi."""
from __future__ import annotations
import os
from pathlib import Path
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication

from silvi.desktop.hud.ambient_hud import AmbientHud, SilviOrb, display_state
from silvi.voice.wakeword.detector import WakeWordDetector
from silvi.voice.realtime import gemini_live


def _qapp() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class HudLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _qapp()

    def test_hud_reappears_when_user_speaks_in_auto_mode(self) -> None:
        settings = {"hud_mode": "auto", "hud_autohide_s": 0.05, "graphics_profile": "ECO"}
        hud = AmbientHud(settings)
        hud.set_voice_state("standby")
        self.assertTrue(hud.isVisible())

        # Wait past autohide timeout -> HUD hides
        time.sleep(0.08)
        hud._tick()
        self.assertFalse(hud.isVisible())
        self.assertFalse(hud._shown)

        # User speaks -> HUD MUST reappear immediately with opacity 1.0
        hud.set_voice_state("listening")
        hud.push_level(0.75)
        hud._tick()
        self.assertTrue(hud._shown)
        self.assertTrue(hud.isVisible())
        self.assertGreaterEqual(hud.windowOpacity(), 0.99)
        hud.close()

    def test_hud_recovers_if_hidden_externally_in_always_mode(self) -> None:
        settings = {"hud_mode": "always", "graphics_profile": "BALANCED"}
        hud = AmbientHud(settings)
        hud.set_voice_state("standby")
        self.assertTrue(hud.isVisible())

        # Simulate external hide / opacity drop
        hud.hide()
        hud.setWindowOpacity(0.0)
        hud.set_voice_state("listening")
        self.assertTrue(hud.isVisible())
        hud.close()

    def test_all_hud_states_map_cleanly(self) -> None:
        for st in ("listening", "thinking", "speaking", "muted", "reconnecting", "error"):
            self.assertEqual(display_state(st, 0), st)
        self.assertEqual(display_state("standby", 2), "working")
        self.assertEqual(display_state("offline", 0), "reconnecting")

    def test_orb_renders_and_updates_levels(self) -> None:
        orb = SilviOrb({"graphics_profile": "BALANCED"})
        orb.set_state("speaking", 1)
        orb.push_level(0.8)
        orb._tick()
        self.assertEqual(orb.blend.state, "speaking")
        orb.close()


class VoicePipelineTests(unittest.TestCase):
    def test_wakeword_detector_default_and_custom(self) -> None:
        det = WakeWordDetector(custom_phrases=["hey assistant"])
        matched, rem = det.detect("Hey SILVI, Chrome kholo")
        self.assertTrue(matched)
        self.assertEqual(rem, "Chrome kholo")

        matched_hi, rem_hi = det.detect("सिल्वी मौसम बताओ")
        self.assertTrue(matched_hi)
        self.assertEqual(rem_hi, "मौसम बताओ")

        matched_custom, _ = det.detect("Hey assistant open notepad")
        self.assertTrue(matched_custom)

        no_match, _ = det.detect("hello world")
        self.assertFalse(no_match)

    def test_gate_vad_and_echo_guard(self) -> None:
        vad_prob = [0.9]
        gate = gemini_live.Gate(lambda _: vad_prob[0], echo_guard=True, start_frames=2, tail_s=0.1)
        loud_speech = (np.ones(512, dtype=np.int16) * 2000)
        out1, ended1 = gate.feed(loud_speech, bot_speaking=False)
        self.assertEqual(out1, [])
        self.assertFalse(ended1)
        out2, ended2 = gate.feed(loud_speech, bot_speaking=False)
        self.assertGreater(len(out2), 0)
        self.assertTrue(gate.open)

    def test_ago_removed_from_live_tools(self) -> None:
        names = {d["name"] for d in gemini_live.tool_declarations()}
        self.assertNotIn("ago_status", names)
        self.assertNotIn("ago_control", names)
        self.assertIn("project_status", names)
        self.assertIn("project_control", names)
        self.assertIn("desktop_action", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
