"""Instant commands without the AI model (fast path).

Works on what Whisper writes: Roman Hinglish ("chrome kholo"), English ("open chrome")
or Devanagari ("क्रोम खोलो"). Devanagari words are first mapped to Roman tokens.
Replies are written in Devanagari so the Hindi voice pronounces them correctly.
"""
from __future__ import annotations
import re
from dataclasses import dataclass

DEVANAGARI = {
    'क्रोम': 'chrome', 'ब्राउज़र': 'browser', 'ब्राउजर': 'browser', 'नोटपैड': 'notepad', 'कैलकुलेटर': 'calculator',
    'कैलकुलेटर।': 'calculator', 'एक्सप्लोरर': 'explorer', 'फाइल': 'file', 'फ़ाइल': 'file', 'सेटिंग्स': 'settings',
    'सेटिंग': 'settings', 'टास्क': 'task', 'मैनेजर': 'manager', 'वीएस': 'vs', 'कोड': 'code',
    'यूट्यूब': 'youtube', 'गूगल': 'google', 'जीमेल': 'gmail', 'व्हाट्सएप': 'whatsapp', 'व्हाट्सऐप': 'whatsapp',
    'गिटहब': 'github', 'चैटजीपीटी': 'chatgpt',
    'डाउनलोड': 'downloads', 'डाउनलोड्स': 'downloads', 'डॉक्यूमेंट': 'documents', 'डॉक्यूमेंट्स': 'documents',
    'डेस्कटॉप': 'desktop', 'पिक्चर्स': 'pictures', 'फोटो': 'pictures', 'म्यूजिक': 'music', 'वीडियो': 'videos',
    'फोल्डर': 'folder',
    'खोलो': 'open', 'खोल': 'open', 'खोलिए': 'open', 'खोलना': 'open', 'ओपन': 'open', 'चालू': 'open',
    'चलाओ': 'play', 'चला': 'play', 'बजाओ': 'play', 'लगाओ': 'play', 'प्ले': 'play', 'गाना': 'song', 'गाने': 'song',
    'सर्च': 'search', 'ढूंढो': 'search', 'ढूँढो': 'search', 'खोजो': 'search',
    'बंद': 'band', 'रोको': 'pause', 'पॉज़': 'pause', 'पॉज': 'pause', 'अगला': 'next', 'नेक्स्ट': 'next', 'पिछला': 'previous',
    'आवाज़': 'volume', 'आवाज': 'volume', 'वॉल्यूम': 'volume', 'साउंड': 'volume', 'बढ़ाओ': 'up', 'बढ़ा': 'up',
    'तेज़': 'up', 'तेज': 'up', 'ज़्यादा': 'up', 'कम': 'down', 'घटाओ': 'down', 'धीमा': 'down', 'धीमी': 'down',
    'म्यूट': 'mute', 'अनम्यूट': 'unmute',
    'टाइम': 'time', 'समय': 'time', 'बजे': 'baje', 'बज': 'baje', 'तारीख': 'date', 'तारीख़': 'date', 'डेट': 'date',
    'आज': 'aaj', 'दिन': 'day', 'कितने': 'kitne', 'क्या': 'kya',
    'स्क्रीनशॉट': 'screenshot', 'लॉक': 'lock', 'स्क्रीन': 'screen',
    'चुप': 'chup', 'सो': 'so', 'जाओ': 'jao', 'हो': 'ho', 'उठो': 'utho', 'उठ': 'uth', 'स्लीप': 'sleep',
    'रुको': 'ruko', 'बस': 'bas', 'स्टॉप': 'stop', 'पर': 'pe', 'पे': 'pe', 'में': 'me', 'करो': 'karo', 'कर': 'karo',
    'सिल्वी': 'silvi', 'जार्विस': 'jarvis', 'उठ': 'uth',
    'दो': 'do', 'मेरा': 'mera', 'मेरे': 'mera', 'जी': 'ji', 'प्लीज': 'please', 'प्लीज़': 'please',
}

APPS = {'chrome': 'chrome', 'browser': 'chrome', 'notepad': 'notepad', 'calculator': 'calculator', 'calc': 'calculator',
        'explorer': 'explorer', 'settings': 'settings', 'vscode': 'vscode', 'taskmanager': 'taskmanager'}
SITES = {'youtube': 'youtube', 'google': 'google', 'gmail': 'gmail', 'whatsapp': 'whatsapp', 'github': 'github',
         'chatgpt': 'chatgpt'}
