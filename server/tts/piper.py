"""Piper: voce italiana leggera su CPU (anche Raspberry Pi). Poco espressiva, utile come ripiego."""
from __future__ import annotations

import numpy as np

from ..config import resolve

_SPEED = {"calmo": 1.1, "tagliente": 0.95, "sussurrato": 1.2}


class PiperTTS:
    def __init__(self, cfg: dict) -> None:
        try:
            from piper_tts import PiperVoice  # nome nuovo del pacchetto
        except ImportError:
            from piper import PiperVoice

        self.voice = PiperVoice.load(str(resolve(cfg["tts"]["piper"]["model"])))
        self.sample_rate = int(self.voice.config.sample_rate)

    def synth(self, text: str, style: str, voice=None) -> np.ndarray:
        try:
            try:
                from piper_tts import SynthesisConfig
            except ImportError:
                from piper import SynthesisConfig

            conf = SynthesisConfig(length_scale=_SPEED.get(style, 1.0))
            chunks = [c.audio_float_array for c in self.voice.synthesize(text, syn_config=conf)]
            return np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(1, np.float32)
        except ImportError:  # piper-tts < 1.3
            raw = b"".join(self.voice.synthesize_stream_raw(text, length_scale=_SPEED.get(style, 1.0)))
            return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
