#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  AIOS Uninstaller
# ══════════════════════════════════════════════════════════════════════════════
set -euo pipefail

RED='\033[0;31m'; YELLOW='\033[1;33m'; GREEN='\033[0;32m'; RESET='\033[0m'

warn() { echo -e "${YELLOW}[uninstall]${RESET} $*"; }
ok()   { echo -e "${GREEN}[uninstall]${RESET} $*"; }

echo -e "${RED}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
echo -e "${RED}  AIOS Uninstaller${RESET}"
echo -e "${RED}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
echo ""
echo "This will remove AIOS CLI tools, daemon, and configs."
echo -e "${YELLOW}Your ~/.aios/memory/ data will be preserved unless you choose otherwise.${RESET}"
echo ""
read -rp "Continue? [y/N] " confirm
[[ "$confirm" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 0; }

# Stop and disable daemon
warn "Stopping AIOS daemon..."
systemctl --user stop    aios-daemon 2>/dev/null || true
systemctl --user disable aios-daemon 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/aios-daemon.service"
systemctl --user daemon-reload 2>/dev/null || true
ok "Daemon stopped"

# Remove CLI tools
warn "Removing CLI tools..."
sudo rm -f /usr/local/bin/aios /usr/local/bin/ai /usr/local/bin/aish
ok "CLI tools removed"

# Remove configs (with confirmation)
read -rp "Remove ~/.config/aios and UI configs? [y/N] " rm_configs
if [[ "$rm_configs" =~ ^[Yy]$ ]]; then
  rm -rf "$HOME/.config/aios"
  rm -rf "$HOME/.config/hypr"
  rm -rf "$HOME/.config/waybar"
  rm -rf "$HOME/.config/rofi"
  rm -rf "$HOME/.config/kitty"
  rm -rf "$HOME/.config/dunst"
  ok "Configs removed"
fi

# Remove memory data
read -rp "Remove ~/.aios/ (includes AI memory/history)? [y/N] " rm_data
if [[ "$rm_data" =~ ^[Yy]$ ]]; then
  rm -rf "$HOME/.aios"
  ok "AIOS data removed"
else
  warn "Keeping ~/.aios/ — remove manually if desired"
fi

echo ""
ok "AIOS uninstalled. Reboot to fully restore previous session."