FOLDERS = {'downloads': 'Downloads', 'download': 'Downloads', 'documents': 'Documents', 'document': 'Documents',
           'desktop': 'Desktop', 'pictures': 'Pictures', 'photos': 'Pictures', 'music': 'Music', 'videos': 'Videos'}
OPEN = {'open', 'kholo', 'khol', 'kholiye', 'kholna', 'start', 'launch', 'chalu', 'chalao'}
PLAY = {'play', 'chalao', 'bajao', 'lagao', 'sunao'}
NAMES_SPOKEN = {'chrome': 'क्रोम', 'notepad': 'नोटपैड', 'calculator': 'कैलकुलेटर', 'explorer': 'फ़ाइल एक्सप्लोरर',
                'settings': 'सेटिंग्स', 'vscode': 'वीएस कोड', 'taskmanager': 'टास्क मैनेजर', 'youtube': 'यूट्यूब',
                'google': 'गूगल', 'gmail': 'जीमेल', 'whatsapp': 'व्हाट्सऐप', 'github': 'गिटहब', 'chatgpt': 'चैटजीपीटी',
                'Downloads': 'डाउनलोड्स', 'Documents': 'डॉक्यूमेंट्स', 'Desktop': 'डेस्कटॉप', 'Pictures': 'पिक्चर्स',
                'Music': 'म्यूज़िक', 'Videos': 'वीडियोज़'}


@dataclass
class Intent:
    action: str
    arg: str = ''
    reply: str = ''


# ---- sound-alike matching -------------------------------------------------------------------------
# Whisper often writes a word the way it sounded: "ख्लोए"/"कोलो" for खोलो, "बाभा" for बाबा, "ताईम" for टाइम,
# "डाउन्लोट्स पुल्टर" for डाउनलोड्स फोल्डर (all seen in the laptop test). Words are reduced to a consonant
# skeleton (aspirated = plain, retroflex = dental, श/ष = स, व = ब) and compared only with a short list of
# command words, so normal conversation is not turned into commands.
_SAME = str.maketrans({
    'ख': 'क', 'घ': 'ग', 'छ': 'च', 'झ': 'ज', 'ट': 'त', 'ठ': 'त', 'ड': 'द', 'ढ': 'द', 'थ': 'त', 'ध': 'द',
    'फ': 'प', 'भ': 'ब', 'व': 'ब', 'श': 'स', 'ष': 'स', 'ण': 'न', 'ङ': 'न', 'ञ': 'न',
    '\u095b': 'ज', '\u095e': 'प', '\u095c': 'द', '\u095d': 'द', '\u0958': 'क', '\u095a': 'ग', '\u0959': 'क'})
_VOWELS = set('अआइईउऊऋएऐओऔ')
_DROP = set('ािीुूृेैोौंँः़्ॅॉ')
# command words that may be matched by sound (word -> token)
FUZZY = {w: DEVANAGARI[w] for w in (
    'क्रोम', 'नोटपैड', 'कैलकुलेटर', 'एक्सप्लोरर', 'सेटिंग्स', 'यूट्यूब', 'गूगल', 'जीमेल', 'व्हाट्सएप', 'गिटहब',
    'चैटजीपीटी', 'डाउनलोड', 'डाउनलोड्स', 'डॉक्यूमेंट्स', 'डेस्कटॉप', 'पिक्चर्स', 'फोल्डर', 'खोलो', 'खोलिए', 'चलाओ', 'बजाओ',
    'गाना', 'सर्च', 'रोको', 'आवाज़', 'वॉल्यूम', 'बढ़ाओ', 'घटाओ', 'टाइम', 'तारीख', 'स्क्रीनशॉट', 'चुप',
    'सिल्वी', 'जार्विस', 'उठो', 'उठ', 'नेक्स्ट')}
# spellings Whisper produced on the laptop that sound-alike rules alone don't reach
ALIASES = {'ग्राम': 'chrome', 'ग्रोम': 'chrome', 'क्रोंम': 'chrome', 'यूट्टूप': 'youtube', 'यूट्यूप': 'youtube',
           'युट्यूब': 'youtube', 'यूटूब': 'youtube', 'जुप': 'chup'}


# real everyday words that sound like a command word but must stay as they are
_NEAR3 = {'अबज'}
KEEP = {'तुम', 'तुम्हें', 'तू', 'हम', 'टम', 'तम', 'कल', 'काल', 'कला', 'किला', 'खेल', 'खाल', 'खाली', 'कील', 'चल', 'चलो', 'चली', 'गोल', 'गोली', 'गाने'}


