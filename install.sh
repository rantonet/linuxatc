#!/usr/bin/env bash
# =============================================================================
# LinuxATC — install.sh
# Rocky Linux 9 / AMD EPYC — setup completo server
#
# Uso:
#   chmod +x install.sh
#   sudo ./install.sh
#
# Cosa fa:
#   1. Dipendenze di sistema (Python 3.11, git, audio libs headless)
#   2. Crea utente dedicato 'atc'
#   3. Virtualenv Python + dipendenze pip
#   4. Piper TTS (binario + voce en_US-lessac-high)
#   5. Ollama + modello Mistral 7B
#   6. Configura firewall (porta UDP 49000 + WS 8765)
#   7. Installa systemd service
# =============================================================================

set -euo pipefail
LOGFILE="/var/log/linuxatc-install.log"
exec > >(tee -a "$LOGFILE") 2>&1

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }

[[ $EUID -ne 0 ]] && error "Esegui come root: sudo ./install.sh"

# =============================================================================
# Configurazione — modifica qui se necessario
# =============================================================================
ATC_USER="atc"
ATC_HOME="/opt/linuxatc"
PIPER_VERSION="2023.11.14-2"
WHISPER_MODEL="small"   # small = ottimo su 18GB RAM senza GPU
INSTALL_OLLAMA=true     # false per saltare (risparmia ~5GB)
OLLAMA_MODEL="mistral"

info "=== LinuxATC Install — Rocky Linux 9 ==="
info "Server: $(hostname)"
info "Data:   $(date)"

# =============================================================================
# 1. Aggiornamento sistema e dipendenze base
# =============================================================================
info "--- [1/7] Aggiornamento sistema..."
dnf update -y --quiet
dnf install -y --quiet \
    git curl wget tar gzip \
    python3.11 python3.11-pip python3.11-devel \
    gcc gcc-c++ make \
    alsa-lib-devel portaudio-devel \
    libsndfile libsndfile-devel \
    ffmpeg \
    zstd \
    htop tmux vim \
    firewalld

# Python 3.11 come default
alternatives --set python3 /usr/bin/python3.11 2>/dev/null || true
python3 --version | grep -q "3.11" || warn "Python 3.11 non è il default, controlla alternatives"

# =============================================================================
# 2. Utente dedicato
# =============================================================================
info "--- [2/7] Creazione utente '$ATC_USER'..."
if id "$ATC_USER" &>/dev/null; then
    warn "Utente '$ATC_USER' già esistente — skip"
else
    useradd -r -m -d "$ATC_HOME" -s /bin/bash "$ATC_USER"
    info "Utente '$ATC_USER' creato con home $ATC_HOME"
fi

mkdir -p "$ATC_HOME"
chown "$ATC_USER:$ATC_USER" "$ATC_HOME"

# =============================================================================
# 3. Codice sorgente + virtualenv
# =============================================================================
info "--- [3/7] Setup Python virtualenv..."

sudo -u "$ATC_USER" bash -c "
    cd $ATC_HOME
    python3.11 -m venv .venv
    .venv/bin/pip install --upgrade pip --quiet
    .venv/bin/pip install --quiet \
        faster-whisper \
        sounddevice \
        numpy \
        httpx \
        rich \
        pydantic \
        pydantic-settings \
        scipy \
        websockets \
        fastapi \
        uvicorn[standard] \
        pytest pytest-asyncio
"
info "Virtualenv pronto: $ATC_HOME/.venv"

# =============================================================================
# 4. Piper TTS
# =============================================================================
info "--- [4/7] Installazione Piper TTS..."
PIPER_DIR="$ATC_HOME/bin/piper"
VOICE_DIR="$ATC_HOME/models/piper"

sudo -u "$ATC_USER" mkdir -p "$PIPER_DIR" "$VOICE_DIR"

PIPER_URL="https://github.com/rhasspy/piper/releases/download/${PIPER_VERSION}/piper_linux_x86_64.tar.gz"
PIPER_ARCHIVE="/tmp/piper.tar.gz"

if [[ ! -f "$PIPER_DIR/piper" ]]; then
    info "Scaricando Piper binario..."
    wget -q --show-progress -O "$PIPER_ARCHIVE" "$PIPER_URL"
    sudo -u "$ATC_USER" tar -xzf "$PIPER_ARCHIVE" -C "$ATC_HOME/bin/"
    rm -f "$PIPER_ARCHIVE"
    chmod +x "$PIPER_DIR/piper"
    info "Piper installato: $PIPER_DIR/piper"
else
    info "Piper già installato — skip"
fi

# Voce en_US-lessac-high
VOICE_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high"
if [[ ! -f "$VOICE_DIR/en_US-lessac-high.onnx" ]]; then
    info "Scaricando voce Piper (en_US-lessac-high)..."
    sudo -u "$ATC_USER" wget -q --show-progress \
        -O "$VOICE_DIR/en_US-lessac-high.onnx" \
        "$VOICE_BASE/en_US-lessac-high.onnx"
    sudo -u "$ATC_USER" wget -q \
        -O "$VOICE_DIR/en_US-lessac-high.onnx.json" \
        "$VOICE_BASE/en_US-lessac-high.onnx.json"
    info "Voce scaricata"
else
    info "Voce Piper già presente — skip"
fi

