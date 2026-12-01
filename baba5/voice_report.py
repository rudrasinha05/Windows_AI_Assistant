"""Reads BABA's log and reports how the voice behaved during a test window: real turns, interruptions,
likely echoes (she heard herself) and replies to stray fragments.

python -m baba5.voice_report 21:30            # from 21:30 to now (today's log)
python -m baba5.voice_report 21:30 21:40
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

LINE = re.compile(r'^(\d\d:\d\d:\d\d) (\w+) (\{.*\})\s*$')
FRAGMENT_WORDS = 2


def read(path: Path, start: str, end: str) -> list[tuple[str, str, dict]]:
    rows = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        m = LINE.match(line)
        if not m or not (start <= m.group(1) <= end):
            continue
        try:
            rows.append((m.group(1), m.group(2), ast.literal_eval(m.group(3))))
        except (ValueError, SyntaxError):
            continue
    return rows


def report(rows) -> str:
    starts = [d for _, k, d in rows if k == 'voice_start']
    barges = [d for d in starts if d.get('barge')]
    soon_after = [d for d in starts if not d.get('barge') and d.get('since_her', 99) < 1.5]
    interrupted = sum(1 for _, k, _ in rows if k == 'interrupted')
    users = [(t, d.get('text', '')) for t, k, d in rows if k == 'user']
    fragments = [(t, x) for t, x in users if len(x.split()) <= FRAGMENT_WORDS]
    babas = [(t, d.get('text', '')) for t, k, d in rows if k == 'baba']
    echo_words = []
    last_baba = ''
    for t, k, d in rows:
        if k == 'baba':
            last_baba = d.get('text', '')
        elif k == 'user':
            u = d.get('text', '').strip(' ?।.!')
            if u and len(u.split()) <= 3 and u in last_baba:
                echo_words.append((t, u))
    out = [
        f'Voice turns started: {len(starts)}',
        f'  started while she was talking (barge-in): {len(barges)}; Gemini actually stopped her: {interrupted}',
        f'  started < 1.5 s after she stopped (possible echo tail): {len(soon_after)}',
        f'What you said (as heard): {len(users)}; tiny fragments (1-2 words): {len(fragments)}',
        f'Her replies: {len(babas)}',
        f'Likely echo (you "said" words she had just said): {len(echo_words)} '
        + ', '.join(f'{t} "{w}"' for t, w in echo_words[:8]),
    ]
    if barges:
        out.append('Barge-ins: ' + ', '.join(f'rms {d["rms"]} vs echo {d["echo"]}' for d in barges[:8]))
    if fragments:
        out.append('Fragments: ' + ', '.join(f'{t} "{x}"' for t, x in fragments[:10]))
    return '\n'.join(out)


def main() -> int:
    from .config import LOGS
    start = sys.argv[1] if len(sys.argv) > 1 else '00:00'
    end = sys.argv[2] if len(sys.argv) > 2 else '99:99'
    start, end = (x if x.count(':') == 2 else x + ':00' for x in (start, end))
    print(report(read(LOGS / 'baba.log', start, end)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
