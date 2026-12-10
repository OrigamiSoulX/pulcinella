"""Ascolta i preset della voce-fantasma su una registrazione qualsiasi.

    python scripts/voicefx_demo.py ingresso.wav cartella_uscita [--presets spettro fantasma rotto]

Divide il file in frasi (sui silenzi), applica ogni preset frase per frase come fa il sistema dal vivo
e scrive un file per preset più un confronto unico: originale, poi i preset uno dopo l'altro.
"""
from __future__ import annotations

import argparse
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server import voicefx  # noqa: E402

STYLES = ["calmo", "tagliente", "sussurrato"]


def read(path: Path) -> tuple[int, np.ndarray]:
    with wave.open(str(path)) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    return sr, a.reshape(-1, ch).mean(axis=1)


def write(path: Path, sr: int, a: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())


def split(a: np.ndarray, sr: int, gap_s: float = 0.5) -> list[np.ndarray]:
    hop = int(sr * 0.02)
    env = np.array([np.abs(a[i : i + hop]).max() for i in range(0, len(a), hop)])
    loud = env > 0.02 * env.max()
    parts, start, quiet = [], None, 0
    for i, v in enumerate(loud):
        if v:
            if start is None:
                start = i
            quiet = 0
        elif start is not None:
            quiet += 1
            if quiet * hop >= gap_s * sr:
                parts.append(a[start * hop : (i - quiet + 1) * hop])
                start, quiet = None, 0
    if start is not None:
        parts.append(a[start * hop :])
    return [p for p in parts if len(p) > sr * 0.3]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("out")
    ap.add_argument("--presets", nargs="+", default=["spettro", "fantasma", "rotto"])
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sr, audio = read(Path(a.input))
    sentences = split(audio, sr)
    print(f"{len(sentences)} frasi")
    gap = np.zeros(int(sr * 0.7), np.float32)
    big = np.zeros(int(sr * 1.5), np.float32)
    compare = [audio / (np.abs(audio).max() + 1e-9) * 0.9, big]
    for preset in a.presets:
        t = time.time()
        parts = []
        for i, s in enumerate(sentences):
            y, glitches = voicefx.apply(s, sr, preset, STYLES[i % 3], seed=i)
            parts += [y, gap]
        y = np.concatenate(parts)
        write(out / f"voce-{preset}.wav", sr, y)
        compare += [y, big]
        print(f"{preset}: {len(y) / sr:.1f} s (calcolo {time.time() - t:.1f} s)")
    write(out / "voce-confronto.wav", sr, np.concatenate(compare))


if __name__ == "__main__":
    main()
