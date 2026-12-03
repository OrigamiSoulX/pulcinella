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
    """Silero VAD v6 in ONNX (il file è incluso in faster-whisper): niente PyTorch, gira anche su Raspberry."""

    CONTEXT = 64

    def __init__(self) -> None:
        import onnxruntime as ort
        from pathlib import Path

        import faster_whisper

        path = Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"], sess_options=opts)
        self.reset()

    def __call__(self, frame: np.ndarray) -> float:
        x = np.concatenate([self.context, frame.astype(np.float32)])[None, :]
        prob, self.h, self.c = self.session.run(None, {"input": x, "h": self.h, "c": self.c})
        self.context = frame[-self.CONTEXT :].astype(np.float32)
        return float(np.asarray(prob).reshape(-1)[0])

    def reset(self) -> None:
        self.h = np.zeros((1, 1, 128), np.float32)
        self.c = np.zeros((1, 1, 128), np.float32)
        self.context = np.zeros(self.CONTEXT, np.float32)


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
        self.prompt = s.get("prompt") or None

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
            initial_prompt=self.prompt,
        )
        return " ".join(s.text.strip() for s in segments).strip()


def make_stt(cfg: dict):
    return MockSTT() if cfg["stt"]["engine"] == "mock" else WhisperSTT(cfg)
