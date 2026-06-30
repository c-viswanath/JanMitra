#!/usr/bin/env bash
# download_models.sh — idempotent OSS model download for JanMitra local demo.
#
# Downloads:
#   1. Ollama qwen2.5:7b (LLM for orchestrator when JANMITRA_LOCAL_LLM=1)
#   2. Piper TTS voices (en_US-lessac-medium + hi_IN-dhruva-medium fallback)
#      via 'python -m shared.clients.piper_tts download'
#
# Whisper model (faster-whisper 'base', ~74 MB) is downloaded automatically
# on the first transcribe() call; no manual download needed.
#
# Model cache locations:
#   Ollama models  : managed by Ollama (~4 GB for qwen2.5:7b)
#   Piper voices   : ~/.cache/janmitra/models/piper/
#   Whisper model  : ~/.cache/janmitra/models/whisper/  (auto on first use)
#
# Cold-start latency (first call after download):
#   Whisper base   : 5-15 s to load; subsequent calls <2 s
#   Piper TTS      : 5-15 s per language on first synthesis; subsequent <2 s
#   Ollama qwen2.5 : ~2 s per token on M2/M4 Metal; warms up after first call
#
# Usage:
#   bash scripts/download_models.sh        # interactive
#   make download-models                   # same via Makefile

set -euo pipefail

BOLD='\033[1m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RED='\033[0;31m'
RESET='\033[0m'

info()    { echo -e "${BOLD}[download_models]${RESET} $*"; }
ok()      { echo -e "${GREEN}[download_models] OK${RESET} $*"; }
warn()    { echo -e "${YELLOW}[download_models] WARNING${RESET} $*"; }
err()     { echo -e "${RED}[download_models] ERROR${RESET} $*"; }

# ---------------------------------------------------------------------------
# 1. Check Ollama is running
# ---------------------------------------------------------------------------
info "Checking Ollama..."
if curl -sf http://localhost:11434/api/tags >/dev/null 2>&1; then
    ok "Ollama is running at http://localhost:11434"
else
    warn "Ollama is not running at http://localhost:11434."
    warn "Start it with: ollama serve  (or via docker compose up -d ollama)"
    warn "Skipping qwen2.5:7b pull — run 'make download-models' again after starting Ollama."
    OLLAMA_RUNNING=0
fi

# ---------------------------------------------------------------------------
# 2. Pull qwen2.5:7b
# ---------------------------------------------------------------------------
OLLAMA_RUNNING="${OLLAMA_RUNNING:-1}"
if [ "$OLLAMA_RUNNING" = "1" ]; then
    info "Checking qwen2.5:7b..."
    if ollama list 2>/dev/null | grep -q '^qwen2\.5:7b'; then
        ok "qwen2.5:7b already present — skipping pull."
    else
        info "Pulling qwen2.5:7b via Ollama (this is ~4 GB, may take several minutes)..."
        if command -v ollama >/dev/null 2>&1; then
            ollama pull qwen2.5:7b
        else
            # Fallback: use the Docker-hosted Ollama via curl POST
            curl -s http://localhost:11434/api/pull \
                -H 'Content-Type: application/json' \
                -d '{"name":"qwen2.5:7b","stream":false}' | tail -c 200
            echo
        fi
        ok "qwen2.5:7b pull complete."
    fi
fi

# ---------------------------------------------------------------------------
# 3. Piper TTS voices
# ---------------------------------------------------------------------------
info "Downloading Piper TTS voices..."
if uv run python -m shared.clients.piper_tts download 2>&1; then
    ok "Piper voices ready."
else
    warn "Piper TTS voice download encountered an issue."
    warn "Re-run 'uv run python -m shared.clients.piper_tts download' to retry."
fi

# ---------------------------------------------------------------------------
# 4. Whisper note (auto-download on first call)
# ---------------------------------------------------------------------------
echo
info "Whisper ASR model: auto-downloads on first transcribe() call (~150 MB for 'base')."
info "  Cache location : ~/.cache/janmitra/models/whisper/"
info "  Model size     : controlled by WHISPER_MODEL_SIZE in .env (default: base)"
info "  Cold-start     : 5-15 s on first call; <2 s subsequently."

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
echo
echo -e "${BOLD}========================================${RESET}"
echo -e "${BOLD} JanMitra OSS model download complete   ${RESET}"
echo -e "${BOLD}========================================${RESET}"
echo "  LLM  : qwen2.5:7b via Ollama (JANMITRA_LOCAL_LLM=1 in .env)"
echo "  ASR  : faster-whisper — auto-downloads on first call"
echo "  TTS  : piper-tts voices in ~/.cache/janmitra/models/piper/"
echo
echo "Start the demo:"
echo "  make services          # all 11 microservices"
echo "  open http://localhost:3001"
echo
