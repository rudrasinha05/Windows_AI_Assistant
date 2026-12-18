"""Permission-aware Windows desktop operator (Win32 + PIL + PowerShell)."""
from __future__ import annotations
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, asdict
import os
from pathlib import Path
import subprocess
import threading
import time
from typing import Any

from ...security.permissions import PermissionLevel, PermissionManager

try:
    import win32api
    import win32con
    import win32gui
    import win32process
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    rect: tuple[int, int, int, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ControlInfo:
    hwnd: int
    class_name: str
    text: str
    rect: tuple[int, int, int, int]
    visible: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# SendInput structures for reliable Unicode typing & mouse actions
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


class DesktopOperator:
    """Safe, permission-gated Windows desktop automation operator."""

    def __init__(self, permissions: PermissionManager | None = None) -> None:
        self.permissions = permissions or PermissionManager()
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    def list_windows(self) -> list[WindowInfo]:
        dec = self.permissions.check("list_windows", PermissionLevel.READ_ONLY)
        if not dec.allowed or not HAS_WIN32:
            return []
        windows: list[WindowInfo] = []

        def _cb(hwnd: int, _: Any) -> bool:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd) or ""
            if not title.strip():
                return True
            try:
                cls = win32gui.GetClassName(hwnd)
                rect = win32gui.GetWindowRect(hwnd)
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                windows.append(WindowInfo(hwnd=hwnd, title=title, class_name=cls, pid=pid, rect=rect))
            except Exception:
                pass
            return True

        win32gui.EnumWindows(_cb, None)
        return windows

    def get_active_window(self) -> WindowInfo | None:
        dec = self.permissions.check("get_active_window", PermissionLevel.READ_ONLY)
        if not dec.allowed or not HAS_WIN32:
            return None
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        try:
            title = win32gui.GetWindowText(hwnd) or ""
            cls = win32gui.GetClassName(hwnd)
            rect = win32gui.GetWindowRect(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            return WindowInfo(hwnd=hwnd, title=title, class_name=cls, pid=pid, rect=rect)
        except Exception:
            return None

    def open_app(self, target: str, args: list[str] | None = None) -> dict[str, Any]:
        dec = self.permissions.check("open_app", PermissionLevel.CONTROLLED, target=target)
        if not dec.allowed:
            return {"ok": False, "error": dec.reason, "requires_approval": dec.requires_approval}
        try:
            cmd = [target] + (args or [])
            proc = subprocess.Popen(cmd)
            return {"ok": True, "pid": proc.pid, "target": target}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def focus_window(self, title_substring: str) -> dict[str, Any]:
        dec = self.permissions.check("focus_window", PermissionLevel.CONTROLLED, target=title_substring)
        if not dec.allowed:
            return {"ok": False, "error": dec.reason, "requires_approval": dec.requires_approval}
        if not HAS_WIN32:
            return {"ok": False, "error": "pywin32 unavailable"}
        low = title_substring.lower()
        for win in self.list_windows():
            if low in win.title.lower():
                if self.permissions.is_sensitive_window(win.title):
                    return {"ok": False, "error": f"Blocked sensitive window: {win.title}"}
                try:
                    win32gui.ShowWindow(win.hwnd, win32con.SW_RESTORE)
                    win32gui.SetForegroundWindow(win.hwnd)
                    return {"ok": True, "window": win.to_dict()}
                except Exception as exc:
                    return {"ok": False, "error": str(exc)}
        return {"ok": False, "error": f"Window not found: {title_substring}"}

    def inspect_controls(self, hwnd: int) -> list[ControlInfo]:
        dec = self.permissions.check("inspect_controls", PermissionLevel.READ_ONLY, target=str(hwnd))
        if not dec.allowed or not HAS_WIN32:
            return []
        try:
            parent_title = win32gui.GetWindowText(hwnd) or ""
            if self.permissions.is_sensitive_window(parent_title):
                return []
        except Exception:
            return []
        controls: list[ControlInfo] = []

        def _child_cb(child: int, _: Any) -> bool:
            try:
                cls = win32gui.GetClassName(child)
                txt = win32gui.GetWindowText(child) or ""
                rect = win32gui.GetWindowRect(child)
                vis = bool(win32gui.IsWindowVisible(child))
                if "password" in cls.lower():
                    txt = "[REDACTED_PASSWORD_FIELD]"
                controls.append(ControlInfo(hwnd=child, class_name=cls, text=txt, rect=rect, visible=vis))
            except Exception:
                pass
            return True

        try:
            win32gui.EnumChildWindows(hwnd, _child_cb, None)
        except Exception:
            pass
        return controls

    def _guard_foreground(self) -> tuple[bool, str]:
        active = self.get_active_window()
        if active and self.permissions.is_sensitive_window(active.title):
            return False, f"Blocked input to sensitive window: {active.title}"
        return True, ""

    def type_text(self, text: str, interval: float = 0.005) -> dict[str, Any]:
        ok_fg, reason = self._guard_foreground()
        if not ok_fg:
            return {"ok": False, "error": reason}
        dec = self.permissions.check("type_text", PermissionLevel.CONTROLLED, target=f"len={len(text)}")
        if not dec.allowed:
            return {"ok": False, "error": dec.reason}
        self.reset_cancel()
        typed = 0
        for ch in text:
            if self._cancel_event.is_set():
                return {"ok": False, "error": "Cancelled", "typed": typed}
            if ch == "\n":
                self._send_vk(0x0D)
            elif ch == "\t":
                self._send_vk(0x09)
            else:
                self._send_unicode_char(ch)
            typed += 1
            if interval > 0:
                time.sleep(interval)
        return {"ok": True, "typed": typed}

    def _send_vk(self, vk: int) -> None:
        down = _INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0)))
        up = _INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP)))
        arr = (_INPUT * 2)(down, up)
        ctypes.windll.user32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(_INPUT))

    def _send_unicode_char(self, ch: str) -> None:
        code = ord(ch)
        down = _INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE)))
        up = _INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)))
        arr = (_INPUT * 2)(down, up)
        ctypes.windll.user32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(_INPUT))

    def send_hotkey(self, *vk_codes: int) -> dict[str, Any]:
        ok_fg, reason = self._guard_foreground()
        if not ok_fg:
            return {"ok": False, "error": reason}
        dec = self.permissions.check("send_hotkey", PermissionLevel.CONTROLLED, target="+".join(hex(v) for v in vk_codes))
        if not dec.allowed:
            return {"ok": False, "error": dec.reason}
        downs = [_INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=v, wScan=0, dwFlags=0))) for v in vk_codes]
        ups = [_INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=v, wScan=0, dwFlags=KEYEVENTF_KEYUP))) for v in reversed(vk_codes)]
        seq = downs + ups
        arr = (_INPUT * len(seq))(*seq)
        ctypes.windll.user32.SendInput(len(seq), ctypes.byref(arr), ctypes.sizeof(_INPUT))
        return {"ok": True}

    def click_at(self, x: int, y: int, button: str = "left") -> dict[str, Any]:
        ok_fg, reason = self._guard_foreground()
        if not ok_fg:
            return {"ok": False, "error": reason}
        dec = self.permissions.check("click_at", PermissionLevel.CONTROLLED, target=f"{x},{y}")
        if not dec.allowed or not HAS_WIN32:
            return {"ok": False, "error": dec.reason if not dec.allowed else "pywin32 unavailable"}
        win32api.SetCursorPos((x, y))
        down_flag = MOUSEEVENTF_RIGHTDOWN if button == "right" else MOUSEEVENTF_LEFTDOWN
        up_flag = MOUSEEVENTF_RIGHTUP if button == "right" else MOUSEEVENTF_LEFTUP
        win32api.mouse_event(down_flag, x, y, 0, 0)
        win32api.mouse_event(up_flag, x, y, 0, 0)
        return {"ok": True, "x": x, "y": y, "button": button}

    def scroll(self, delta: int = -120) -> dict[str, Any]:
        ok_fg, reason = self._guard_foreground()
        if not ok_fg:
            return {"ok": False, "error": reason}
        dec = self.permissions.check("scroll", PermissionLevel.CONTROLLED, target=str(delta))
        if not dec.allowed or not HAS_WIN32:
            return {"ok": False, "error": dec.reason}
        win32api.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
        return {"ok": True, "delta": delta}

    def capture_screenshot(self, save_path: Path, authorized: bool = False) -> dict[str, Any]:
        level = PermissionLevel.CONTROLLED if authorized else PermissionLevel.SENSITIVE
        dec = self.permissions.check("capture_screenshot", level, target=str(save_path))
        if not dec.allowed:
            return {"ok": False, "error": dec.reason, "requires_approval": dec.requires_approval}
        try:
            from PIL import ImageGrab
            save_path.parent.mkdir(parents=True, exist_ok=True)
            img = ImageGrab.grab()
            img.save(save_path)
            return {"ok": True, "path": str(save_path), "size": img.size}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def search_files(self, root_dir: Path, pattern: str, max_results: int = 50) -> dict[str, Any]:
        dec = self.permissions.check("search_files", PermissionLevel.READ_ONLY, target=str(root_dir))
        if not dec.allowed:
            return {"ok": False, "error": dec.reason}
        if not root_dir.is_dir():
            return {"ok": False, "error": f"Directory not found: {root_dir}"}
        matches: list[str] = []
        for p in root_dir.rglob(pattern):
            matches.append(str(p))
            if len(matches) >= max_results:
                break
        return {"ok": True, "count": len(matches), "matches": matches}

    def close_window(self, title_substring: str) -> dict[str, Any]:
        dec = self.permissions.check("close_window", PermissionLevel.CONTROLLED, target=title_substring)
        if not dec.allowed:
            return {"ok": False, "error": dec.reason, "requires_approval": dec.requires_approval}
        if not HAS_WIN32:
            return {"ok": False, "error": "pywin32 unavailable"}
        low = title_substring.lower()
        closed = 0
        for win in self.list_windows():
            if low in win.title.lower():
                if self.permissions.is_sensitive_window(win.title):
                    continue
                win32gui.PostMessage(win.hwnd, win32con.WM_CLOSE, 0, 0)
                closed += 1
        return {"ok": True, "closed": closed}
