"""The assistant loop: listen -> understand -> act/answer -> speak. Always listening, no wake word.

- Instant commands (open Chrome, YouTube song, volume, time...) skip the AI model entirely.
- Everything else goes to Ollama; its answer is spoken sentence by sentence while it is still writing.
- While BABA speaks, the mic is muted (a laptop has no echo cancellation; otherwise she would hear herself).
- "chup ho jao" = sleep: she keeps listening but only answers to "baba" / "jarvis" / "uth jao".
"""
from __future__ import annotations
import inspect
import logging
import queue
import threading
import time

from . import actions as actions_module
from .intents import match, normalize

log = logging.getLogger('baba')

WAKE_REPLY = 'जी, बोलिए।'
SORRY_BRAIN = 'माफ़ कीजिए, अभी मेरा दिमाग़ जवाब नहीं दे रहा।'
THINKING = 'एक सेकंड...'
LOOKING = 'जी, देखती हूँ...'
FILLER_AFTER_S = 1.6   # say "एक सेकंड" if the answer has not started by then


class Speaker:
    """Two-stage pipeline: synthesize the next sentence while the current one is playing."""
    def __init__(self, tts, player, mic=None, on_state=None):
        self.tts, self.player, self.mic = tts, player, mic
        self.on_state = on_state or (lambda s: None)
        self._texts: queue.Queue = queue.Queue()
        self._audio: queue.Queue = queue.Queue(maxsize=2)
        self._busy = threading.Event()
        self._pending = 0
        self._lock = threading.Lock()
        self.first_sound_at: float | None = None
        self._generation = 0
        threading.Thread(target=self._synth_loop, name='baba-tts', daemon=True).start()
        threading.Thread(target=self._play_loop, name='baba-play', daemon=True).start()

    @property
    def busy(self) -> bool:
        return self._busy.is_set()

    def say(self, text: str):
        if not text.strip():
            return
        with self._lock:
            self._pending += 1
            self._busy.set()
            if self.mic is not None:
                self.mic.muted.set()
        self._texts.put((self._generation, text))

    def stop(self):
        """Cut speech now (hotkey / 'ruko')."""
        self._generation += 1
        self.player.stop()
        for q in (self._texts, self._audio):
            while not q.empty():
                try:
                    q.get_nowait()
                    self._done()
                except queue.Empty:
                    break

    def _done(self):
        with self._lock:
            self._pending = max(0, self._pending - 1)
            if self._pending == 0:
                if self.mic is not None:
                    time.sleep(0.25)       # let the speaker's echo die out
                    self.mic.drain()
                    self.mic.muted.clear()
                self._busy.clear()         # only "free" once the mic is really listening again
                self.on_state('listening')

    def wait(self, timeout: float = 60) -> bool:
        end = time.monotonic() + timeout
        while self.busy and time.monotonic() < end:
            time.sleep(0.02)
        return not self.busy

    def _synth_loop(self):
        while True:
            gen, text = self._texts.get()
            if gen != self._generation:
                self._done()
                continue
            try:
                samples, rate, ms = self.tts.synth(text)
                log.info('tts %.0f ms for %r', ms, text[:60])
                self._audio.put((gen, samples, rate))
            except Exception as exc:  # noqa: BLE001
                log.error('TTS failed: %s', exc)
                self._done()

    def _play_loop(self):
        while True:
            gen, samples, rate = self._audio.get()
            try:
                if gen == self._generation:
                    self.on_state('speaking')
                    if self.first_sound_at is None:
                        self.first_sound_at = time.perf_counter()
                    self.player.play(samples, rate)
            except Exception as exc:  # noqa: BLE001
                log.error('Playback failed: %s', exc)
            finally:
                self._done()


