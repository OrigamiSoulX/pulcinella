#!/usr/bin/env bash
# Installazione su Linux (consigliato: mini-PC con GPU NVIDIA e driver già installati).
#   TTS=chatterbox|qwen3|piper  MODEL=<modello ollama>  ./scripts/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."
TTS="${TTS:-qwen3}"
MODEL="${MODEL:-qwen3:8b}"

echo "== ambiente Python"
python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r requirements.txt -r requirements-local.txt

echo "== voce: $TTS"
case "$TTS" in
  chatterbox) .venv/bin/pip install chatterbox-tts ;;
  qwen3)
    .venv/bin/pip install qwen-tts
    # crea la voce sintetica di Pulcinella se non ci sono voci
    ls voices/*/ref.wav >/dev/null 2>&1 || .venv/bin/python scripts/design_voice.py ;;
  piper)
    .venv/bin/pip install piper-tts
    mkdir -p models/piper
    base=https://huggingface.co/rhasspy/piper-voices/resolve/main/it/it_IT/paola/medium
    for f in it_IT-paola-medium.onnx it_IT-paola-medium.onnx.json; do
      [ -f "models/piper/$f" ] || curl -fL "$base/$f" -o "models/piper/$f"
    done ;;
  *) echo "TTS sconosciuto: $TTS"; exit 1 ;;
esac

echo "== cervello: Ollama + $MODEL"
command -v ollama >/dev/null || curl -fsSL https://ollama.com/install.sh | sh
ollama pull "$MODEL"

if [ ! -f config.yaml ]; then
  cp config.example.yaml config.yaml
  sed -i "s|^  model: qwen3:8b.*|  model: $MODEL|; s|^  engine: chatterbox .*|  engine: $TTS|" config.yaml
fi

echo
echo "Fatto. Avvio di prova:   .venv/bin/python -m server.main"
echo "Poi apri in Chromium:     http://127.0.0.1:8765"
echo "(al primo avvio Whisper e il modello di voce scaricano i pesi: serve internet e qualche minuto)"
