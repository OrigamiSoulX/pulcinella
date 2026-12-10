"""Il flusso di coscienza: ascolta, interrompe, risponde, poi riprende a parlare da sola.

Stati: idle (pensa per conto suo) -> listening (qualcuno parla) -> thinking -> speaking -> idle ...
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import struct
import time
import wave
from collections import deque
from difflib import SequenceMatcher
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

import numpy as np

from .config import resolve
from .llm import clean, sentences
from .news import News
from .persona import PRESENCE_PROMPT, monologue_instruction, system_prompt
from .stt import FRAME, SR, make_vad
from . import voicefx
from .voices import VoiceBank

log = logging.getLogger("pulcinella.flow")

FRAME_MS = FRAME * 1000 // SR
PREROLL_FRAMES = 32  # ~1 s: mentre parla la soglia anti-eco ritarda il rilevamento, non si perde l'inizio
MAX_UTTERANCE_S = 20
SYLLABLE_GAP_MS = 160
# frasi che Whisper "allucina" sul silenzio in italiano
def _norm(s: str) -> str:
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in s).split())


def _similar(a: str, b: str) -> bool:
    return bool(a) and bool(b) and (a in b or SequenceMatcher(None, a, b).ratio() > 0.75)


def _negated(s: str) -> bool:
    return bool({"non", "mai"} & set(s.split()))


def _echo(said: str, heard: str) -> bool:
    """Pulcinella che ripete il visitatore. Una negazione ("Non è la città più bella...") non è un'eco."""
    if not said or not heard:
        return False
    r = SequenceMatcher(None, said, heard).ratio()
    return r >= 0.95 or (r >= 0.8 and _negated(said) == _negated(heard))


HALLUCINATIONS = ("sottotitoli", "amara.org", "qtss", "grazie per la visione", "iscriviti", "grazie a tutti")


def load_wav(path: Path) -> tuple[int, np.ndarray]:
    with wave.open(str(path)) as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"{path.name}: serve un WAV PCM 16 bit")
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    return sr, a.reshape(-1, ch).mean(axis=1)


@dataclass
class Engines:
    cfg: dict
    stt: object
    llm: object
    tts: object
    voices: VoiceBank
    news: News
    hums: list[tuple[int, np.ndarray]] = field(default_factory=list)
    stt_pool: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(1, "stt"))
    tts_pool: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(1, "tts"))

    def ghost(self, sr: int, audio: np.ndarray, style: str) -> tuple[np.ndarray, list[float]]:
        """Passa la voce nella catena "fantasma" (preset in config: voicefx.preset)."""
        fx = self.cfg.get("voicefx") or {}
        return voicefx.apply(audio, sr, fx.get("preset", "nessuno"), style,
                             seed=random.randrange(1 << 30), overrides=fx.get("params"))

    def speak(self, text: str, style: str, voice) -> tuple[int, np.ndarray, list[float]]:
        audio = self.tts.synth(text, style, voice)
        sr = self.tts.sample_rate
        return (sr, *self.ghost(sr, audio, style))

    def load_hums(self) -> None:
        for p in sorted(resolve("clips/hum").glob("*.wav")):
            try:
                self.hums.append(load_wav(p))
            except Exception as e:
                log.warning("clip %s ignorata: %s", p.name, e)


