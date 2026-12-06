# Le voci di Pulcinella

Pulcinella è una **voce collettiva**: con `voices.mode: rotate` cambia voce a ogni intervento, pescando tra quelle registrate qui.

## Regola
Entra solo chi ha firmato. Una cartella senza `consent.json` con `"signed": true` viene ignorata dal programma.
Non mettere qui registrazioni di film, spettacoli o interviste di altri (Totò, Eduardo, Sophia Loren…): servirebbe il consenso della persona o, se scomparsa, dei suoi eredi, più i diritti sulla registrazione. Diffondere una voce clonata senza consenso in Italia è reato (art. 612-quater c.p.).

## Voci sintetiche (nessuna persona reale)
`scripts/design_voice.py` crea voci da una descrizione con Qwen3-TTS VoiceDesign e le salva qui con `consent.json` marcato `"synthetic": true`.
La descrizione predefinita (voce androgina, bassa e roca) prende dal teatro napoletano solo tratti di recitazione: le pause lunghe e il "colore" delle parole, gli scatti e le discese improvvise di registro. Non imita la voce di nessuna persona.
```bash
python scripts/design_voice.py --name pulcinella-androgina --n 3     # 3 candidati: ascoltali e scegline uno
```
Poi in `config.yaml`: `voices: { mode: fixed, fixed: pulcinella-androgina-3 }`. Pulcinella parlerà sempre con quel timbro (clonazione).

## Struttura
```
voices/
  attrice-1/
    ref.wav        10–60 s di parlato, una sola voce, niente musica né eco
    ref.txt        trascrizione esatta di ref.wav (migliora Qwen3-TTS)
    consent.json
```
`consent.json`:
```json
{ "name": "Nome Cognome", "signed": true, "date": "2026-12-03", "scope": "installazione Pulcinella 2.0, uso artistico, voce sintetica dichiarata al pubblico" }
```

## Come registrare
- Stanza morta (tende, coperte), microfono a 15–20 cm, WAV 24 kHz o 48 kHz, 16 bit, mono.
- Testo detto nel registro del personaggio: lento, ironico, stanco, con pause. Il modello copia timbro, accento e ritmo del riferimento.
- Fai recitare all'attore/attrice testi nella cadenza del teatro napoletano, senza imitare una persona specifica.
- Puoi fare più cartelle per la stessa persona con registri diversi (es. `attore-1-sussurrato`).

## Liberatoria (traccia da far rivedere a un legale)
> Io sottoscritto/a ___ autorizzo ___ a registrare la mia voce e a usarla per generare, tramite intelligenza artificiale, una voce sintetica per l'opera "Pulcinella 2.0", in installazioni, mostre e documentazione dell'opera, per la durata di ___. La voce sintetica sarà dichiarata al pubblico come generata con IA. Posso revocare il consenso per gli usi futuri con comunicazione scritta. Compenso: ___. Data e firma.

## Canticchiare
Registra anche brevi canticchiati (5–20 s, a bocca chiusa, frammenti di melodie popolari **non** protette o inventate) e mettili in `clips/hum/` come WAV 16 bit: Pulcinella li usa ogni tanto nei monologhi.