# Test Piper
info "Test Piper TTS..."
echo "LinuxATC online. Runway one six right, cleared for takeoff." | \
    sudo -u "$ATC_USER" "$PIPER_DIR/piper" \
        --model "$VOICE_DIR/en_US-lessac-high.onnx" \
        --output-file /tmp/piper_test.wav 2>/dev/null && \
    info "Piper TTS: OK (output: /tmp/piper_test.wav)" || \
    warn "Piper TTS test fallito — verifica manualmente"

# =============================================================================
# 5. Ollama (opzionale)
# =============================================================================
if [[ "$INSTALL_OLLAMA" == "true" ]]; then
    info "--- [5/7] Installazione Ollama..."
    if command -v ollama &>/dev/null; then
        warn "Ollama già installato — skip"
    else
        curl -fsSL https://ollama.ai/install.sh | sh
        systemctl enable ollama
        systemctl start ollama
        sleep 5
        info "Scaricando modello $OLLAMA_MODEL (~4GB)..."
        ollama pull "$OLLAMA_MODEL" || warn "Pull $OLLAMA_MODEL fallito — riprova manualmente con: ollama pull $OLLAMA_MODEL"
    fi
else
    info "--- [5/7] Ollama skip (INSTALL_OLLAMA=false)"
fi

# =============================================================================
# 6. Firewall
# =============================================================================
info "--- [6/7] Configurazione firewall..."
systemctl enable --now firewalld

# Porta UDP X-Plane DataRef
firewall-cmd --permanent --add-port=49000/udp
# WebSocket client Windows
firewall-cmd --permanent --add-port=8765/tcp
# SSH (già aperto ma esplicito)
firewall-cmd --permanent --add-service=ssh

firewall-cmd --reload
info "Firewall: UDP 49000, TCP 8765 aperti"

# Mostra regole attive
firewall-cmd --list-all | grep -E "ports|services"

# =============================================================================
# 7. File di configurazione
# =============================================================================
info "--- [7/7] File di configurazione..."

ENV_FILE="$ATC_HOME/.env"
if [[ ! -f "$ENV_FILE" ]]; then
    PUBLIC_IP=$(curl -s ifconfig.me 2>/dev/null || echo "0.0.0.0")
    sudo -u "$ATC_USER" cat > "$ENV_FILE" << EOF
# LinuxATC — configurazione server Contabo
# Generato da install.sh il $(date)

# X-Plane UDP (il tuo PC Windows invierà a questo server)
LATC_XPLANE_HOST=0.0.0.0
LATC_XPLANE_PORT=49000

# Whisper STT
LATC_WHISPER_MODEL=${WHISPER_MODEL}
LATC_WHISPER_LANGUAGE=en
LATC_WHISPER_DEVICE=cpu
LATC_WHISPER_COMPUTE_TYPE=int8

# Piper TTS
LATC_PIPER_BIN=${PIPER_DIR}/piper
LATC_PIPER_MODEL=${VOICE_DIR}/en_US-lessac-high.onnx
LATC_PIPER_SPEED=1.1

# Ollama NLU
LATC_OLLAMA_URL=http://localhost:11434
LATC_OLLAMA_MODEL=mistral
LATC_OLLAMA_ENABLED=${INSTALL_OLLAMA}

# WebSocket server (client Windows si connette qui)
LATC_WS_HOST=0.0.0.0
LATC_WS_PORT=8765

# Volo
LATC_AIRPORT_ICAO=LIRF
LATC_ATC_CALLSIGN=Roma Ground
LATC_AIRCRAFT_CALLSIGN=ITY101
LATC_AIRCRAFT_TYPE=A320

# Server
LATC_LOG_LEVEL=INFO
LATC_DASHBOARD_ENABLED=false
EOF
    info ".env creato: $ENV_FILE"
    info "IP pubblico server: $PUBLIC_IP"
else
    warn ".env già esistente — non sovrascritto"
fi

# =============================================================================
# Systemd service
# =============================================================================
cat > /etc/systemd/system/linuxatc.service << EOF
[Unit]
Description=LinuxATC — ATC Assistant for X-Plane 12
After=network.target ollama.service
Wants=ollama.service

[Service]
Type=simple
User=${ATC_USER}
WorkingDirectory=${ATC_HOME}
EnvironmentFile=${ATC_HOME}/.env
ExecStart=${ATC_HOME}/.venv/bin/python -m linuxatc.main
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal
SyslogIdentifier=linuxatc

# Limiti risorse
LimitNOFILE=65536
MemoryMax=14G

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
info "Systemd service installato: linuxatc.service"
info "Per avviare: systemctl start linuxatc"
info "Per abilitare all'avvio: systemctl enable linuxatc"

# =============================================================================
# Riepilogo
# =============================================================================
echo ""
echo -e "${GREEN}═══════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}  LinuxATC installato con successo!${NC}"
echo -e "${GREEN}═══════════════════════════════════════════════════════${NC}"
echo ""
echo "  Home:       $ATC_HOME"
echo "  Log:        $LOGFILE"
echo "  Config:     $ATC_HOME/.env"
echo "  Service:    systemctl start linuxatc"
echo ""
echo "  Prossimi passi:"
echo "  1. Copia il codice sorgente in $ATC_HOME/"
echo "     scp -r ./linuxatc user@server:$ATC_HOME/"
echo "  2. Modifica $ATC_HOME/.env con il tuo callsign e aeroporto"
echo "  3. In X-Plane: Settings > Net Connections > Data"
echo "     Output IP: $(curl -s ifconfig.me 2>/dev/null || echo '<IP_SERVER>'):49000"
echo "  4. Avvia: systemctl start linuxatc"
echo "  5. Installa il client Windows e connettiti a ws://<IP>:8765"
echo ""