class Recorder:
    """Con PULCINELLA_RECORD=<cartella> salva eventi e voce di ogni sessione (per video di documentazione)."""

    def __init__(self, root: Path) -> None:
        self.dir = root / time.strftime("%Y%m%d-%H%M%S")
        self.dir.mkdir(parents=True, exist_ok=True)
        self.t0 = time.time()
        self.n = 0
        self.event({"type": "session_start", "wall": self.t0})

    @classmethod
    def from_env(cls) -> "Recorder | None":
        d = os.environ.get("PULCINELLA_RECORD")
        return cls(Path(d)) if d else None

    def event(self, msg: dict) -> None:
        with open(self.dir / "events.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time() - self.t0, 3), **msg}, ensure_ascii=False) + "\n")

    def audio(self, sr: int, gen: int, pcm: bytes) -> None:
        self.n += 1
        name = f"{self.n:04d}.wav"
        with wave.open(str(self.dir / name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm)
        self.event({"type": "audio", "file": name, "gen": gen, "sr": sr, "dur": round(len(pcm) / 2 / sr, 3)})


SendJson = Callable[[dict], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]


class Session:
    def __init__(self, eng: Engines, send_json: SendJson, send_bytes: SendBytes) -> None:
        self.eng, self.cfg = eng, eng.cfg
        self.send_json, self.send_bytes = send_json, send_bytes
        self.vad = make_vad(self.cfg)
        self.state = "idle"
        self.history: list[dict] = []
        self.gen = 0  # id della risposta corrente: l'audio vecchio viene scartato dal browser
        self.task: asyncio.Task | None = None
        self.idle_task: asyncio.Task | None = None
        self.done_task: asyncio.Task | None = None
        self.generating = False
        # ascolto
        self.residual = np.zeros(0, np.float32)
        self.preroll: deque[np.ndarray] = deque(maxlen=PREROLL_FRAMES)
        self.in_utt = False
        self.utt: list[np.ndarray] = []
        self.voiced_ms = 0
        self.silence_ms = 0
        self.rec = Recorder.from_env()
        self.said: deque[str] = deque(maxlen=40)  # frasi già dette: niente ripetizioni
        self.heard = ""  # pezzo di frase dell'utente in attesa (ha fatto una pausa e ha ripreso)
        self.play_end = 0.0  # stima di quando il browser finisce di suonare la voce in coda

    # ---- ciclo di vita -------------------------------------------------
    async def start(self) -> None:
        await self.set_state("idle")
        self.arm_idle(self.cfg["flow"]["first_idle_s"])

    def close(self) -> None:
        for t in (self.task, self.idle_task, self.done_task):
            if t:
                t.cancel()

    async def _emit(self, msg: dict) -> None:
        if self.rec:
            self.rec.event(msg)
        await self.send_json(msg)

    async def set_state(self, s: str) -> None:
        if s != self.state:
            log.debug("stato %s -> %s", self.state, s)
        self.state = s
        await self._emit({"type": "state", "state": s})

    def arm_idle(self, seconds: float | None = None) -> None:
        f = self.cfg["flow"]
        delay = seconds if seconds is not None else random.uniform(f["idle_min_s"], f["idle_max_s"])
        if self.idle_task:
            self.idle_task.cancel()

        async def wait():
            await asyncio.sleep(delay)
            if self.state == "idle" and not self.in_utt:
                self.respond("monologue")

        self.idle_task = asyncio.create_task(wait())

    # ---- ascolto ---------------------------------------------------------
    async def on_audio(self, pcm16: bytes) -> None:
        x = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768
        buf = np.concatenate([self.residual, x])
        n = len(buf) // FRAME
        self.residual = buf[n * FRAME :]
        for i in range(n):
            await self._frame(buf[i * FRAME : (i + 1) * FRAME])

    async def _frame(self, frame: np.ndarray) -> None:
        v = self.cfg["vad"]
        busy = self.state in ("thinking", "speaking")
        thr = v["threshold_while_speaking"] if busy else v["threshold"]
        min_ms = v["min_speech_ms_while_speaking"] if busy else v["min_speech_ms"]
        voiced = self.vad(frame) >= thr

        if voiced:
            self.voiced_ms += FRAME_MS
            self.silence_ms = 0
        else:
            self.silence_ms += FRAME_MS
            # le pause brevi tra sillabe non azzerano il conteggio
            if not self.in_utt and self.silence_ms > SYLLABLE_GAP_MS:
                self.voiced_ms = 0

        if not self.in_utt:
            self.preroll.append(frame)
            if self.voiced_ms >= min_ms:
                self.in_utt = True
                self.utt = list(self.preroll)
                if self.idle_task:
                    self.idle_task.cancel()
                if busy:
                    await self.barge_in()
                await self.set_state("listening")
            return

        self.utt.append(frame)
        too_long = len(self.utt) * FRAME_MS > MAX_UTTERANCE_S * 1000
        if self.silence_ms >= v["end_silence_ms"] or too_long:
            audio = np.concatenate(self.utt)
            self.in_utt, self.utt, self.voiced_ms, self.silence_ms = False, [], 0, 0
            self.preroll.clear()
            self.vad.reset()
            asyncio.create_task(self._handle_utterance(audio))

    async def _handle_utterance(self, audio: np.ndarray) -> None:
        loop = asyncio.get_running_loop()
        try:
            text = await loop.run_in_executor(self.eng.stt_pool, self.eng.stt.transcribe, audio)
        except Exception as e:
            log.exception("trascrizione fallita: %s", e)
            text = ""
        text = clean(f"{self.heard} {clean(text)}")
        if self.in_utt:  # ha ripreso a parlare dopo una pausa: questo pezzo si unisce al successivo
            self.heard = text
            return
        self.heard = ""
        if len(text) < 2 or any(h in text.lower() for h in HALLUCINATIONS):
            await self.set_state("idle")
            self.arm_idle()
            return
        log.info("utente: %s", text)
        await self._emit({"type": "caption", "who": "user", "text": text})
        self.history.append({"role": "user", "content": text})
        self.respond("reply")

    # ---- interruzione ---------------------------------------------------
    async def barge_in(self) -> None:
        log.info("interrotta")
        self.gen += 1
        self.generating = False
        if self.task:
            self.task.cancel()
        if self.done_task:
            self.done_task.cancel()
        self.play_end = 0.0
        await self._emit({"type": "stop", "gen": self.gen})

    async def on_message(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "played" and msg.get("gen") == self.gen and not self.generating:
            await self._finished()
        elif kind == "presence":
            await self.on_presence()

    async def on_presence(self) -> None:
        if self.state == "idle" and not self.in_utt:
            self.respond("presence")

    async def _finished(self) -> None:
        if self.done_task and self.done_task is not asyncio.current_task():
            self.done_task.cancel()
        if self.state in ("speaking", "thinking"):
            await self.set_state("idle")
            self.arm_idle()

    # ---- parola ---------------------------------------------------------
    def respond(self, kind: str) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
        if self.idle_task:
            self.idle_task.cancel()
        self.gen += 1
        self.task = asyncio.create_task(self._respond(self.gen, kind))

    async def _send_audio(self, gen: int, sr: int, audio: np.ndarray, glitches: list[float] = ()) -> float:
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        if self.rec:
            self.rec.audio(sr, gen, pcm)
        # pacchetto: sr, gen, n, n istanti di "nodo" (float32, per far sussultare il blob), PCM16
        head = struct.pack("<III", sr, gen, len(glitches)) + np.asarray(glitches, "<f4").tobytes()
        await self.send_bytes(head + pcm)
        # il browser suona le frasi in fila: questa parte quando finisce la precedente
        self.play_end = max(time.monotonic(), self.play_end) + len(audio) / sr
        return len(audio) / sr

    async def _respond(self, gen: int, kind: str) -> None:
        loop = asyncio.get_running_loop()
        self.generating = True
        await self.set_state("thinking")
        spoken: list[str] = []
        seconds = 0.0
        started = time.monotonic()
        try:
            if kind == "monologue" and self.eng.hums and random.random() < self.cfg["flow"]["hum_probability"]:
                sr, clip = random.choice(self.eng.hums)
                clip, glitches = await loop.run_in_executor(self.eng.tts_pool, self.eng.ghost, sr, clip, "sussurrato")
                await self.set_state("speaking")
                seconds = await self._send_audio(gen, sr, clip, glitches)
            else:
                voice = self.eng.voices.next()
                style = "tagliente" if kind == "reply" else random.choice(["calmo", "sussurrato"])
                n = self.cfg["llm"]["history_turns"] * 2
                messages = [{"role": "system", "content": system_prompt(self.eng.news.context())}, *self.history[-n:]]
                if kind == "monologue":
                    messages.append({"role": "user", "content": monologue_instruction()})
                elif kind == "presence":
                    messages.append({"role": "user", "content": f"[{PRESENCE_PROMPT}]"})
                limit = self.cfg["llm"].get("max_sentences", 4)
                last_user = next((_norm(m["content"]) for m in reversed(self.history) if m["role"] == "user"), "")
                async for s in sentences(self.eng.llm.stream(messages)):
                    if len(spoken) >= limit:  # i modelli piccoli non sempre rispettano "massimo tre frasi"
                        break
                    n = _norm(s)
                    # scarta l'eco della frase del visitatore e le frasi già dette
                    if (kind == "reply" and _echo(n, last_user)) or any(_similar(n, x) for x in self.said):
                        log.info("scartata (ripetizione): %s", s)
                        continue
                    self.said.append(n)
                    sr, audio, glitches = await loop.run_in_executor(self.eng.tts_pool, self.eng.speak, s, style, voice)
                    if gen != self.gen:
                        return
                    if not spoken:
                        log.info("prima voce dopo %.2f s", time.monotonic() - started)
                        await self.set_state("speaking")
                    spoken.append(s)
                    await self._emit({"type": "caption", "who": "ai", "text": s, "voice": voice.name if voice else None})
                    seconds += await self._send_audio(gen, sr, audio, glitches)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception("risposta fallita: %s", e)
        finally:
            if spoken:
                self.history.append({"role": "assistant", "content": " ".join(spoken)})
            if gen == self.gen:
                self.generating = False

        if gen != self.gen:
            return
        if seconds == 0:
            await self.set_state("idle")
            self.arm_idle()
            return

        # il browser segnala "played" a fine riproduzione; per sicurezza un timer di riserva
        remaining = self.play_end - time.monotonic() + 2.0

        async def fallback():
            await asyncio.sleep(max(1.0, remaining))
            if gen == self.gen:
                await self._finished()

        self.done_task = asyncio.create_task(fallback())
