#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  AIOS AI Launcher — Rofi-based AI command palette
# ══════════════════════════════════════════════════════════════════════════════

AIOS_DIR="${AIOS_DIR:-$HOME/.aios}"
VOICE_MODE="${1}"

# ── Quick Actions Menu ────────────────────────────────────────────────────────
show_actions_menu() {
  local actions=(
    "🤖  Ask AI anything"
    "💻  Generate code"
    "📁  File operations"
    "🖥️  System info"
    "🔍  Search files"
    "📋  Summarize clipboard"
    "🎤  Voice input"
    "⚙️  AIOS settings"
    "📊  AIOS status"
    "📚  Memory / History"
    "🌐  Open Web UI"
    "🔄  Reload AIOS"
  )

  printf '%s\n' "${actions[@]}" | \
    rofi -dmenu \
         -p "  AIOS" \
         -theme ~/.config/rofi/aios.rasi \
         -i
}

# ── AI Query Input ─────────────────────────────────────────────────────────────
get_ai_query() {
  local placeholder="${1:-Ask AI anything...}"
  rofi -dmenu \
       -p " " \
       -theme ~/.config/rofi/aios.rasi \
       -no-fixed-num-lines \
       -l 0 \
       -placeholder "$placeholder"
}

# ── Execute Action ────────────────────────────────────────────────────────────
execute_action() {
  local action="$1"

  case "$action" in
    *"Ask AI anything"*)
      local query
      query=$(get_ai_query "Ask anything...")
      [[ -n "$query" ]] && kitty -e bash -c "aish '$query'; read -p 'Press enter to close...'"
      ;;

    *"Generate code"*)
      local query
      query=$(get_ai_query "Describe the code you need...")
      [[ -n "$query" ]] && kitty -e bash -c "aish --code '$query'; read -p 'Press enter to close...'"
      ;;

    *"File operations"*)
      local query
      query=$(get_ai_query "File task (e.g. find all Python files)...")
      [[ -n "$query" ]] && kitty -e bash -c "aish '$query'; read -p 'Press enter to close...'"
      ;;

    *"System info"*)
      kitty -e bash -c "aios status; echo; aish 'summarize my current system resources'; read -p 'Press enter...'"
      ;;

    *"Search files"*)
      local query
      query=$(get_ai_query "Search for files containing...")
      [[ -n "$query" ]] && kitty -e bash -c "aish 'find files related to: $query'; read -p 'Press enter...'"
      ;;

    *"Summarize clipboard"*)
      kitty -e bash -c "
        content=\$(wl-paste 2>/dev/null)
        if [[ -n \"\$content\" ]]; then
          aish \"Summarize or explain this: \$content\"
        else
          echo 'Clipboard is empty'
        fi
        read -p 'Press enter to close...'
      "
      ;;

    *"Voice input"*)
      kitty -e bash -c "aish --voice"
      ;;

    *"AIOS settings"*)
      kitty -e bash -c "\${EDITOR:-nvim} ~/.config/aios/aios.conf"
      ;;

    *"AIOS status"*)
      kitty -e bash -c "aios status; read -p 'Press enter to close...'"
      ;;

    *"Memory / History"*)
      kitty -e bash -c "aios memory; read -p 'Press enter to close...'"
      ;;

    *"Open Web UI"*)
      xdg-open "http://localhost:3000" &
      ;;

    *"Reload AIOS"*)
      notify-send "AIOS" "Reloading daemon..." --icon=computer
      systemctl --user restart aios-daemon
      notify-send "AIOS" "Daemon reloaded." --icon=computer
      ;;
  esac
}

# ── Voice Mode ────────────────────────────────────────────────────────────────
run_voice_mode() {
  kitty -e bash -c "
    echo '🎤 AIOS Voice Mode'
    echo 'Speak your command...'
    aish --voice
  "
}

# ── Main ──────────────────────────────────────────────────────────────────────
main() {
  if [[ "$VOICE_MODE" == "--voice" ]]; then
    run_voice_mode
    exit 0
  fi

  local selected
  selected=$(show_actions_menu)

  [[ -z "$selected" ]] && exit 0

  execute_action "$selected"
}

main
