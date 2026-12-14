# Pulcinella 2.0

Una voce collettiva, un fluido nero. Pulcinella reinterpretato: critico, post-identitario, mai cartolina.
Gira **tutto in locale**: ascolto, cervello e voce stanno sul computer dell'installazione. Internet serve solo la mattina, per scaricare la cronaca.

```
microfono ─► browser (kiosk) ──PCM 16 kHz──► server Python
                 ▲                              │ VAD Silero: chi parla? interrompe in ~0,3 s
                 │                              │ Whisper: cosa ha detto
   blob WebGL ◄──┤                              │ LLM locale (Ollama) + cronaca del giorno
   casse     ◄───┴──────voce frase per frase────┘ TTS locale (Chatterbox / Qwen3-TTS / Piper)
```

Se nessuno parla, dopo 7–13 s Pulcinella riprende da sola: riflessioni, memoria, canticchiati. Se qualcuno parla, si ferma, ascolta, risponde e poi riprende.

## Che macchina serve

| Opzione | Va bene? | Note |
|---|---|---|
| Arduino | Solo come sensore | Non esegue modelli AI. Utile per il sensore di presenza (`hardware/arduino/presenza`). |
| Raspberry Pi 5 (+ AI HAT+ 2) | Solo versione ridotta | LLM piccoli e voce Piper (piatta). Niente voce clonata espressiva in tempo reale. |
| Jetson Orin Nano Super 8 GB | Al limite | LLM ~4B + Whisper + voce clonata nella stessa memoria da 8 GB. |
| **Mini-PC Linux + GPU NVIDIA 16 GB** | **Consigliato** | Es. RTX 5060 Ti 16 GB / 4070 Ti Super. Voce clonata veloce, LLM 8–14B. |
| Mac mini M4 Pro 24 GB+ | Sì, con meno margine | Silenzioso; la voce clonata va circa in tempo reale (richiede porting MLX, non incluso). |

**Memoria misurata** (prova su CPU, dicembre 2026): voce Qwen3-TTS 1.7B ≈ 8 GB in float32 (0.6B ≈ 5,6 GB insieme a Whisper), cervello Qwen3 4B ≈ 7,6 GB, Qwen3 1.7B ≈ 4,2 GB. Su 16 GB di RAM senza GPU stanno insieme solo voce 0.6B + cervello 1.7B. Con una GPU da 16 GB voce e cervello vanno in VRAM (bfloat16) e la RAM resta libera.

**Internet**: un router o una chiavetta 4G/5G con SIM dati, collegata al mini-PC. Il Bluetooth non serve. Senza rete Pulcinella usa l'ultima cronaca scaricata.

## Installazione (Windows + NVIDIA)
```powershell
git clone -b claude/pulcinella-web-app-bwPKm https://github.com/OrigamiSoulX/pulcinella.git $HOME\Studio-AI\pulcinella
cd $HOME\Studio-AI\pulcinella
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Model qwen3:8b -Voice qwen3
.\.venv\Scripts\python.exe -m server.main      # poi http://127.0.0.1:8765 in Chrome
```
Tutto gira in locale: nessun servizio cloud e nessun credito consumato.

## Installazione (Linux + NVIDIA)
```bash
git clone <repo> ~/pulcinella && cd ~/pulcinella
TTS=chatterbox MODEL=qwen3:8b ./scripts/install.sh
.venv/bin/python -m server.main          # poi apri http://127.0.0.1:8765 in Chromium
```
Avvio automatico come installazione:
```bash
mkdir -p ~/.config/systemd/user && cp systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pulcinella kiosk pulcinella-restart.timer
sudo loginctl enable-linger $USER
```

