"""Type into / send in the user's ChatGPT or Claude window (desktop app or browser tab), in about a second.

Only two actions, always in this order and with the user's "haan" before the second:
  type_into(app, text)  -> brings the window forward, puts the text in its message box (does NOT send)
  press_send(app)       -> brings the same window forward and presses Enter
Plain Windows API (ctypes); no extra packages.
"""
from __future__ import annotations

import os
import time

TITLES = {'chatgpt': ('chatgpt',), 'claude': ('claude',)}
SKIP = ('file explorer', 'baba', 'visual studio code', 'notepad')   # windows that merely mention the name


def _api():
    import ctypes
    from ctypes import wintypes
    return ctypes, wintypes, ctypes.windll.user32, ctypes.windll.kernel32


def find_window(app: str) -> tuple[int, str] | None:
    """The most recently used visible top-level window whose title names the app."""
    if os.name != 'nt':
        return None
    ctypes, wintypes, user32, _ = _api()
    words = TITLES.get(app.lower(), (app.lower(),))
    found: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value
            low = title.lower()
            if any(w in low for w in words) and not any(s in low for s in SKIP):
                found.append((hwnd, title))
        return True
    user32.EnumWindows(each, 0)     # z-order: the first match is the one used last
    return found[0] if found else None


def set_clipboard(text: str) -> bool:
    if os.name != 'nt':
        return False
    ctypes, wintypes, user32, kernel32 = _api()
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    data = (text + '\0').encode('utf-16-le')
    for _ in range(10):                     # another app may hold the clipboard for a moment
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(0x0002, len(data))          # GMEM_MOVEABLE
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        return bool(user32.SetClipboardData(13, h))          # CF_UNICODETEXT
    finally:
        user32.CloseClipboard()


def _keys(*combo: int):
    """Press keys down in order, release in reverse (e.g. CTRL, V)."""
    _, _, user32, _ = _api()
    for vk in combo:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
    for vk in reversed(combo):
        user32.keybd_event(vk, 0, 2, 0)
        time.sleep(0.02)


VK_CTRL, VK_SHIFT, VK_ALT, VK_ESC, VK_ENTER, VK_V, VK_A = 0x11, 0x10, 0x12, 0x1B, 0x0D, 0x56, 0x41


def focus(hwnd: int) -> bool:
    _, _, user32, _ = _api()
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                           # SW_RESTORE
    _keys(VK_ALT)                                            # lets a background app take the foreground
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.35)
    return user32.GetForegroundWindow() == hwnd


BROWSERS = ('chrome', 'edge', 'firefox', 'brave', 'opera')


def _is_app_window(app: str, title: str) -> bool:
    # Shift+Esc focuses ChatGPT's message box, but in a browser it opens the browser's task manager instead
    return app == 'chatgpt' and not any(b in title.lower() for b in BROWSERS)


def type_into(app: str, text: str) -> dict:
    app = (app or 'chatgpt').lower()
    win = find_window(app)
    if not win:
        return {'ok': False, 'result': f'{app} window is not open. Open it first (open_website chatgpt or the app).'}
    if not set_clipboard(text):
        return {'ok': False, 'result': 'could not use the clipboard'}
    if not focus(win[0]):
        return {'ok': False, 'result': f'Windows did not let me bring {app} to the front. Click it once and ask again.'}
    if _is_app_window(app, win[1]):
        _keys(VK_SHIFT, VK_ESC)                              # ChatGPT app: "focus chat input"
        time.sleep(0.2)
    _keys(VK_CTRL, VK_V)
    return {'ok': True, 'result': f'typed into "{win[1]}" (not sent yet). Ask the user "भेज दूँ?" before chat_send.'}


def press_send(app: str) -> dict:
    app = (app or 'chatgpt').lower()
    win = find_window(app)
    if not win:
        return {'ok': False, 'result': f'{app} window is not open'}
    if not focus(win[0]):
        return {'ok': False, 'result': f'Windows did not let me bring {app} to the front'}
    if _is_app_window(app, win[1]):
        _keys(VK_SHIFT, VK_ESC)
        time.sleep(0.15)
    _keys(VK_ENTER)
    return {'ok': True, 'result': f'sent in "{win[1]}"'}
