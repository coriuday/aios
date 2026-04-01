#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  AIOS JARVIS Mode — starts all systems together
#  This is the "full JARVIS experience" launcher
# ══════════════════════════════════════════════════════════════════════════════

AIOS_DIR="${AIOS_DIR:-$HOME/.aios}"
GREEN='\033[0;32m'; CYAN='\033[0;36m'; BOLD='\033[1m'; RESET='\033[0m'

log() { echo -e "${CYAN}[AIOS]${RESET} $*"; }
ok()  { echo -e "${GREEN}✓${RESET} $*"; }

echo -e "${BOLD}${CYAN}"
cat << 'EOF'
     _    ___ ___  ____
    / \  |_ _/ _ \/ ___|
   / _ \  | | | | \___ \
  / ___ \ | | |_| |___) |
 /_/   \_\___\___/|____/

  JARVIS Mode — Full Autonomous AI OS
EOF
echo -e "${RESET}"

log "Starting all AIOS systems..."
echo ""

# 1. Core daemon
log "Starting AIOS core daemon..."
systemctl --user restart aios-daemon 2>/dev/null && ok "Core daemon" || {
  python3 "$AIOS_DIR/core/ai-daemon/aios-daemon.py" &
  ok "Core daemon (direct)"
}
sleep 1

# 2. Autopilot
log "Starting autonomous autopilot..."
systemctl --user restart aios-autopilot 2>/dev/null && ok "Autopilot" || {
  python3 "$AIOS_DIR/core/autopilot/autopilot.py" &
  ok "Autopilot (direct)"
}
sleep 1

# 3. Voice engine
log "Starting voice engine..."
python3 "$AIOS_DIR/core/voice/voice_engine.py" &
VOICE_PID=$!
ok "Voice engine (PID: $VOICE_PID)"

# 4. Ollama
log "Checking Ollama..."
if systemctl is-active --quiet ollama; then
  ok "Ollama already running"
else
  sudo systemctl start ollama && ok "Ollama started"
fi

# 5. Smart home (if configured)
if [[ -n "$HA_TOKEN" ]]; then
  log "Smart home configured — Home Assistant bridge active"
  ok "Smart Home (${HA_URL:-homeassistant.local})"
else
  log "Smart home: not configured (set HA_URL and HA_TOKEN to enable)"
fi

echo ""
echo -e "${BOLD}${GREEN}All systems online.${RESET}"
echo ""
echo -e "  ${CYAN}Say 'Hey AIOS' to activate voice${RESET}"
echo -e "  ${CYAN}Super+Space for AI launcher${RESET}"
echo -e "  ${CYAN}aios autopilot status${RESET} to check autonomous mode"
echo ""

# Keep script alive (voice engine needs parent process)
wait $VOICE_PID