def skeleton(word: str) -> str:
    out = []
    after_virama = False
    for i, ch in enumerate(word):
        if ch == '्':
            after_virama = True
            continue
        if ch in _DROP:
            continue
        if ch in _VOWELS:
            if i == 0:
                out.append('अ')     # a word-initial vowel still carries information (उठ vs ठ)
            continue
        if not ('ऀ' <= ch <= 'ॿ'):
            return ''               # not a Devanagari word
        c = ch.translate(_SAME)
        if not (after_virama and out and out[-1] == c):
            out.append(c)          # a doubled letter ("ट्ट") counts once
        after_virama = False
    return ''.join(out)


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_SKELETONS: dict[str, set[str]] = {}
for _word, _token in FUZZY.items():
    _SKELETONS.setdefault(skeleton(_word), set()).add(_token)
for _sk in ('यतप', 'यतब', 'यतयप'):          # यूट्टूप / यूट्टुप / यूट्यूप: Whisper's usual YouTube spellings
    _SKELETONS.setdefault(_sk, set()).add('youtube')


def sound_alike(word: str) -> str | None:
    """Roman command token for a misheard Devanagari word, or None."""
    if word in ALIASES:
        return ALIASES[word]
    if word in KEEP:
        return None
    sk = skeleton(word)
    if len(sk) < 2:
        return None
    exact = _SKELETONS.get(sk)
    if exact:
        return next(iter(exact)) if len(exact) == 1 else None
    if len(sk) >= 3:  # one sound may differ: long words, or आवाज़ (said "अवास"); short ones collide ("करोगी")
        near = set().union(*[t for k, t in _SKELETONS.items()
                             if (len(k) >= 4 or k in _NEAR3) and _distance(sk, k) == 1] or [set()])
        if len(near) == 1:
            return near.pop()
    return None


def _map_words(words: list[str]) -> list[str]:
    out, i = [], 0
    while i < len(words):
        w = words[i]
        if w in DEVANAGARI or not any('ऀ' <= c <= 'ॿ' for c in w):
            out.append(DEVANAGARI.get(w, w)); i += 1
            continue
        # two misheard halves of one word: "नोट पेर" -> नोटपैड
        if i + 1 < len(words) and words[i + 1] not in DEVANAGARI:
            joined = sound_alike(w + words[i + 1])
            if joined and joined in TWO_PART_OK:
                out.append(joined); i += 2
                continue
        out.append(sound_alike(w) or w); i += 1
    return out


TWO_PART_OK = {'notepad', 'youtube', 'whatsapp', 'calculator', 'downloads', 'documents', 'screenshot', 'chatgpt',
               'github', 'explorer', 'settings'}


def normalize(text: str) -> str:
    text = text.casefold()
    text = re.sub(r'[।|,.!?;:"\'“”‘’()\[\]-]', ' ', text)
    words = _map_words(text.split())
    t = ' '.join(words)
    t = t.replace('vs code', 'vscode').replace('visual studio code', 'vscode').replace('task manager', 'taskmanager')
    t = t.replace('file explorer', 'explorer').replace('you tube', 'youtube').replace('what s app', 'whatsapp')
    t = t.replace('chat gpt', 'chatgpt').replace('git hub', 'github')
    return ' '.join(t.split())


def _query(text: str, drop: set[str]) -> str:
    """Search words in the user's ORIGINAL spelling, minus command words (compared in normalized form)."""
    raw = re.sub(r'[।|,.!?;:"\'“”‘’()\[\]-]', ' ', text.casefold()).split()
    keep = [w for w in raw if (DEVANAGARI.get(w) or sound_alike(w) or w) not in drop]
    return ' '.join(keep)


def _has(words: list[str], options) -> str | None:
    for w in words:
        if w in options:
            return w
    return None


