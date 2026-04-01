#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  AIOS Autopilot CLI commands
#  Extends the main `aios` CLI with autopilot-specific commands.
#  Source this from aios-cli.sh or call directly.
# ══════════════════════════════════════════════════════════════════════════════

AUTOPILOT_SOCK="${AIOS_DIR:-$HOME/.aios}/autopilot.sock"
C_CYAN='\033[0;36m'; C_GREEN='\033[0;32m'; C_RED='\033[0;31m'
C_YELLOW='\033[1;33m'; C_BOLD='\033[1m'; C_DIM='\033[2m'; C_RESET='\033[0m'

_ap_query() {
  local payload="$1"
  python3 -c "
import socket, sys, json
sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
try:
    sock.connect('$AUTOPILOT_SOCK')
    sock.sendall(sys.argv[1].encode())
    sock.shutdown(socket.SHUT_WR)
    data = b''
    while True:
        chunk = sock.recv(4096)
        if not chunk: break
        data += chunk
    sock.close()
    print(data.decode())
except Exception as e:
    print(json.dumps({'error': str(e)}))
" "$payload" 2>/dev/null
}

cmd_autopilot_status() {
  local result
  result=$(_ap_query '{"action":"status"}')

  if echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); exit(0 if 'mode' in d else 1)" 2>/dev/null; then
    python3 << PYEOF
import sys, json
result = '''$result'''
d = json.loads(result)
mode    = d.get('mode','?')
score   = d.get('presence', 0)
cycle   = d.get('cycle', 0)
goals   = d.get('goals', {})
learning= d.get('learning', {})

colors = {
    'AUTONOMOUS': '\033[0;31m',
    'ASSISTANT':  '\033[0;32m',
    'WATCHFUL':   '\033[1;33m',
}
c = colors.get(mode, '')
R = '\033[0m'
B = '\033[1m'
D = '\033[2m'

print(f"\n{B}AIOS Autopilot Status{R}")
print(f"  Mode:           {c}{mode}{R}")
print(f"  Presence score: {score:.2f}")
print(f"  Cycles run:     {cycle}")
print(f"  Goals pending:  {goals.get('pending',0)}")
print(f"  Goals done:     {goals.get('done',0)}")
print(f"  Goals failed:   {goals.get('failed',0)}")
print(f"  Trust level:    {learning.get('autonomous_trust',0):.0%}")
print(f"  Success rate:   {learning.get('recent_success_rate','?')}")
print()
PYEOF
  else
    echo -e "${C_RED}✗${C_RESET} Autopilot not running. Start with: systemctl --user start aios-autopilot"
  fi
}

cmd_autopilot_queue() {
  local result
  result=$(_ap_query '{"action":"queue"}')
  echo -e "\n${C_BOLD}Goal Queue${C_RESET}"
  echo "$result" | python3 -c "
import sys, json
d = json.loads(sys.stdin.read())
queue = d.get('queue', [])
if not queue:
    print('  No pending goals.')
else:
    for g in queue:
        status = g.get('status','?')
        title  = g.get('title','?')
        prio   = g.get('priority', 3)
        ptype  = g.get('type','?')
        stars  = '★' * (6 - prio) + '☆' * (prio - 1)
        print(f'  [{ptype:10}] {stars}  {title}')
print()
"
}

cmd_autopilot_history() {
  local result
  result=$(_ap_query '{"action":"history"}')
  echo -e "\n${C_BOLD}Goal History (last 10)${C_RESET}"
  echo "$result" | python3 -c "
import sys, json
d = json.loads(sys.stdin.read())
history = d.get('history', [])
for g in history[-10:]:
    status = g.get('status','?')
    title  = g.get('title','?')[:50]
    icon   = '✅' if status == 'done' else ('❌' if status == 'failed' else '⏳')
    result = (g.get('result') or '')[:60]
    print(f'  {icon}  {title}')
    if result:
        print(f'       {result}')
print()
"
}

cmd_autopilot_override() {
  echo -e "${C_YELLOW}Taking manual control...${C_RESET}"
  _ap_query '{"action":"override"}' > /dev/null
  echo -e "${C_GREEN}✓${C_RESET} AIOS now in ASSISTANT mode — you have control."
}

