"""Voce: motori intercambiabili. Ogni motore espone sample_rate e synth(text, style, voice) -> float32 mono."""
from __future__ import annotations

import logging

log = logging.getLogger("pulcinella.tts")

STYLES = ("calmo", "tagliente", "sussurrato")


def pick_device(want: str) -> str:
    if want != "auto":
        return want
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def make_tts(cfg: dict):
    engine = cfg["tts"]["engine"]
    if engine == "mock":
        from .mock import MockTTS

        return MockTTS()
    if engine == "piper":
        from .piper import PiperTTS

        return PiperTTS(cfg)
    if engine == "chatterbox":
        from .chatterbox import ChatterboxTTS

        return ChatterboxTTS(cfg)
    if engine == "qwen3":
        from .qwen3 import Qwen3TTS

        return Qwen3TTS(cfg)
    raise ValueError(f"motore TTS sconosciuto: {engine}")
