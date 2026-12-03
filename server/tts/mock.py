"""Voce finta: un mormorio sintetico con sillabe, solo per sviluppare senza modelli."""
import numpy as np


class MockTTS:
    sample_rate = 24000

    def synth(self, text: str, style: str, voice=None) -> np.ndarray:
        sr = self.sample_rate
        n = int(sr * max(0.6, len(text) * 0.06))
        t = np.arange(n) / sr
        f0 = (110 if style == "sussurrato" else 140) * (1 + 0.08 * np.sin(2 * np.pi * 0.7 * t))
        phase = 2 * np.pi * np.cumsum(f0) / sr
        tone = sum(np.sin(k * phase) / k for k in range(1, 7))
        syll = np.clip(np.sin(2 * np.pi * 4.3 * t + 2 * np.sin(2 * np.pi * 0.9 * t)), 0, None) ** 1.5
        noise = np.random.default_rng(len(text)).normal(0, 0.15, n)
        fade = np.minimum(1, np.minimum(t, t[-1] - t) / 0.05)
        out = (0.25 * tone + noise * (0.6 if style == "sussurrato" else 0.2)) * syll * fade
        return (0.5 * out / (np.abs(out).max() + 1e-9)).astype(np.float32)
