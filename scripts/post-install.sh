#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  AIOS Post-Install Setup — run after install.sh to finalize user services
# ══════════════════════════════════════════════════════════════════════════════
set -euo pipefail

AIOS_DIR="${AIOS_DIR:-$HOME/.aios}"
GREEN='\033[0;32m'; CYAN='\033[0;36m'; YELLOW='\033[1;33m'; RESET='\033[0m'

log()  { echo -e "${GREEN}[setup]${RESET} $*"; }
warn() { echo -e "${YELLOW}[warn]${RESET}  $*"; }

log "Running AIOS post-install setup..."

# ── 1. Create directory structure ─────────────────────────────────────────────
log "Creating AIOS directory tree..."
mkdir -p "$AIOS_DIR"/{memory,logs,models,tools,cache,assets}
mkdir -p "$HOME/.config/aios"
mkdir -p "$HOME/.config/hypr"
mkdir -p "$HOME/.config/waybar/scripts"
mkdir -p "$HOME/.config/rofi"
mkdir -p "$HOME/.config/kitty"
mkdir -p "$HOME/.config/dunst"
mkdir -p "$HOME/.config/nvim"
mkdir -p "$HOME/Pictures/Screenshots"

# ── 2. Copy configs ────────────────────────────────────────────────────────────
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

log "Installing configs..."
cp -n "$REPO_DIR/config/aios.conf"          "$HOME/.config/aios/aios.conf"           2>/dev/null || true
cp    "$REPO_DIR/ui/hyprland/hyprland.conf" "$HOME/.config/hypr/hyprland.conf"
cp    "$REPO_DIR/ui/hyprland/keybinds.conf" "$HOME/.config/hypr/keybinds.conf"
cp    "$REPO_DIR/ui/hyprland/hyprpaper.conf""$HOME/.config/hypr/hyprpaper.conf"
cp    "$REPO_DIR/ui/waybar/config"          "$HOME/.config/waybar/config"
cp    "$REPO_DIR/ui/waybar/style.css"       "$HOME/.config/waybar/style.css"
cp    "$REPO_DIR/ui/waybar/scripts/aios-status.sh" "$HOME/.config/waybar/scripts/aios-status.sh"
chmod +x "$HOME/.config/waybar/scripts/aios-status.sh"
cp    "$REPO_DIR/ui/rofi/aios.rasi"         "$HOME/.config/rofi/aios.rasi"
cp    "$REPO_DIR/ui/rofi/colors.rasi"       "$HOME/.config/rofi/colors.rasi"
cp    "$REPO_DIR/ui/rofi/ai-launcher.sh"    "$HOME/.config/rofi/ai-launcher.sh"
chmod +x "$HOME/.config/rofi/ai-launcher.sh"
cp    "$REPO_DIR/ui/kitty/kitty.conf"       "$HOME/.config/kitty/kitty.conf"
cp    "$REPO_DIR/ui/dunst/dunstrc"          "$HOME/.config/dunst/dunstrc"
cp    "$REPO_DIR/ui/neovim/init.lua"        "$HOME/.config/nvim/init.lua"

# ── 3. Install AIOS core into ~/.aios ─────────────────────────────────────────
log "Copying AIOS core..."
cp -r "$REPO_DIR/core"    "$AIOS_DIR/"
cp -r "$REPO_DIR/scripts" "$AIOS_DIR/"
chmod +x "$AIOS_DIR/scripts/"*.sh

# ── 4. Install CLI binaries ────────────────────────────────────────────────────
log "Installing CLI tools..."
sudo cp "$REPO_DIR/scripts/aios-cli.sh"  /usr/local/bin/aios
sudo cp "$REPO_DIR/scripts/ai-cmd.sh"    /usr/local/bin/ai
sudo chmod +x /usr/local/bin/aios /usr/local/bin/ai

# Create aish wrapper
cat > /tmp/aish_wrapper << 'EOF'
#!/usr/bin/env bash
exec python3 "${AIOS_DIR:-$HOME/.aios}/core/ai-shell/aish.py" "$@"
EOF
sudo cp /tmp/aish_wrapper /usr/local/bin/aish
sudo chmod +x /usr/local/bin/aish

# ── 5. Install user systemd service ───────────────────────────────────────────
log "Installing systemd user service..."
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/aios-daemon.service" << EOF
[Unit]
Description=AIOS Daemon — AI-Native OS Core Service
After=network.target

[Service]
Type=simple
Environment="AIOS_DIR=$AIOS_DIR"
Environment="OLLAMA_HOST=http://localhost:11434"
Environment="AIOS_MODEL=llama3.2:3b"
Environment="AIOS_VERSION=0.0.1"
ExecStart=/usr/bin/python3 $AIOS_DIR/core/ai-daemon/aios-daemon.py
Restart=on-failure
RestartSec=5s

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable aios-daemon
systemctl --user start  aios-daemon && log "✓ aios-daemon started" || warn "Could not start daemon — check: systemctl --user status aios-daemon"

# ── 6. Shell integration ───────────────────────────────────────────────────────
log "Adding shell integration to ~/.zshrc..."
ZSHRC="$HOME/.zshrc"
if ! grep -q "aios/core/ai-shell/aish.zsh" "$ZSHRC" 2>/dev/null; then
  cat >> "$ZSHRC" << 'ZSHEOF'

# ── AIOS Shell Integration ─────────────────────────────────────────────
source "$HOME/.aios/core/ai-shell/aish.zsh" 2>/dev/null || true
alias ls='eza --icons --group-directories-first'
alias ll='eza -la --icons --group-directories-first'
alias cat='bat --style=plain'
export AIOS_DIR="$HOME/.aios"
ZSHEOF
  log "✓ Shell integration added"
else
  log "Shell integration already present — skipping"
fi

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
echo -e "${GREEN}  AIOS post-install complete!${RESET}"
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
echo ""
echo "  Try it now:"
echo -e "    ${CYAN}aios status${RESET}"
echo -e "    ${CYAN}ai \"what is my system uptime\"${RESET}"
echo -e "    ${CYAN}ai -i${RESET}   (interactive mode)"
echo ""
