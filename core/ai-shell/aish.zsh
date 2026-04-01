# ── AIOS Zsh Integration ──────────────────────────────────────────────────────
# Source this in your .zshrc:  source ~/.aios/core/ai-shell/aish.zsh

export AIOS_DIR="${AIOS_DIR:-$HOME/.aios}"
export AIOS_MODEL="${AIOS_MODEL:-llama3.2:3b}"
export AIOS_CODE_MODEL="${AIOS_CODE_MODEL:-qwen2.5-coder:7b}"
export OLLAMA_HOST="${OLLAMA_HOST:-http://localhost:11434}"

# ── Main ai() function ────────────────────────────────────────────────────────
ai() {
  if [[ $# -eq 0 ]]; then
    python3 "$AIOS_DIR/core/ai-shell/aish.py" --interactive
  else
    python3 "$AIOS_DIR/core/ai-shell/aish.py" "$@"
  fi
}

# ── Convenience aliases ───────────────────────────────────────────────────────
alias aish='ai'
alias aicode='ai --code'
alias aichat='ai --interactive'
alias aivoice='ai --voice'
alias aistatus='ai --status'
alias aimodels='ai --models'
alias aimemory='ai --memory'

# ── Ctrl+A: AI Command Suggest ────────────────────────────────────────────────
# Press Ctrl+A to convert current buffer to AI command suggestion
_aios_suggest_command() {
  local query="$BUFFER"
  if [[ -n "$query" ]]; then
    BUFFER=""
    zle reset-prompt
    local suggestion
    suggestion=$(python3 "$AIOS_DIR/core/ai-shell/aish.py" \
      "Suggest a single shell command (no explanation) for: $query" \
      2>/dev/null | tail -1)
    if [[ -n "$suggestion" ]]; then
      BUFFER="$suggestion"
      zle end-of-line
    fi
  fi
}
zle -N _aios_suggest_command
bindkey '^A' _aios_suggest_command

# ── Ctrl+E: Explain last command ──────────────────────────────────────────────
_aios_explain_last() {
  local last_cmd
  last_cmd=$(fc -ln -1 2>/dev/null | xargs)
  if [[ -n "$last_cmd" ]]; then
    echo ""
    ai "Briefly explain this command: $last_cmd"
  fi
}
zle -N _aios_explain_last
bindkey '^E' _aios_explain_last

# ── aios-context: Update AI context about current directory ──────────────────
aios-context() {
  local cwd="$PWD"
  local files
  files=$(ls -1 "$cwd" 2>/dev/null | head -20 | tr '\n' ', ')
  python3 -c "
import json, socket
from pathlib import Path
sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
sock_path = Path('$AIOS_DIR') / 'daemon.sock'
try:
    sock.connect(str(sock_path))
    payload = {'action': 'context_set', 'file': '$cwd'}
    sock.sendall(json.dumps(payload).encode())
    sock.shutdown(socket.SHUT_WR)
    sock.recv(1024)
except Exception:
    pass
finally:
    sock.close()
" 2>/dev/null
}

# Auto-update context on cd
chpwd() {
  aios-context 2>/dev/null &
}

# ── Quick helpers ─────────────────────────────────────────────────────────────
# Ask about a file
aifile() {
  [[ -z "$1" ]] && { echo "Usage: aifile <path> [question]"; return 1; }
  local file="$1"
  local question="${2:-Summarize this file}"
  ai "$question: $(cat "$file" 2>/dev/null | head -100)"
}

# Fix last failed command
aifix() {
  local last_cmd
  local last_error
  last_cmd=$(fc -ln -1 2>/dev/null | xargs)
  ai "This command failed: '$last_cmd' — suggest a fix"
}

# Generate a script
aiscript() {
  [[ -z "$1" ]] && { echo "Usage: aiscript <description> [output_file]"; return 1; }
  local desc="$1"
  local outfile="${2:-/tmp/aios_script.sh}"
  aicode "Write a bash script that: $desc. Output only the script, no explanation." > "$outfile"
  chmod +x "$outfile"
  echo "Script saved to: $outfile"
  echo "Run with: bash $outfile"
}

# Summarize clipboard content
aiclip() {
  local content
  content=$(wl-paste 2>/dev/null || xclip -o 2>/dev/null || echo "")
  [[ -z "$content" ]] && { echo "Clipboard is empty"; return 1; }
  ai "Summarize or explain this: $content"
}
