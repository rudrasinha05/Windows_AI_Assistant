import sys, time
sys.path.insert(0, '.')
from baba5.stt import cuda_ready
ok, why = cuda_ready()
from baba5.config import MODELS
from faster_whisper import WhisperModel
out = open('reel_transcript.txt', 'w', encoding='utf-8')
for name, lang in (('large-v3-turbo', None), ('large-v3-turbo', 'en')):
    m = WhisperModel(name, device='cuda' if ok else 'cpu', compute_type='int8_float16' if ok else 'int8',
                     download_root=str(MODELS / 'whisper'), local_files_only=True)
    seg, info = m.transcribe('reel_audio.wav', language=lang, beam_size=5, vad_filter=True)
    out.write(f'=== {name} lang={info.language} ({info.language_probability:.2f})\n')
    for s in seg:
        out.write(f'[{s.start:5.1f}] {s.text.strip()}\n'); out.flush()
    del m
out.write('DONE\n')