## Provarla senza GPU
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m server.main --mock
```
Motori finti (frasi preimpostate, voce sintetica a mormorio): servono per vedere il blob, i tempi, le interruzioni.

## Prova con modelli veri su CPU (senza GPU)
```bash
./scripts/demo_cpu.sh     # llama.cpp + Qwen3 4B, Whisper small, voce Piper; poi apri http://127.0.0.1:8765
```
Gira su qualunque PC recente: risposte lente (qualche secondo) e voce piatta, ma è il sistema vero.
Il motore `llm.engine: openai` funziona con qualunque server compatibile OpenAI (llama.cpp, LM Studio, vLLM).
Per registrare una sessione (voce + eventi, utile per documentare l'opera): `PULCINELLA_RECORD=registrazioni .venv/bin/python -m server.main ...`.

## Scegliere voce e cervello
Tutto si regola in `config.yaml` (copia di `config.example.yaml`).
- **Voce**: predefinita **Qwen3-TTS in clonazione** della voce sintetica `pulcinella-androgina-3` (creata con `scripts/design_voice.py`: timbro sempre uguale da una frase all'altra). In alternativa `chatterbox` (`exaggeration` alto = più teatrale, `cfg_weight` basso = più lento).
- **Voce da fantasma moderno** (`voicefx.preset`, file `server/voicefx.py`): ogni frase passa in una catena di effetti, con qualsiasi motore di voce.
  - il "nodo": balbettii, vuoti, sillabe trascinate;
  - intonazione che ondeggia come un nastro;
  - un doppio più basso sotto la voce e un sussurro che parla insieme a lei;
  - distorsione digitale;
  - un pre-eco al contrario e una coda di riverbero scura.

  Preset: `spettro` (leggero), `fantasma` (predefinito), `rotto` (forte), `nessuno`. Quando la voce s'inceppa il blob sussulta.
  Per ascoltarli su qualsiasi registrazione: `python scripts/voicefx_demo.py voce.wav uscita/`.
- **Voci degli attori**: vedi `voices/README.md`. Solo voci registrate con liberatoria. Pulcinella cambia voce a ogni intervento: un coro, non una persona.
- **Cervello**: `llm.model` accetta qualsiasi modello Ollama. Prova 2–3 modelli (es. `qwen3:8b`, `gemma3:12b`, `mistral-small`) con le stesse domande e tieni quello che resta più nel personaggio.
- **Personaggio**: `server/persona.py`.
- **Cronaca**: feed in `config.yaml`, aggiornamento alle 06:00, file `data/news.json`. Aggiornamento manuale: `curl -X POST localhost:8765/api/news/refresh`.

## Problemi noti e soluzioni
| Problema | Soluzione |
|---|---|
| Sente la propria voce e si interrompe da sola | Microfono direzionale vicino al pubblico, casse dietro/lontane; alza `vad.threshold_while_speaking`. |
| Interrompe per rumori di sala | Alza `vad.min_speech_ms` (es. 300) e `vad.threshold`. |
| Risposte lente | Modello LLM più piccolo; il TTS su GPU; controlla nel log "prima voce dopo X s" (obiettivo < 1,5 s). |
| Esce dal personaggio, fa elenchi, dice di essere un'IA | Prova un altro modello; abbassa `llm.temperature`; rafforza le regole in `persona.py`. |
| Inserti napoletani pronunciati male | Voce clonata da un attore napoletano; scrivere le parole come si pronunciano. |
| Whisper inventa frasi sul silenzio ("Sottotitoli a cura di…") | Già filtrate in `server/pipeline.py` (`HALLUCINATIONS`); aggiungi le nuove che vedi nel log. |
| Niente rete al mattino | Usa la cronaca precedente; controlla la SIM; `POST /api/news/refresh` per riprovare. |
| Il blob scatta | La risoluzione si abbassa da sola; su GPU deboli riduci la finestra o usa un proiettore 1080p. |

## Note legali per la mostra
- Cartello visibile: la voce è generata con IA (in pagina c'è già una scritta discreta).
- Niente voci di persone reali senza liberatoria; il programma ignora le voci senza `consent.json`.
- Il personaggio non nomina vittime, indagati o clan e non inventa fatti: vedi i limiti in `persona.py`.

## Struttura
```
server/   main.py (FastAPI + WebSocket), pipeline.py (flusso e interruzioni), stt.py, llm.py,
          tts/ (chatterbox, qwen3, piper, mock), voices.py, news.py, persona.py, sensors.py
web/      index.html, app.js, audio.js (mic e riproduzione), blob.js (shader)
voices/   voci registrate con liberatoria      clips/hum/  canticchiati
scripts/  install.sh, kiosk.sh                  systemd/    avvio automatico e riavvio notturno
hardware/ sketch Arduino per il sensore di presenza
```

Gli adattatori per Chatterbox, Qwen3-TTS, Piper e faster-whisper seguono la documentazione pubblica dei pacchetti, ma qui sono stati provati solo con i motori finti (nessuna GPU disponibile durante lo sviluppo): al primo avvio sulla macchina vera controlla il log.
