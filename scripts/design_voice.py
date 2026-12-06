"""Crea voci sintetiche di riferimento con Qwen3-TTS VoiceDesign (nessuna persona reale).

Uso (nell'ambiente dove è installato qwen-tts):
    python scripts/design_voice.py --name pulcinella-androgina --n 3
Ogni candidato finisce in voices/<name>-<k>/ (ref.wav, ref.txt, consent.json) e viene caricato
da server/voices.py come le voci registrate. Poi Qwen3-TTS Base / Chatterbox lo clonano: timbro fisso.
"""
from __future__ import annotations

import argparse
import json
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent

# Tratti della tradizione teatrale napoletana (pause eduardiane, scatti e discese "dal profondo"
# alla Totò), senza imitare la voce di una persona specifica.
DESCRIPTION = (
    "An adult androgynous voice, low and slightly hoarse, with a Neapolitan Italian accent. "
    "Speaks slowly, with long, weighted silences between phrases, as in classic Neapolitan theatre. "
    "Gives each word its own colour; sometimes drops into a deep, almost whispered aside, "
    "then lands a sudden dry, sardonic accent on a single word. Tired, ironic, never cheerful."
)
REF_TEXT = (
    "Napoli... non è una cartolina. È una ferita che ride. "
    "Io l'ho vista crescere, vendersi, e chiamare tutto questo identità. E mo'? Mo' parlo io."
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="pulcinella-androgina")
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--description", default=DESCRIPTION)
    ap.add_argument("--text", default=REF_TEXT)
    ap.add_argument("--model", default="Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign")
    ap.add_argument("--device", default="auto")
    a = ap.parse_args()

    import torch
    from qwen_tts import Qwen3TTSModel

    device = a.device if a.device != "auto" else ("cuda:0" if torch.cuda.is_available() else "cpu")
    dtype = torch.bfloat16 if device.startswith("cuda") else torch.float32
    model = Qwen3TTSModel.from_pretrained(a.model, device_map=device, dtype=dtype)

    for k in range(1, a.n + 1):
        torch.manual_seed(1000 + k)
        wavs, sr = model.generate_voice_design(text=a.text, language="Italian", instruct=a.description)
        audio = np.asarray(wavs[0], dtype=np.float32).reshape(-1)
        audio = 0.9 * audio / (np.abs(audio).max() + 1e-9)
        d = ROOT / "voices" / f"{a.name}-{k}"
        d.mkdir(parents=True, exist_ok=True)
        with wave.open(str(d / "ref.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(int(sr))
            w.writeframes((audio * 32767).astype("<i2").tobytes())
        (d / "ref.txt").write_text(a.text, encoding="utf-8")
        (d / "consent.json").write_text(
            json.dumps(
                {
                    "name": f"{a.name}-{k}",
                    "signed": True,
                    "synthetic": True,
                    "source": "Qwen3-TTS VoiceDesign",
                    "description": a.description,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"{d.name}: {len(audio) / sr:.1f} s", flush=True)


if __name__ == "__main__":
    main()