class Assistant:
    def __init__(self, cfg: dict, stt, speaker: Speaker, brain, run_action=actions_module.run, on_state=None):
        self.cfg, self.stt, self.speaker, self.brain = cfg, stt, speaker, brain
        self.run_action = run_action
        self.on_state = on_state or (lambda s: None)
        self.sleeping = False
        self.last_turn: dict = {}
        self._wake_words = [normalize(w) for w in cfg.get('wake_words', [])]

    # ---- one utterance -------------------------------------------------
    def handle_audio(self, pcm16, speech_end: float | None = None) -> dict:
        speech_end = speech_end or time.perf_counter()
        text, stt_ms = self.stt.transcribe(pcm16)
        turn = self.handle_text(text, speech_end=speech_end)
        turn['stt_ms'] = round(stt_ms)
        return turn

    def handle_text(self, text: str, speech_end: float | None = None) -> dict:
        speech_end = speech_end or time.perf_counter()
        self.speaker.first_sound_at = None
        turn = {'heard': text, 'route': 'ignored', 'reply': ''}
        if not text:
            return self._finish(turn, speech_end)
        log.info('heard: %s', text)
        norm = normalize(text)
        if self.sleeping:
            if any(w and w in norm for w in self._wake_words):
                self.sleeping = False
                self.on_state('listening')
                turn.update(route='wake', reply=WAKE_REPLY)
                self.speaker.say(WAKE_REPLY)
            return self._finish(turn, speech_end)
        intent = match(text)
        if intent:
            turn['route'] = 'instant:' + intent.action
            if intent.action == 'sleep':
                self.speaker.say(intent.reply)
                self.sleeping = True
                self.on_state('sleeping')
                turn['reply'] = intent.reply
            elif intent.action == 'stop_speaking':
                self.speaker.stop()
            else:
                ok, reply = self.run_action(intent.action, intent.arg, intent.reply)
                turn.update(ok=ok, reply=reply)
                self.speaker.say(reply)
            return self._finish(turn, speech_end)
        # conversation / anything else -> the AI model
        if len(norm.split()) <= 3 and any(w and w in norm for w in self._wake_words):
            turn.update(route='wake', reply=WAKE_REPLY)   # just "बाबा": answer like a person would
            self.speaker.say(WAKE_REPLY)
            return self._finish(turn, speech_end)
        if len(norm.split()) < 2:
            # always listening: a lone word is usually a fragment from the room/TV ("अगर" was heard on the
            # laptop and BABA started talking). Real questions have at least two words.
            turn['route'] = 'ignored-short'
            return self._finish(turn, speech_end)
        self.on_state('thinking')
        turn['route'] = 'ai'
        spoken: list[str] = []
        said_wait = threading.Event()

        def on_sentence(sentence: str):
            said_wait.set()
            spoken.append(sentence)
            self.speaker.say(sentence)

        def on_progress(kind: str):
            # Claude is searching / reading: tell the user instead of going silent
            if not said_wait.is_set():
                said_wait.set()
                self.speaker.say(LOOKING)

        def filler():
            if not said_wait.wait(FILLER_AFTER_S):
                said_wait.set()
                self.speaker.say(THINKING)
        threading.Thread(target=filler, daemon=True).start()
        try:
            if 'on_progress' in inspect.signature(self.brain.reply).parameters:
                result = self.brain.reply(text, on_sentence, on_progress=on_progress)
            else:  # the local model has no progress updates
                result = self.brain.reply(text, on_sentence)
        except Exception as exc:  # noqa: BLE001
            said_wait.set()
            log.error('AI failed: %s', exc)
            self.speaker.say(SORRY_BRAIN)
            turn.update(route='ai-error', reply=SORRY_BRAIN, error=str(exc)[:200])
            return self._finish(turn, speech_end)
        said_wait.set()
        turn['ai_first_sentence_ms'] = round(result.get('first_sentence_ms') or 0)
        turn['brain'] = getattr(self.brain, 'last_source', 'local')
        actions = result.get('actions') or ([result['action']] if result.get('action') else [])
        replies = []
        for name, arg in actions:
            ok, reply = self.run_action(name, arg, '' if spoken else 'ठीक है, हो गया।')
            if name in ('time', 'date') or not ok or (reply and not spoken):
                replies.append(reply)
            turn.setdefault('actions', []).append((name, arg, ok))
        for reply in replies:
            if reply:
                self.speaker.say(reply)
        if actions:
            turn['route'] = 'ai-action:' + ','.join(a[0] for a in actions)
        turn['reply'] = ' '.join(spoken + replies)
        return self._finish(turn, speech_end)

    def _finish(self, turn: dict, speech_end: float) -> dict:
        turn['decided_ms'] = round((time.perf_counter() - speech_end) * 1000)
        self.last_turn = turn
        return turn

    # ---- main loop -------------------------------------------------------
    def listen_forever(self, mic, segmenter, stop_event: threading.Event):
        mic.start()
        self.on_state('listening')
        log.info('BABA is listening')
        try:
            while not stop_event.is_set():
                try:
                    chunk = mic.queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                if self.speaker.busy:
                    segmenter.reset()
                    continue
                for utterance in segmenter.feed(chunk):
                    end = time.perf_counter()
                    turn = self.handle_audio(utterance, speech_end=end)
                    if turn['route'] != 'ignored':
                        self.speaker.wait(0.0)
                        log.info('turn: %s', turn)
                        threading.Thread(target=self._log_first_sound, args=(turn, end), daemon=True).start()
                    segmenter.reset()
        finally:
            mic.stop()

    def _log_first_sound(self, turn: dict, end: float):
        for _ in range(300):
            if self.speaker.first_sound_at:
                log.info('latency: speech end -> first sound %.0f ms (stt %s ms, route %s)',
                         (self.speaker.first_sound_at - end) * 1000, turn.get('stt_ms'), turn['route'])
                return
            time.sleep(0.05)
