"""One-time downloads: Kokoro voice model (GitHub release) and Whisper (Hugging Face). python -m baba5.models"""
from __future__ import annotations
import sys
import urllib.request
from pathlib import Path

from .config import MODELS, load

KOKORO = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/'
SIZES = {'kokoro-v1.0.int8.onnx': 80_000_000, 'kokoro-v1.0.fp16.onnx': 160_000_000, 'kokoro-v1.0.onnx': 300_000_000,
         'voices-v1.0.bin': 25_000_000}


def fetch(url: str, target: Path, min_bytes: int):
    if target.is_file() and target.stat().st_size >= min_bytes:
        print(f'  already there: {target.name}')
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + '.part')
    print(f'  downloading {target.name} ...', flush=True)
    with urllib.request.urlopen(url, timeout=60) as resp, tmp.open('wb') as out:
        total = int(resp.headers.get('Content-Length') or 0)
        done = 0
        while True:
            block = resp.read(1 << 20)
            if not block:
                break
            out.write(block)
            done += len(block)
            if total:
                print(f'\r  {done * 100 // total:3d}%  {done >> 20} / {total >> 20} MB', end='', flush=True)
    print()
    if tmp.stat().st_size < min_bytes:
        tmp.unlink()
        raise RuntimeError(f'{target.name}: download incomplete')
    tmp.replace(target)


def main() -> int:
    cfg = load()
    print('Voice model (Kokoro):')
    for name in (cfg['tts_model'], cfg['tts_voices']):
        fetch(KOKORO + name, MODELS / name, int(SIZES.get(name, 1_000_000) * 0.9))
    print(f'Speech recognition model (Whisper {cfg["stt_model"]}):')
    from faster_whisper.utils import download_model
    path = download_model(cfg['stt_model'], cache_dir=str(MODELS / 'whisper'))
    print('  ready:', path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
