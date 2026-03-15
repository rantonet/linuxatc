# LinuxATC ✈️

**Offline ATC Assistant for X-Plane 12 on Linux**

LinuxATC is an open-source ATC (Air Traffic Control) assistant that runs entirely offline on a Linux server. It connects to X-Plane 12 via UDP, processes pilot voice input with Whisper STT, generates ICAO-compliant ATC responses, and streams synthesized voice back to a Windows client via WebSocket.

No cloud APIs. No subscriptions. No internet required during flight.

---

## Architecture
```
[X-Plane 12 Windows] ──UDP 49000──► [Linux Server]
                                          │
                                     Whisper STT
                                     Rules Engine (ICAO)
                                     Piper TTS
                                          │
[Windows Client] ◄──WebSocket 8765────────┘
   └─ plays WAV audio locally
   └─ sends mic audio to server
```

---

## Features

- ✅ **Automatic airport detection** from X-Plane GPS coordinates
- ✅ **ICAO Europe phraseology** — deterministic rules engine, no hallucinations
- ✅ **ATIS** generated automatically on engine startup
- ✅ **Proactive ATC** — handoff, frequency changes, vacate runway instructions
- ✅ **Offline STT** — faster-whisper (Whisper small/medium) on CPU
- ✅ **Offline TTS** — Piper TTS with VHF radio effect
- ✅ **NLU fallback** — Ollama + Mistral 7B for free-form pilot speech
- ✅ **Windows client** — GUI with audio playback and mic input
- ✅ **Flight phase detection** — PARKED → STARTUP → TAXI → TAKEOFF → DEPARTURE → ENROUTE → APPROACH → LANDING

---

## Supported Airports

| ICAO | Airport |
|------|---------|
| LIRF | Roma Fiumicino |
| LIMC | Milano Malpensa |
| LIML | Milano Linate |
| LIPZ | Venezia Marco Polo |
| LIRN | Napoli Capodichino |
| LICC | Catania Fontanarossa |
| EDDF | Francoforte |
| EGLL | Londra Heathrow |
| LFPG | Parigi Charles de Gaulle |

Custom airports can be added via `data/airports.csv` and `data/runways.csv`.

---

## Server Requirements

- Linux (tested on Rocky Linux 9)
- Python 3.11+
- 4+ vCPU, 8GB+ RAM (16GB recommended for Whisper small)
- No GPU required

## Client Requirements

- Windows 10/11
- Python 3.11+
- `pip install websockets sounddevice numpy`

---

## Server Installation
```bash
# Clone the repo
git clone https://github.com/rantonet/linuxatc.git /opt/linuxatc
cd /opt/linuxatc

# Run the installer (Rocky Linux 9)
chmod +x install.sh
sudo ./install.sh
```

The installer will:
1. Install system dependencies (Python 3.11, ffmpeg, portaudio)
2. Create a dedicated `atc` user
3. Set up Python virtualenv and pip dependencies
4. Download Piper TTS binary and voice model
5. Install and configure Ollama + Mistral 7B
6. Configure firewall (UDP 49000, TCP 8765)
7. Install systemd service

---

## Configuration

Edit `/opt/linuxatc/.env`:
```env
LATC_AIRPORT_ICAO=LIRF        # Default airport (auto-detected from GPS)
LATC_AIRCRAFT_CALLSIGN=ITY101
LATC_ATC_CALLSIGN=Roma Ground
LATC_WHISPER_MODEL=small      # tiny | base | small | medium
LATC_OLLAMA_ENABLED=true
```

---

## Running
```bash
# Start the server
/opt/linuxatc/start.sh

# Or as a systemd service
systemctl start linuxatc
systemctl enable linuxatc  # start on boot

# View logs
journalctl -u linuxatc -f
```

---

## X-Plane Setup

In X-Plane 12: **Settings > Net Connections > Data**

- Enable **Send network data output**
- IP: `<your server IP>`
- Port: `49000`

Enable these data rows:

| Row | Data |
|-----|------|
| 3 | Speeds |
| 17 | Pitch, roll, headings |
| 20 | Latitude, longitude, altitude |
| 25 | Throttle commanded |
| 37 | Engine RPM |
| 134 | Landing gear |

---

## Windows Client
```powershell
# Create virtualenv
python -m venv venv
venv\Scripts\activate
pip install websockets sounddevice numpy

# Run
python linuxatc_client.py --server ws://<SERVER_IP>:8765
```

Or create `avvia_atc.bat`:
```bat
@echo off
cd /d %~dp0
call venv\Scripts\activate
python linuxatc_client.py --server ws://<SERVER_IP>:8765
pause
```

---

## Project Structure
```
linuxatc/
├── main.py              # Entry point
├── core/
│   ├── state.py         # Flight state machine
│   ├── rules.py         # ICAO phraseology engine
│   ├── nlu.py           # NLU — intent parsing
│   ├── proactive.py     # Automatic ATC transmissions
│   └── navdata.py       # Airport and runway database
├── bridge/
│   ├── xplane.py        # X-Plane UDP bridge
│   └── ws_server.py     # WebSocket server
├── audio/
│   ├── stt.py           # Speech-to-text (Whisper)
│   └── tts.py           # Text-to-speech (Piper)
├── config/
│   └── settings.py      # Configuration
└── ui/
    └── dashboard.py     # Terminal dashboard
```

---

## Roadmap

- [ ] Text input in Windows client
- [ ] Multi-aircraft sequencing
- [ ] Real METAR data for ATIS
- [ ] AIRAC CIFP procedure support (SID/STAR)
- [ ] FAA phraseology support
- [ ] More European airports
- [ ] X-Plane native plugin (.xpl)

---

## License

MIT License — see [LICENSE](LICENSE)

---

## Acknowledgements

- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) — Whisper STT
- [Piper TTS](https://github.com/rhasspy/piper) — Text to speech
- [Ollama](https://ollama.ai) — Local LLM inference

## Roadmap (ITA)

- [ ] Gestione traffico multiplo (sequencing)
- [ ] Integrazione NavData (AIRAC) per procedure reali
- [ ] SID/STAR phraseology
- [ ] Supporto FAA
- [ ] Plugin X-Plane nativo (.xpl) opzionale
