"""Ascolto: VAD frame per frame + trascrizione a fine frase."""
from __future__ import annotations

import logging
import random

import numpy as np

log = logging.getLogger("pulcinella.stt")

SR = 16000
FRAME = 512  # 32 ms a 16 kHz (dimensione richiesta da Silero)


class EnergyVAD:
    """Ripiego senza torch: volume RMS. Basta per i test, non per la mostra."""

    def __call__(self, frame: np.ndarray) -> float:
        return float(np.sqrt(np.mean(frame * frame)))

    def reset(self) -> None:
        pass


class SileroVAD:
    def __init__(self) -> None:
        import torch
        from silero_vad import load_silero_vad

        self._torch = torch
        self.model = load_silero_vad(onnx=True)

    def __call__(self, frame: np.ndarray) -> float:
        return float(self.model(self._torch.from_numpy(frame), SR).item())

    def reset(self) -> None:
        self.model.reset_states()


def make_vad(cfg: dict):
    if cfg["vad"]["engine"] == "silero":
        try:
            return SileroVAD()
        except Exception as e:  # pacchetto mancante
            log.warning("Silero VAD non disponibile (%s): uso il VAD a energia", e)
            cfg["vad"]["engine"] = "energy"
            cfg["vad"]["threshold"] = 0.02
            cfg["vad"]["threshold_while_speaking"] = 0.06
    return EnergyVAD()


class MockSTT:
    PHRASES = [
        "Napoli è la città più bella del mondo",
        "ma tu chi sei?",
        "i turisti portano soldi, che male c'è",
        "che ne pensi della pizza?",
    ]

    def transcribe(self, audio: np.ndarray) -> str:
        return random.choice(self.PHRASES)


class WhisperSTT:
    def __init__(self, cfg: dict) -> None:
        from faster_whisper import WhisperModel

        s = cfg["stt"]
        device = s["device"]
        if device == "auto":
            try:
                import torch

                device = "cuda" if torch.cuda.is_available() else "cpu"
            except Exception:
                device = "cpu"
        compute = s["compute_type"]
        if compute == "auto":
            compute = "float16" if device == "cuda" else "int8"
        log.info("faster-whisper %s su %s (%s)", s["model"], device, compute)
        self.model = WhisperModel(s["model"], device=device, compute_type=compute)
        self.language = s["language"]

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio, language=self.language, beam_size=1, vad_filter=False, condition_on_previous_text=False
        )
        return " ".join(s.text.strip() for s in segments).strip()


def make_stt(cfg: dict):
    return MockSTT() if cfg["stt"]["engine"] == "mock" else WhisperSTT(cfg)
