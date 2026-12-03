"""Chatterbox Multilingual (Resemble AI, MIT): italiano, clonazione da riferimento, controllo espressività."""
from __future__ import annotations

import logging

import numpy as np

from . import pick_device

log = logging.getLogger("pulcinella.tts")

# spostamenti di espressività per stile
_STYLE = {"calmo": (-0.1, 0.05), "tagliente": (0.15, -0.05), "sussurrato": (-0.25, 0.1)}


class ChatterboxTTS:
    def __init__(self, cfg: dict) -> None:
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        device = pick_device(cfg["tts"]["device"])
        log.info("Chatterbox Multilingual su %s", device)
        self.model = ChatterboxMultilingualTTS.from_pretrained(device=device)
        self.sample_rate = int(self.model.sr)
        c = cfg["tts"]["chatterbox"]
        self.exag, self.cfgw = float(c["exaggeration"]), float(c["cfg_weight"])

    def synth(self, text: str, style: str, voice=None) -> np.ndarray:
        de, dc = _STYLE.get(style, (0, 0))
        kw = {}
        if voice is not None:
            kw["audio_prompt_path"] = str(voice.wav)
        wav = self.model.generate(
            text,
            language_id="it",
            exaggeration=float(np.clip(self.exag + de, 0.25, 1.5)),
            cfg_weight=float(np.clip(self.cfgw + dc, 0.1, 1.0)),
            **kw,
        )
        return wav.squeeze().detach().cpu().numpy().astype(np.float32)