def match(text: str) -> Intent | None:
    t = normalize(text)
    if not t:
        return None
    words = t.split()
    ws = set(words)

    # sleep / wake / stop speaking
    if (re.search(r'\b(chup ho jao|chup raho|so jao|sleep mode|go to sleep|sleep)\b', t) or t in ('chup', 'band ho jao')
            or ('chup' in ws and len(words) <= 4)):
        return Intent('sleep', reply='ठीक है, मैं चुप हो जाती हूँ। बुलाना हो तो सिल्वी बोलिए।')
    if t in ('ruko', 'bas', 'stop', 'bas karo', 'ruk jao'):
        return Intent('stop_speaking')

    # media / volume
    if 'volume' in ws or 'awaz' in ws or 'awaaz' in ws or 'sound' in ws:
        if ws & {'mute', 'band'}:
            return Intent('volume', 'mute', 'आवाज़ म्यूट कर दी।')
        if ws & {'down', 'kam', 'low', 'decrease', 'ghatao', 'dheema'}:
            return Intent('volume', 'down', 'आवाज़ कम कर दी।')
        if ws & {'up', 'badhao', 'high', 'increase', 'tez', 'zyada', 'full'}:
            return Intent('volume', 'up', 'आवाज़ बढ़ा दी।')
    if ws & {'mute'} and len(words) <= 3:
        return Intent('volume', 'mute', 'म्यूट कर दिया।')
    if ws & {'unmute'}:
        return Intent('volume', 'mute', 'अनम्यूट कर दिया।')

    # play something on YouTube: "youtube pe arijit ke gaane chalao", "play kesariya on youtube"
    if 'youtube' in ws and ws & PLAY:
        query = _query(text, PLAY | {'youtube', 'pe', 'par', 'on', 'me', 'karo', 'do', 'please', 'ji'})
        if query:
            return Intent('youtube_search', query, 'जी, यूट्यूब पर चला रही हूँ।')
    if ws & {'song', 'gaana', 'gaane', 'gana'} and ws & PLAY:
        query = _query(text, PLAY | {'pe', 'par', 'on', 'karo', 'do', 'please', 'ji', 'koi', 'ek', 'song', 'gaana', 'gana'})
        return Intent('youtube_search', (query + ' songs').strip() if query else 'hindi songs', 'गाना चला रही हूँ।')
    if ws & {'pause', 'resume'} or t in ('play', 'gaana roko', 'song roko'):
        return Intent('media', 'playpause', 'ठीक है।')
    if ws & {'next'} and ws & {'song', 'gaana', 'video', 'track', 'next'} and len(words) <= 4:
        return Intent('media', 'next', 'अगला।')
    if ws & {'previous'} and len(words) <= 4:
        return Intent('media', 'previous', 'पिछला।')

    # web search: "google pe python search karo", "search weather in delhi"
    if ws & {'search', 'dhundo', 'khojo'}:
        query = _query(text, {'search', 'dhundo', 'khojo', 'google', 'pe', 'par', 'on', 'karo',
                              'do', 'for', 'please', 'ji', 'me', 'web'})
        if query:
            return Intent('google_search', query, 'जी, सर्च कर रही हूँ।')

    # time / date
    if ws & {'time', 'baje', 'samay'} and (ws & {'kya', 'kitne', 'what', 'hua', 'batao', 'bata'} or t == 'time'):
        return Intent('time')
    if ws & {'date', 'tarikh', 'tareekh'} or (ws & {'aaj'} and ws & {'day', 'din'}):
        return Intent('date')

    # screenshot / lock
    if 'screenshot' in ws:
        return Intent('screenshot', reply='स्क्रीनशॉट ले लिया।')
    if 'lock' in ws and (ws & {'screen', 'computer', 'laptop', 'pc', 'karo', 'do'} or len(words) <= 2):
        return Intent('lock', reply='लॉक कर रही हूँ।')

    # open folder / app / site
    opener = _has(words, OPEN)
    folder = _has(words, FOLDERS)
    if folder and (opener or 'folder' in ws or len(words) <= 2):
        name = FOLDERS[folder]
        return Intent('open_folder', name, f'{NAMES_SPOKEN[name]} खोल दिया।')
    app = _has(words, APPS)
    site = _has(words, SITES)
    if site and (opener or len(words) <= 2):
        return Intent('open_site', SITES[site], f'{NAMES_SPOKEN[SITES[site]]} खोल दिया।')
    if app and (opener or len(words) <= 2):
        return Intent('open_app', APPS[app], f'{NAMES_SPOKEN[APPS[app]]} खोल दिया।')
    return None


def fixed_replies() -> list[str]:
    """Every fixed sentence SILVI says after a command: voiced once in advance, so replies are instant."""
    out = ['ठीक है, मैं चुप हो जाती हूँ। बुलाना हो तो सिल्वी बोलिए।', 'आवाज़ म्यूट कर दी।', 'आवाज़ कम कर दी।',
           'आवाज़ बढ़ा दी।', 'म्यूट कर दिया।', 'अनम्यूट कर दिया।', 'जी, यूट्यूब पर चला रही हूँ।', 'गाना चला रही हूँ।',
           'ठीक है।', 'अगला।', 'पिछला।', 'जी, सर्च कर रही हूँ।', 'स्क्रीनशॉट ले लिया।', 'लॉक कर रही हूँ।']
    out += [f'{spoken} खोल दिया।' for spoken in NAMES_SPOKEN.values()]
    return out
