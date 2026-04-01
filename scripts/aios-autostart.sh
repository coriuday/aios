#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  AIOS Autostart — runs when Hyprland session begins
# ══════════════════════════════════════════════════════════════════════════════

AIOS_DIR="${AIOS_DIR:-$HOME/.aios}"
LOG="$AIOS_DIR/logs/autostart.log"
mkdir -p "$AIOS_DIR/logs"

log() { echo "[$(date '+%H:%M:%S')] $*" >> "$LOG"; }

log "AIOS autostart running..."

# ── Start AIOS daemon ─────────────────────────────────────────────────────────
if systemctl --user is-active aios-daemon &>/dev/null; then
  log "aios-daemon already running"
else
  log "Starting aios-daemon..."
  systemctl --user start aios-daemon 2>>"$LOG" || \
    python3 "$AIOS_DIR/core/ai-daemon/aios-daemon.py" >> "$LOG" 2>&1 &
fi

# ── Ensure Ollama is running ──────────────────────────────────────────────────
if ! systemctl is-active ollama &>/dev/null; then
  log "Starting Ollama..."
  sudo systemctl start ollama 2>>"$LOG" || ollama serve >> "$LOG" 2>&1 &
fi

# ── Screenshots directory ─────────────────────────────────────────────────────
mkdir -p "$HOME/Pictures/Screenshots"

# ── Set wallpaper ─────────────────────────────────────────────────────────────
WALLPAPER="$AIOS_DIR/assets/wallpaper.jpg"
if [[ -f "$WALLPAPER" ]]; then
  hyprpaper &
  sleep 0.5
  hyprctl hyprpaper wallpaper ",$WALLPAPER" 2>>"$LOG" || true
fi

# ── Notification: AIOS ready ──────────────────────────────────────────────────
sleep 2
notify-send "AIOS" "System ready. Press Super+Space for AI launcher." \
  --icon=computer --urgency=low 2>>"$LOG" || true

log "Autostart complete."
