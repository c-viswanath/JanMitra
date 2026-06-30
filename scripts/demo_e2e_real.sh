#!/usr/bin/env bash
# demo_e2e_real.sh — manual end-to-end smoke test with real OSS models.
#
# Run this BEFORE recording the Loom demo to confirm the full pipeline works:
#   faster-whisper (ASR) → orchestrator (qwen2.5:7b) → piper-tts (TTS)
#
# Prerequisites:
#   - All services running (make services)
#   - JANMITRA_VOICE_MODE=oss in .env
#   - JANMITRA_LOCAL_LLM=1 in .env
#   - Ollama running with qwen2.5:7b (make download-models first)
#   - ffmpeg available (for WAV generation; brew install ffmpeg)
#
# Usage:
#   bash scripts/demo_e2e_real.sh
#
# Output:
#   - Prints conversation_id and assistant_text from the orchestrator
#   - Saves response WAV to /tmp/janmitra_demo_response.wav
#   - Plays it with afplay (macOS) or aplay (Linux) if available

set -euo pipefail

VOICE_GW="http://localhost:8009"
ORCHESTRATOR="http://localhost:8000"
WAV_FILE="/tmp/janmitra_demo_input.wav"
RESPONSE_WAV="/tmp/janmitra_demo_response.wav"

BOLD='\033[1m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RESET='\033[0m'

info() { echo -e "${BOLD}[demo_e2e_real]${RESET} $*"; }
ok()   { echo -e "${GREEN}[demo_e2e_real] OK${RESET} $*"; }
warn() { echo -e "${YELLOW}[demo_e2e_real] WARN${RESET} $*"; }

# ---------------------------------------------------------------------------
# 1. Text bypass — fastest sanity check (no audio encoding needed)
# ---------------------------------------------------------------------------
info "Step 1: Text bypass → /voice/text"
TEXT_RESPONSE=$(curl -sf -X POST "$VOICE_GW/voice/text" \
    -H 'Content-Type: application/json' \
    -d '{
        "user_text": "ମୋର KALIA ଯୋଜନା ଟଙ୍କା ଆସୁନାହିଁ",
        "language": "or"
    }' || echo '{"error":"voice-gateway not reachable"}')

echo "$TEXT_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$TEXT_RESPONSE"
CONV_ID=$(echo "$TEXT_RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('conversation_id',''))" 2>/dev/null || echo "")

if [ -n "$CONV_ID" ]; then
    ok "Text path OK. conversation_id=$CONV_ID"
else
    warn "Could not extract conversation_id from text response."
fi

# ---------------------------------------------------------------------------
# 2. Audio path — generate a 1-second silent WAV and POST it
# ---------------------------------------------------------------------------
info "Step 2: Audio path → /voice/audio"

if command -v ffmpeg >/dev/null 2>&1; then
    ffmpeg -y -f lavfi -i anullsrc=r=16000:cl=mono -t 1 -ar 16000 -ac 1 \
        -acodec pcm_s16le "$WAV_FILE" -loglevel error
    ok "Generated 1-second silent WAV via ffmpeg: $WAV_FILE"
else
    # Fallback: generate a minimal WAV in Python
    python3 - <<'PYEOF'
import struct, pathlib
sr, dur_ms = 16000, 1000
n = sr * dur_ms // 1000
data_size = n * 2
header = struct.pack(
    "<4sI4s4sIHHIIHH4sI",
    b"RIFF", 36 + data_size, b"WAVE",
    b"fmt ", 16, 1, 1, sr, sr * 2, 2, 16,
    b"data", data_size,
)
pathlib.Path("/tmp/janmitra_demo_input.wav").write_bytes(header + b"\x00" * data_size)
PYEOF
    ok "Generated 1-second silent WAV via Python fallback: $WAV_FILE"
fi

AUDIO_RESPONSE=$(curl -sf -X POST "$VOICE_GW/voice/audio" \
    -F "audio=@$WAV_FILE;type=audio/wav" \
    -F "source_language=or" \
    -D - \
    -o "$RESPONSE_WAV" \
    2>&1 || echo "ERROR: voice-gateway /voice/audio not reachable")

if [ -f "$RESPONSE_WAV" ] && [ "$(wc -c <"$RESPONSE_WAV")" -gt 44 ]; then
    ok "Audio path OK. Response WAV saved to $RESPONSE_WAV ($(wc -c <"$RESPONSE_WAV") bytes)"
    # Try to play it
    if command -v afplay >/dev/null 2>&1; then
        info "Playing response audio via afplay..."
        afplay "$RESPONSE_WAV" &
    elif command -v aplay >/dev/null 2>&1; then
        info "Playing response audio via aplay..."
        aplay "$RESPONSE_WAV" &
    else
        warn "No audio player found. Listen manually: open $RESPONSE_WAV"
    fi
else
    warn "Audio response was empty or missing. Check asr-tts-service logs."
    echo "$AUDIO_RESPONSE"
fi

# ---------------------------------------------------------------------------
# 3. Fetch conversation detail from orchestrator
# ---------------------------------------------------------------------------
if [ -n "$CONV_ID" ]; then
    info "Step 3: Fetching conversation detail from orchestrator"
    ORCH_RESPONSE=$(curl -sf "$ORCHESTRATOR/conversations/$CONV_ID" || echo '{"error":"orchestrator not reachable"}')
    echo "$ORCH_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$ORCH_RESPONSE"
    ok "Conversation $CONV_ID retrieved from orchestrator."
fi

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
echo
echo -e "${BOLD}=============================${RESET}"
echo -e "${BOLD} demo_e2e_real.sh complete   ${RESET}"
echo -e "${BOLD}=============================${RESET}"
echo "  Text path response  : see above"
echo "  Audio response WAV  : $RESPONSE_WAV"
echo "  conversation_id     : ${CONV_ID:-<check text path output above>}"
echo
echo "If both steps passed: you are ready to record the Loom demo."
echo "Open http://localhost:3001 and navigate to the /try page."
echo
