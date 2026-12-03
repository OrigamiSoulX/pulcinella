#!/usr/bin/env bash
# Pulcinella con modelli veri ma piccoli, su qualunque PC senza GPU:
# llama.cpp (Qwen3 4B) + Whisper small + Piper. Serve internet al primo avvio per i pesi.
#   LLM_REPO=Qwen/Qwen3-4B-GGUF LLM_FILE=Qwen3-4B-Q4_K_M.gguf ./scripts/demo_cpu.sh
set -euo pipefail
cd "$(dirname "$0")/.."
LLM_REPO="${LLM_REPO:-Qwen/Qwen3-4B-GGUF}"
LLM_FILE="${LLM_FILE:-Qwen3-4B-Q4_K_M.gguf}"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt -r requirements-local.txt piper-tts huggingface_hub "llama-cpp-python[server]"

mkdir -p models/llm models/piper
.venv/bin/hf download "$LLM_REPO" "$LLM_FILE" --local-dir models/llm
base=https://huggingface.co/rhasspy/piper-voices/resolve/main/it/it_IT/paola/medium
for f in it_IT-paola-medium.onnx it_IT-paola-medium.onnx.json; do
  [ -f "models/piper/$f" ] || curl -fL "$base/$f" -o "models/piper/$f"
done

.venv/bin/python -m llama_cpp.server --model "models/llm/$LLM_FILE" --host 127.0.0.1 --port 8080 \
  --n_ctx 4096 --n_threads "$(nproc)" > /tmp/pulcinella-llm.log 2>&1 &
LLM_PID=$!
trap 'kill $LLM_PID 2>/dev/null' EXIT
until curl -sf http://127.0.0.1:8080/v1/models >/dev/null; do sleep 1; done

echo "Apri http://127.0.0.1:8765 in Chromium"
.venv/bin/python -m server.main --config config.cpu.yaml
