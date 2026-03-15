# LinuxATC — ATC Assistant per Linux / X-Plane 12

Prototipo end-to-end di un assistente ATC offline per X-Plane 12 su Linux.
Phraseology ICAO Europa, completamente offline (Whisper + Piper TTS + Ollama).

## Stack

| Componente | Tecnologia |
|---|---|
| STT | faster-whisper (Whisper large-v3 quantizzato) |
| TTS | Piper TTS (voce `en_US-lessac-high` o simile) |
| NLU fallback | Ollama + Mistral 7B |
| Simulatore | X-Plane 12 via UDP DataRef |
| Framework | Python 3.11+, asyncio |

## Setup rapido

```bash
# 1. Crea virtualenv
python3 -m venv .venv && source .venv/bin/activate

# 2. Installa dipendenze
pip install -r requirements.txt

# 3. Installa Piper TTS (binario)
# https://github.com/rhasspy/piper/releases
# Scarica piper_linux_x86_64.tar.gz, estrai in ./bin/piper/

# 4. Scarica voce Piper
mkdir -p models/piper
wget -O models/piper/en_US-lessac-high.onnx \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high/en_US-lessac-high.onnx
wget -O models/piper/en_US-lessac-high.onnx.json \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high/en_US-lessac-high.onnx.json

# 5. Avvia Ollama (opzionale, per NLU fallback)
ollama pull mistral

# 6. In X-Plane: Settings > Net Connections > Data > abilita UDP output su 127.0.0.1:49000
```

## Avvio

```bash
python -m linuxatc.main
```

## Struttura

```
linuxatc/
├── main.py              # Entry point, event loop principale
├── bridge/
│   └── xplane.py        # Legge DataRef da X-Plane via UDP
├── core/
│   ├── state.py         # FlightState — macchina a stati del volo
│   ├── rules.py         # ICAO phraseology engine (deterministico)
│   └── nlu.py           # NLU via Ollama (fallback per input libero)
├── audio/
│   ├── stt.py           # Speech-to-text con faster-whisper
│   └── tts.py           # Text-to-speech con Piper
├── ui/
│   └── dashboard.py     # Dashboard minimale (rich/terminal o FastAPI)
└── config/
    └── settings.py      # Configurazione centralizzata
```

## Scenari supportati nel prototipo

1. **Startup / Taxi** — richiesta taxi clearance, risposta con via e punto di attesa
2. **Takeoff** — richiesta autorizzazione decollo, lineup and wait, cleared for takeoff
3. **Initial contact approach** — contact con avvicinamento, squawk, QNH, altimetro

## Roadmap

- [ ] Gestione traffico multiplo (sequencing)
- [ ] Integrazione NavData (AIRAC) per procedure reali
- [ ] SID/STAR phraseology
- [ ] Supporto FAA
- [ ] Plugin X-Plane nativo (.xpl) opzionale
