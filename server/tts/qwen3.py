"""Qwen3-TTS (Alibaba, Apache-2.0): italiano, clonazione (Base) o voce descritta a parole (VoiceDesign).

API secondo il README di QwenLM/Qwen3-TTS (pacchetto `qwen-tts`): se cambia, adattare qui.
"""
from __future__ import annotations

import logging

import numpy as np

from ..voices import VoiceBank
from . import pick_device

log = logging.getLogger("pulcinella.tts")

_STYLE = {
    "calmo": "lento, calmo, con pause",
    "tagliente": "secco, tagliente, ironico",
    "sussurrato": "sussurrato, intimo, stanco",
}


class Qwen3TTS:
    def __init__(self, cfg: dict) -> None:
        import torch
        from qwen_tts import Qwen3TTSModel

        q = cfg["tts"]["qwen3"]
        device = pick_device(cfg["tts"]["device"])
        dmap = "cuda:0" if device == "cuda" else device
        want = q.get("dtype", "auto")
        if want == "auto":
            dtype = torch.bfloat16 if device == "cuda" else torch.float32
        else:
            dtype = getattr(torch, want)  # bfloat16 su CPU: metà memoria, più lento
        self.design_prompt = q["design_prompt"]
        self.has_voices = bool(VoiceBank(cfg).voices)
        name = q["model"] if self.has_voices else q["design_model"]
        log.info("Qwen3-TTS %s su %s", name, device)
        self.model = Qwen3TTSModel.from_pretrained(name, device_map=dmap, dtype=dtype)
        self.sample_rate = 24000
        self._prompts: dict[str, object] = {}

    def synth(self, text: str, style: str, voice=None) -> np.ndarray:
        if voice is not None and self.has_voices:
            if voice.name not in self._prompts:
                self._prompts[voice.name] = self.model.create_voice_clone_prompt(
                    ref_audio=str(voice.wav), ref_text=voice.text or None, x_vector_only_mode=not voice.text
                )
            wavs, sr = self.model.generate_voice_clone(
                text=text, language="Italian", voice_clone_prompt=self._prompts[voice.name]
            )
        else:
            wavs, sr = self.model.generate_voice_design(
                text=text, language="Italian", instruct=f"{self.design_prompt} Stile: {_STYLE.get(style, '')}."
            )
        self.sample_rate = int(sr)
        return np.asarray(wavs[0], dtype=np.float32).reshape(-1)