cmd_autopilot_goal() {
  local title="${1:-}"
  local desc
  if [[ -z "$title" ]]; then
    read -rp "Goal title: " title
    read -rp "Description: " desc
  else
    desc="${2:-$title}"
  fi
  local payload
  payload=$(python3 -c "import json; print(json.dumps({'action':'add_goal','title':'$title','description':'$desc'}))")
  local result
  result=$(_ap_query "$payload")
  echo "$result" | python3 -c "
import sys, json
d = json.loads(sys.stdin.read())
if 'ok' in d:
    print('\033[0;32m✓\033[0m Goal added: $title')
else:
    print('\033[0;31m✗\033[0m', d.get('error','Failed'))
"
}

cmd_autopilot_rule() {
  local rule="${*}"
  if [[ -z "$rule" ]]; then
    read -rp "Enter rule for AIOS to follow: " rule
  fi
  local payload
  payload=$(python3 -c "import json; print(json.dumps({'action':'add_rule','rule':'''$rule'''}))")
  _ap_query "$payload" > /dev/null
  echo -e "${C_GREEN}✓${C_RESET} Rule saved: $rule"
}

cmd_autopilot_feedback() {
  local goal_title="${1:-last action}"
  local positive=true
  read -rp "Was this action good? [Y/n] " yn
  [[ "$yn" =~ ^[Nn]$ ]] && positive=false
  read -rp "Note (optional): " note
  local payload
  payload=$(python3 -c "
import json
print(json.dumps({
    'action': 'feedback',
    'goal_title': '$goal_title',
    'positive': $([[ $positive == true ]] && echo true || echo false),
    'note': '$note'
}))
")
  _ap_query "$payload" > /dev/null
  echo -e "${C_GREEN}✓${C_RESET} Feedback recorded. AIOS is learning."
}

cmd_autopilot_start() {
  echo -e "${C_CYAN}[aios]${C_RESET} Starting autopilot..."
  systemctl --user start aios-autopilot && \
    echo -e "${C_GREEN}✓${C_RESET} Autopilot started" || \
    python3 "$HOME/.aios/core/autopilot/autopilot.py" &
}

cmd_autopilot_stop() {
  systemctl --user stop aios-autopilot && \
    echo -e "${C_GREEN}✓${C_RESET} Autopilot stopped"
}

cmd_autopilot_help() {
  cat << EOF

${C_BOLD}${C_CYAN}AIOS Autopilot Commands${C_RESET}

  ${C_CYAN}aios autopilot status${C_RESET}         Current mode, presence, goal stats
  ${C_CYAN}aios autopilot queue${C_RESET}           Show pending goal queue
  ${C_CYAN}aios autopilot history${C_RESET}         Show completed goals
  ${C_CYAN}aios autopilot override${C_RESET}        Take manual control immediately
  ${C_CYAN}aios autopilot goal "title"${C_RESET}    Add a goal for the agent to pursue
  ${C_CYAN}aios autopilot rule "..."${C_RESET}      Teach AIOS a new behavioral rule
  ${C_CYAN}aios autopilot feedback${C_RESET}        Give feedback on last action
  ${C_CYAN}aios autopilot start${C_RESET}           Start autopilot daemon
  ${C_CYAN}aios autopilot stop${C_RESET}            Stop autopilot daemon

${C_BOLD}Examples:${C_RESET}
  aios autopilot rule "never run package updates without telling me first"
  aios autopilot rule "always use dark mode for notifications"
  aios autopilot goal "find and report all files over 1GB in my home"
  aios autopilot override   # take back control right now

EOF
}

# ── Dispatcher ────────────────────────────────────────────────────────────────
autopilot_main() {
  local subcmd="${1:-status}"
  shift || true
  case "$subcmd" in
    status)   cmd_autopilot_status   ;;
    queue)    cmd_autopilot_queue    ;;
    history)  cmd_autopilot_history  ;;
    override) cmd_autopilot_override ;;
    goal)     cmd_autopilot_goal  "$@" ;;
    rule)     cmd_autopilot_rule  "$@" ;;
    feedback) cmd_autopilot_feedback "$@" ;;
    start)    cmd_autopilot_start   ;;
    stop)     cmd_autopilot_stop    ;;
    help|--help) cmd_autopilot_help ;;
    *)
      echo -e "${C_RED}✗${C_RESET} Unknown autopilot command: $subcmd"
      cmd_autopilot_help
      ;;
  esac
}

# Allow direct invocation
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  autopilot_main "$@"
fi
