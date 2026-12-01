"""Global Windows hotkeys (RegisterHotKey, no extra library)."""
from __future__ import annotations
import logging
import threading

log = logging.getLogger('baba')
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
WM_HOTKEY = 0x0312


def start(bindings: dict[str, callable]) -> threading.Thread | None:
    """bindings: {'B': func, 'S': func} for Ctrl+Alt+<key>."""
    import os
    if os.name != 'nt':
        return None

    def loop():
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        ids = {}
        for i, (key, func) in enumerate(bindings.items(), start=1):
            if user32.RegisterHotKey(None, i, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord(key)):
                ids[i] = func
            else:
                log.warning('Hotkey Ctrl+Alt+%s is used by another app', key)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in ids:
                try:
                    ids[msg.wParam]()
                except Exception as exc:  # noqa: BLE001
                    log.error('hotkey failed: %s', exc)
    thread = threading.Thread(target=loop, name='baba-hotkeys', daemon=True)
    thread.start()
    return thread
