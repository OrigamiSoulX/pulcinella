# Installazione di Pulcinella 2.0 su Windows con scheda NVIDIA (PowerShell).
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1
#   opzioni: -Model qwen3:8b  -Voice qwen3|chatterbox|piper  -Cuda cu128
# Prerequisiti installati in automatico con winget se mancano: Python 3.11, Git, Ollama, ffmpeg.
param(
  [string]$Model = "qwen3:8b",
  [string]$Voice = "qwen3",
  [string]$Cuda = "cu128"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Need($cmd, $id) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
    Write-Host "== installo $id"
    winget install -e --id $id --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
  }
}
Need "py" "Python.Python.3.11"
Need "git" "Git.Git"
Need "ollama" "Ollama.Ollama"
Need "ffmpeg" "Gyan.FFmpeg"

Write-Host "== scheda grafica"
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
} else {
  Write-Warning "nvidia-smi non trovato: senza GPU NVIDIA usa scripts\demo_cpu.sh (via WSL) o modelli piccoli."
}

Write-Host "== ambiente Python"
if (-not (Test-Path .venv)) { py -3.11 -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -U pip
& $py -m pip install torch torchaudio --index-url "https://download.pytorch.org/whl/$Cuda"
& $py -m pip install -r requirements.txt -r requirements-local.txt

Write-Host "== voce: $Voice"
switch ($Voice) {
  "qwen3"      { & $py -m pip install qwen-tts soundfile }
  "chatterbox" { & $py -m pip install chatterbox-tts }
  "piper" {
    & $py -m pip install piper-tts
    New-Item -ItemType Directory -Force models\piper | Out-Null
    $base = "https://huggingface.co/rhasspy/piper-voices/resolve/main/it/it_IT/paola/medium"
    foreach ($f in "it_IT-paola-medium.onnx", "it_IT-paola-medium.onnx.json") {
      if (-not (Test-Path "models\piper\$f")) { Invoke-WebRequest "$base/$f" -OutFile "models\piper\$f" }
    }
  }
}

Write-Host "== cervello: Ollama + $Model"
ollama pull $Model

if (-not (Test-Path config.yaml)) {
  (Get-Content config.example.yaml) `
    -replace "^  model: qwen3:8b.*", "  model: $Model" `
    -replace "^  engine: qwen3 .*", "  engine: $Voice" |
    Set-Content config.yaml -Encoding utf8
}

Write-Host "== verifica GPU per PyTorch"
& $py -c "import torch; print('CUDA:', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"

Write-Host ""
Write-Host "Fatto. Avvio:   .\.venv\Scripts\python.exe -m server.main"
Write-Host "Poi in Chrome:  http://127.0.0.1:8765   (al primo avvio scarica i pesi di Whisper e della voce)"
