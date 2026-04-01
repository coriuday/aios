#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  aios — AIOS Command Line Interface
#  Usage: aios <command> [args]
# ══════════════════════════════════════════════════════════════════════════════

AIOS_DIR="${AIOS_DIR:-$HOME/.aios}"
AIOS_VERSION="0.0.1"
SOCKET_PATH="$AIOS_DIR/daemon.sock"

# ── Colors ────────────────────────────────────────────────────────────────────
C_CYAN='\033[0;36m'; C_GREEN='\033[0;32m'; C_RED='\033[0;31m'
C_YELLOW='\033[1;33m'; C_BOLD='\033[1m'; C_DIM='\033[2m'; C_RESET='\033[0m'

log()  { echo -e "${C_CYAN}[aios]${C_RESET} $*"; }
ok()   { echo -e "${C_GREEN}✓${C_RESET} $*"; }
err()  { echo -e "${C_RED}✗${C_RESET} $*" >&2; }
warn() { echo -e "${C_YELLOW}!${C_RESET} $*"; }

# ── Socket query ──────────────────────────────────────────────────────────────
daemon_query() {
  local payload="$1"
  if [[ ! -S "$SOCKET_PATH" ]]; then
    err "AIOS daemon not running. Start with: systemctl --user start aios-daemon"
    return 1
  fi
  echo "$payload" | socat - "UNIX-CONNECT:$SOCKET_PATH" 2>/dev/null || \
    python3 -c "
import socket, sys, json
sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
sock.connect('$SOCKET_PATH')
sock.sendall(sys.stdin.buffer.read())
sock.shutdown(socket.SHUT_WR)
chunks = []
while True:
    d = sock.recv(65536)
    if not d: break
    chunks.append(d)
sock.close()
sys.stdout.buffer.write(b''.join(chunks))
"
}

