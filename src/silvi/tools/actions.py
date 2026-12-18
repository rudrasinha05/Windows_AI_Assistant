"""Windows actions. Each returns (ok, spoken_reply_or_error). Fixed list only: no shell commands from the AI."""
from __future__ import annotations
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

IS_WINDOWS = os.name == 'nt'
SITES = {'youtube': 'https://www.youtube.com', 'google': 'https://www.google.com', 'gmail': 'https://mail.google.com',
         'whatsapp': 'https://web.whatsapp.com', 'github': 'https://github.com', 'chatgpt': 'https://chatgpt.com'}
MONTHS = ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर']
DAYS = ['सोमवार', 'मंगलवार', 'बुधवार', 'गुरुवार', 'शुक्रवार', 'शनिवार', 'रविवार']

VK = {'volume_mute': 0xAD, 'volume_down': 0xAE, 'volume_up': 0xAF, 'next': 0xB0, 'previous': 0xB1,
      'playpause': 0xB3, 'win': 0x5B, 'snapshot': 0x2C}


def chrome_path() -> str | None:
    found = shutil.which('chrome') or shutil.which('chrome.exe')
    if found:
        return found
    for env in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        base = os.environ.get(env)
        if base:
            path = Path(base) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe'
            if path.is_file():
                return str(path)
    return None


