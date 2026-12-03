"""Banco voci: solo voci registrate con liberatoria firmata.

voices/<nome>/ref.wav       10–60 s di parlato pulito
voices/<nome>/ref.txt       trascrizione esatta (serve a Qwen3-TTS)
voices/<nome>/consent.json  {"name": "...", "signed": true, "date": "AAAA-MM-GG", "scope": "..."}
"""
from __future__ import annotations

import json
import logging
import random
from dataclasses import dataclass
from pathlib import Path

from .config import resolve

log = logging.getLogger("pulcinella.voices")


@dataclass
class Voice:
    name: str
    wav: Path
    text: str


class VoiceBank:
    def __init__(self, cfg: dict) -> None:
        v = cfg["voices"]
        self.mode = v["mode"]
        self.fixed = v.get("fixed")
        self.voices: list[Voice] = []
        root = resolve(v["dir"])
        for d in sorted(p for p in root.glob("*") if p.is_dir()):
            wav, consent = d / "ref.wav", d / "consent.json"
            if not wav.exists():
                continue
            try:
                ok = json.loads(consent.read_text(encoding="utf-8")).get("signed") is True
            except Exception:
                ok = False
            if not ok:
                log.warning("Voce '%s' ignorata: manca consent.json con signed=true", d.name)
                continue
            txt = (d / "ref.txt").read_text(encoding="utf-8").strip() if (d / "ref.txt").exists() else ""
            self.voices.append(Voice(d.name, wav, txt))
        log.info("Voci disponibili: %s", [x.name for x in self.voices] or "nessuna")
        self._last: Voice | None = None

    def next(self) -> Voice | None:
        if not self.voices:
            return None
        if self.mode == "fixed":
            return next((x for x in self.voices if x.name == self.fixed), self.voices[0])
        pool = [x for x in self.voices if x is not self._last] or self.voices
        self._last = random.choice(pool)
        return self._last