# ── Commands ──────────────────────────────────────────────────────────────────
cmd_status() {
  log "Querying AIOS daemon status..."
  local result
  result=$(daemon_query '{"action":"status"}' 2>/dev/null)
  if [[ -z "$result" ]]; then
    err "Cannot connect to daemon."
    return 1
  fi
  local status ollama uptime model
  status=$(echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('status','unknown'))")
  ollama=$(echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('ollama','unknown'))")
  uptime=$(echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('uptime','N/A'))")
  model=$(echo "$result"  | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('default_model','N/A'))")
  models=$(echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(', '.join(d.get('models',[])))")

  echo -e "\n${C_BOLD}AIOS Status${C_RESET}"
  echo -e "  Daemon:        ${C_GREEN}${status}${C_RESET}"
  echo -e "  Uptime:        ${C_DIM}${uptime}${C_RESET}"
  echo -e "  Ollama:        $([ "$ollama" = "online" ] && echo "${C_GREEN}online${C_RESET}" || echo "${C_RED}offline${C_RESET}")"
  echo -e "  Default model: ${C_CYAN}${model}${C_RESET}"
  [[ -n "$models" ]] && echo -e "  Loaded models: ${C_DIM}${models}${C_RESET}"
  echo -e "  Version:       ${C_DIM}${AIOS_VERSION}${C_RESET}\n"
}

cmd_models() {
  local result
  result=$(daemon_query '{"action":"models"}' 2>/dev/null)
  echo -e "\n${C_BOLD}Available Models${C_RESET}"
  echo "$result" | python3 -c "
import sys, json
d = json.load(sys.stdin)
models = d.get('models', [])
if not models:
    print('  No models loaded. Run: ollama pull llama3.2:3b')
else:
    for m in models:
        print(f'  • {m}')
print()
"
}

cmd_memory() {
  local result
  result=$(daemon_query '{"action":"memory","op":"list"}' 2>/dev/null)
  echo -e "\n${C_BOLD}Recent Memory${C_RESET}"
  echo "$result" | python3 -c "
import sys, json
d = json.load(sys.stdin)
interactions = d.get('interactions', [])
if not interactions:
    print('  No interactions yet.')
else:
    for i in interactions[-15:]:
        role = i['role']
        ts   = i.get('timestamp','')[:16]
        text = i['content'][:90].replace('\n',' ')
        if len(i['content']) > 90: text += '...'
        color = '\033[0;36m' if role == 'assistant' else '\033[0;32m'
        print(f'  {color}{role:12}\033[0m \033[2m{ts}\033[0m  {text}')
print()
"
}

cmd_chat() {
  log "Opening AIOS Web UI..."
  xdg-open "http://localhost:3000" 2>/dev/null || \
  firefox "http://localhost:3000" 2>/dev/null || \
  echo "Open http://localhost:3000 in your browser"
}

cmd_pull() {
  local model="${1:-llama3.2:3b}"
  log "Pulling model: $model"
  ollama pull "$model"
}

cmd_start() {
  log "Starting AIOS daemon..."
  systemctl --user start aios-daemon && ok "Daemon started" || \
  python3 "$AIOS_DIR/core/ai-daemon/aios-daemon.py" &
}

cmd_stop() {
  log "Stopping AIOS daemon..."
  systemctl --user stop aios-daemon && ok "Daemon stopped"
}

cmd_restart() {
  log "Restarting AIOS daemon..."
  systemctl --user restart aios-daemon && ok "Daemon restarted" || {
    cmd_stop; sleep 1; cmd_start
  }
}

cmd_logs() {
  local lines="${1:-50}"
  if journalctl --user -u aios-daemon -n "$lines" --no-pager 2>/dev/null; then
    return
  fi
  tail -n "$lines" "$AIOS_DIR/logs/daemon.log" 2>/dev/null || \
    err "No logs found at $AIOS_DIR/logs/daemon.log"
}

cmd_update() {
  log "Updating AIOS..."
  if [[ -d "$AIOS_DIR/../.git" ]]; then
    git -C "$AIOS_DIR/.." pull && ok "AIOS updated"
  else
    warn "Not a git repo — pull manually or re-run installer"
  fi
  log "Updating Ollama models..."
  ollama list 2>/dev/null | tail -n +2 | awk '{print $1}' | while read -r model; do
    log "Updating $model..."
    ollama pull "$model" 2>/dev/null
  done
  ok "Update complete"
}

cmd_agents() {
  echo -e "\n${C_BOLD}Available Agents${C_RESET}"
  echo -e "  ${C_CYAN}file_agent${C_RESET}      File search, read, organize"
  echo -e "  ${C_CYAN}system_agent${C_RESET}    System monitoring and management"
  echo -e "  ${C_CYAN}code_agent${C_RESET}      Code generation and review"
  echo -e "  ${C_CYAN}research_agent${C_RESET}  Information gathering and synthesis\n"
}

cmd_config() {
  local editor="${EDITOR:-nvim}"
  $editor "$HOME/.config/aios/aios.conf"
}

cmd_help() {
  cat << EOF

${C_BOLD}${C_CYAN}AIOS — AI-Native Operating System CLI${C_RESET}
${C_DIM}Version ${AIOS_VERSION}${C_RESET}

${C_BOLD}Usage:${C_RESET}
  aios <command> [options]

${C_BOLD}Commands:${C_RESET}
  ${C_CYAN}status${C_RESET}              Show AIOS daemon status & loaded models
  ${C_CYAN}models${C_RESET}              List available Ollama models
  ${C_CYAN}memory${C_RESET}              Show recent AI interaction history
  ${C_CYAN}chat${C_RESET}                Open Web UI in browser
  ${C_CYAN}agents${C_RESET}              List available AI agents
  ${C_CYAN}pull <model>${C_RESET}        Pull/update an Ollama model
  ${C_CYAN}start${C_RESET}               Start the AIOS daemon
  ${C_CYAN}stop${C_RESET}                Stop the AIOS daemon
  ${C_CYAN}restart${C_RESET}             Restart the AIOS daemon
  ${C_CYAN}logs [n]${C_RESET}            Show last n daemon log lines (default: 50)
  ${C_CYAN}update${C_RESET}              Update AIOS and all models
  ${C_CYAN}config${C_RESET}              Open AIOS config in editor
  ${C_CYAN}help${C_RESET}                Show this help

${C_BOLD}AI Shell:${C_RESET}
  ${C_CYAN}ai "query"${C_RESET}          Ask AI a question
  ${C_CYAN}ai --code "..."${C_RESET}     Code generation mode
  ${C_CYAN}ai --voice${C_RESET}          Voice input mode
  ${C_CYAN}ai -i${C_RESET}               Interactive REPL

${C_BOLD}Examples:${C_RESET}
  aios status
  aios pull qwen2.5-coder:7b
  ai "what processes are using the most memory"
  ai --code "write a Python HTTP server"
  aios logs 100

EOF
}

# ── Main ──────────────────────────────────────────────────────────────────────
main() {
  local cmd="${1:-help}"
  shift || true

  case "$cmd" in
    status)   cmd_status  "$@" ;;
    models)   cmd_models  "$@" ;;
    memory)   cmd_memory  "$@" ;;
    chat)     cmd_chat    "$@" ;;
    agents)   cmd_agents  "$@" ;;
    pull)     cmd_pull    "$@" ;;
    start)    cmd_start   "$@" ;;
    stop)     cmd_stop    "$@" ;;
    restart)  cmd_restart "$@" ;;
    logs)     cmd_logs    "$@" ;;
    update)   cmd_update  "$@" ;;
    config)   cmd_config  "$@" ;;
    help|--help|-h) cmd_help ;;
    *)
      err "Unknown command: $cmd"
      cmd_help
      exit 1
      ;;
  esac
}

main "$@"
