"""Which Gemini Live models work with this key? Writes e2e_logs/live_probe.txt (never prints the key)."""
from __future__ import annotations
import asyncio
import time
from pathlib import Path

from .live import read_key

OUT = Path(__file__).resolve().parent.parent / 'e2e_logs' / 'live_probe.txt'


async def probe(client, model, say, config=None, label=''):
    t = time.perf_counter()
    try:
        async with client.aio.live.connect(model=model, config=config or {'response_modalities': ['AUDIO']}) as s:
            await s.send_client_content(turns={'role': 'user', 'parts': [{'text': 'नमस्ते, एक लाइन में हिंदी में जवाब दो।'}]})
            first, total = None, 0
            async for m in s.receive():
                if m.data:
                    first = first or (time.perf_counter() - t)
                    total += len(m.data)
                if m.server_content and m.server_content.turn_complete:
                    break
            say(f'OK   {model} {label}: first audio {first and round(first * 1000)} ms, {total // 48000:.0f}s audio')
    except Exception as exc:  # noqa: BLE001
        say(f'FAIL {model} {label}: {str(exc)[:160]}')


async def main_async(say):
    from google import genai
    client = genai.Client(api_key=read_key(), http_options={'api_version': 'v1beta'})
    names = []
    try:
        async for m in await client.aio.models.list():
            acts = getattr(m, 'supported_actions', None) or []
            if 'bidiGenerateContent' in acts or 'live' in (m.name or '').lower():
                names.append(m.name.replace('models/', ''))
        say('live-capable models for this key: ' + ', '.join(names))
    except Exception as exc:  # noqa: BLE001
        say(f'list failed: {str(exc)[:160]}')
    import sys
    if '--configs' in sys.argv:
        from google.genai import types
        from .live import LiveBaba
        full = LiveBaba('x', echo_guard=False, player=object(), mic=object())._config()
        base = {'response_modalities': ['AUDIO']}
        variants = {
            'voice': dict(base, speech_config=full.speech_config),
            'system': dict(base, system_instruction=full.system_instruction),
            'functions': dict(base, tools=[full.tools[0]]),
            'google_search': dict(base, tools=[{'google_search': {}}]),
            'transcription': dict(base, input_audio_transcription=full.input_audio_transcription,
                                  output_audio_transcription=full.output_audio_transcription),
            'vad': dict(base, realtime_input_config=full.realtime_input_config),
            'resumption': dict(base, session_resumption=full.session_resumption),
            'compression': dict(base, context_window_compression=full.context_window_compression),
            'FULL': full,
        }
        for label, cfg in variants.items():
            await probe(client, 'gemini-3.8-live', say, cfg, label)
        return
    for model in dict.fromkeys(['gemini-3.8-live', 'gemini-3.1-flash-live-preview', *names]):
        await probe(client, model, say)


def main():
    OUT.parent.mkdir(exist_ok=True)
    f = OUT.open('w', encoding='utf-8')

    def say(msg):
        print(msg, flush=True)
        f.write(msg + '\n'); f.flush()
    asyncio.run(main_async(say))
    say('PROBE DONE')


if __name__ == '__main__':
    main()