def open_url(url: str) -> bool:
    chrome = chrome_path()
    if chrome:
        subprocess.Popen([chrome, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    return webbrowser.open(url)


def _keys(*codes: int, hold: float = 0.05):
    import ctypes
    user32 = ctypes.windll.user32
    for code in codes:
        user32.keybd_event(code, 0, 0, 0)
    time.sleep(hold)
    for code in reversed(codes):
        user32.keybd_event(code, 0, 2, 0)  # KEYEVENTF_KEYUP


def first_youtube_video(query: str, timeout: float = 4) -> str | None:
    """Video id of the first YouTube search result, so the song plays directly."""
    url = 'https://www.youtube.com/results?search_query=' + urllib.parse.quote_plus(query)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'en'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read(2_000_000).decode('utf-8', 'replace')
    except Exception:
        return None
    match = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', html)
    return match.group(1) if match else None


def time_reply(now: datetime | None = None) -> str:
    now = now or datetime.now()
    hour = now.hour % 12 or 12
    h = now.hour
    part = 'रात' if h < 4 or h >= 20 else 'सुबह' if h < 12 else 'दोपहर' if h < 16 else 'शाम'
    if now.minute == 0:
        return f'अभी {part} के {hour} बजे हैं।'
    return f'अभी {part} के {hour} बजकर {now.minute} मिनट हुए हैं।'


def date_reply(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return f'आज {DAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year} है।'


def known_folder(name: str) -> Path:
    home = Path.home()
    for candidate in (home / name, home / 'OneDrive' / name, *[p / name for p in home.glob('OneDrive - *')]):
        if candidate.is_dir():
            return candidate
    return home / name


def run(action: str, arg: str = '', reply: str = '') -> tuple[bool, str]:
    try:
        if action == 'remember':  # works on every OS
            from silvi.agents.claude_brain import remember
            from silvi.core.config import HOME
            return remember(HOME / 'memory.md', arg), reply
        if action == 'time':
            return True, time_reply()
        if action == 'date':
            return True, date_reply()
        if not IS_WINDOWS:
            return False, 'ये काम सिर्फ़ विंडोज़ पर होता है।'
        if action == 'open_app':
            return _open_app(arg, reply)
        if action == 'open_site':
            if arg not in SITES:
                return False, 'ये वेबसाइट मुझे नहीं पता।'
            return open_url(SITES[arg]), reply
        if action == 'youtube_search':
            video = first_youtube_video(arg)
            url = (f'https://www.youtube.com/watch?v={video}' if video
                   else 'https://www.youtube.com/results?search_query=' + urllib.parse.quote_plus(arg))
            return open_url(url), reply
        if action == 'google_search':
            return open_url('https://www.google.com/search?q=' + urllib.parse.quote_plus(arg)), reply
        if action == 'open_folder':
            folder = known_folder(arg)
            if not folder.is_dir():
                return False, 'वो फ़ोल्डर नहीं मिला।'
            os.startfile(str(folder))  # type: ignore[attr-defined]
            return True, reply
        if action == 'volume':
            key = {'up': 'volume_up', 'down': 'volume_down', 'mute': 'volume_mute'}[arg]
            for _ in range(5 if arg != 'mute' else 1):  # one press = 2 %, five = 10 %
                _keys(VK[key], hold=0.01)
            return True, reply
        if action == 'media':
            _keys(VK[arg])
            return True, reply
        if action == 'screenshot':
            _keys(VK['win'], VK['snapshot'])  # saved to Pictures\Screenshots
            return True, reply
        if action == 'lock':
            import ctypes
            ctypes.windll.user32.LockWorkStation()
            return True, reply
        if action == 'open_url':
            url = arg.strip()
            if not re.match(r'^https?://[^\s"<>]+$', url):
                return False, 'ये वेब पता ठीक नहीं लगा।'
            return open_url(url), reply
        if action == 'open_path':
            return _open_path(arg, reply)
        if action == 'remember':
            from silvi.agents.claude_brain import remember
            from silvi.core.config import HOME
            return remember(HOME / 'memory.md', arg), reply
        return False, 'ये काम मैं अभी नहीं कर सकती।'
    except Exception as exc:
        return False, f'नहीं हो पाया: {str(exc)[:80]}'


def _open_app(name: str, reply: str) -> tuple[bool, str]:
    if name == 'chrome':
        chrome = chrome_path()
        if not chrome:
            return False, 'क्रोम इंस्टॉल नहीं मिला।'
        subprocess.Popen([chrome], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, reply
    if name == 'settings':
        os.startfile('ms-settings:')  # type: ignore[attr-defined]
        return True, reply
    if name == 'vscode':
        code = shutil.which('code.cmd') or str(Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Microsoft VS Code' / 'Code.exe')
        if not (shutil.which('code.cmd') or Path(code).is_file()):
            return False, 'वीएस कोड नहीं मिला।'
        subprocess.Popen([code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=code.endswith('.cmd'))
        return True, reply
    exe = {'notepad': 'notepad.exe', 'calculator': 'calc.exe', 'explorer': 'explorer.exe', 'taskmanager': 'taskmgr.exe'}.get(name)
    if not exe:
        return False, 'ये ऐप मेरी लिस्ट में नहीं है।'
    subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True, reply


# opening these would RUN something, which BABA must never do on its own
RUNNABLE = {'.exe', '.bat', '.cmd', '.com', '.ps1', '.vbs', '.vbe', '.js', '.jse', '.wsf', '.wsh', '.msi', '.msp',
            '.scr', '.lnk', '.url', '.reg', '.hta', '.cpl', '.jar', '.py', '.pyw', '.appref-ms', '.application'}


def _open_path(path: str, reply: str) -> tuple[bool, str]:
    p = Path(path.strip().strip('"')).expanduser()
    try:
        p = p.resolve()
    except OSError:
        return False, 'वो फ़ाइल नहीं मिली।'
    home = Path.home().resolve()
    if home not in p.parents and p != home:
        return False, 'मैं सिर्फ़ आपके यूज़र फ़ोल्डर की चीज़ें खोल सकती हूँ।'
    if not p.exists():
        return False, 'वो फ़ाइल नहीं मिली।'
    if p.is_file() and p.suffix.lower() in RUNNABLE:
        return False, 'प्रोग्राम चलाना मेरे लिए मना है, मैं उसका फ़ोल्डर खोल देती हूँ।' if not _startfile(p.parent) else \
            'प्रोग्राम चलाना मेरे लिए मना है, उसका फ़ोल्डर खोल दिया।'
    return _startfile(p), reply


def _startfile(p: Path) -> bool:
    try:
        os.startfile(str(p))  # type: ignore[attr-defined]
        return True
    except OSError:
        return False
