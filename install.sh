#!/usr/bin/env bash
# =============================================================================
#  AIOS Installer — AI-Native Operating System
#  Base: Arch Linux + Omarchy-inspired UI + Local AI Stack
# =============================================================================

set -euo pipefail

# ── Colors ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
RESET='\033[0m'

# ── Config ────────────────────────────────────────────────────────────────────
AIOS_VERSION="0.0.1"
AIOS_DIR="$HOME/.aios"
AIOS_CONFIG="$HOME/.config/aios"
AIOS_LOG="/tmp/aios-install.log"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── Helpers ───────────────────────────────────────────────────────────────────
log()     { echo -e "${GREEN}[AIOS]${RESET} $*" | tee -a "$AIOS_LOG"; }
warn()    { echo -e "${YELLOW}[WARN]${RESET} $*" | tee -a "$AIOS_LOG"; }
error()   { echo -e "${RED}[ERROR]${RESET} $*" | tee -a "$AIOS_LOG"; exit 1; }
section() { echo -e "\n${BOLD}${CYAN}━━━ $* ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}\n"; }

# ── Banner ────────────────────────────────────────────────────────────────────
print_banner() {
  echo -e "${CYAN}"
  cat << 'EOF'
    ___    ____  ____  _____
   /   |  /  _/ / __ \/ ___/
  / /| |  / /  / / / /\__ \
 / ___ |_/ /  / /_/ /___/ /
/_/  |_/___/  \____//____/

  AI-Native Operating System
  Version: 0.0.1  |  Base: Arch Linux
EOF
  echo -e "${RESET}"
}

# ── Preflight Checks ──────────────────────────────────────────────────────────
preflight_checks() {
  section "Preflight Checks"

  # Check if Arch Linux
  if ! command -v pacman &>/dev/null; then
    error "This installer requires Arch Linux (pacman not found)"
  fi
  log "✓ Arch Linux detected"

  # Check internet
  if ! ping -c 1 archlinux.org &>/dev/null 2>&1; then
    error "No internet connection. Please connect and retry."
  fi
  log "✓ Internet connection verified"

  # Check not running as root
  if [[ "$EUID" -eq 0 ]]; then
    error "Do not run as root. Run as your regular user."
  fi
  log "✓ Running as user: $USER"

  # Check disk space (need at least 20GB free)
  FREE_GB=$(df -BG / | tail -1 | awk '{print $4}' | tr -d 'G')
  if [[ "$FREE_GB" -lt 20 ]]; then
    warn "Low disk space: ${FREE_GB}GB free. Recommend 20GB+."
  else
    log "✓ Disk space: ${FREE_GB}GB available"
  fi

  # Detect GPU
  detect_gpu
}

detect_gpu() {
  log "Detecting GPU..."
  if lspci 2>/dev/null | grep -qi nvidia; then
    GPU_TYPE="nvidia"
    log "✓ NVIDIA GPU detected"
  elif lspci 2>/dev/null | grep -qi "amd\|radeon"; then
    GPU_TYPE="amd"
    log "✓ AMD GPU detected"
  elif lspci 2>/dev/null | grep -qi intel; then
    GPU_TYPE="intel"
    log "✓ Intel GPU detected"
  else
    GPU_TYPE="none"
    warn "No dedicated GPU detected — AI will run on CPU (slower)"
  fi
  export GPU_TYPE
}

# ── Package Installation ───────────────────────────────────────────────────────
install_base_packages() {
  section "Installing Base Packages"

  log "Updating system..."
  sudo pacman -Syu --noconfirm 2>>"$AIOS_LOG"

  log "Installing base packages..."
  sudo pacman -S --noconfirm --needed \
    base-devel git curl wget unzip zip \
    python python-pip python-virtualenv \
    nodejs npm \
    sqlite \
    jq \
    fzf \
    ripgrep \
    fd \
    bat \
    eza \
    zsh \
    tmux \
    htop \
    neofetch \
    2>>"$AIOS_LOG" || warn "Some base packages may have failed"

  log "✓ Base packages installed"
}

install_ui_packages() {
  section "Installing UI Packages"

  log "Installing Hyprland & Wayland stack..."
  sudo pacman -S --noconfirm --needed \
    hyprland \
    xdg-desktop-portal-hyprland \
    waybar \
    wofi \
    dunst \
    kitty \
    nautilus \
    grim \
    slurp \
    wl-clipboard \
    brightnessctl \
    playerctl \
    pipewire \
    pipewire-pulse \
    wireplumber \
    polkit-gnome \
    qt5-wayland \
    qt6-wayland \
    nwg-look \
    hyprpaper \
    2>>"$AIOS_LOG" || warn "Some UI packages may have failed"

  # Fonts
  log "Installing fonts..."
  sudo pacman -S --noconfirm --needed \
    ttf-jetbrains-mono-nerd \
    ttf-nerd-fonts-symbols \
    noto-fonts \
    noto-fonts-emoji \
    2>>"$AIOS_LOG" || warn "Some fonts may have failed"

  log "✓ UI packages installed"
}

install_aur_helper() {
  section "Installing AUR Helper (yay)"

  if command -v yay &>/dev/null; then
    log "✓ yay already installed"
    return
  fi

  log "Building yay from AUR..."
  cd /tmp
  git clone https://aur.archlinux.org/yay.git 2>>"$AIOS_LOG"
  cd yay
  makepkg -si --noconfirm 2>>"$AIOS_LOG"
  cd "$REPO_DIR"
  log "✓ yay installed"
}

install_aur_packages() {
  section "Installing AUR Packages"

  log "Installing AUR packages via yay..."
  yay -S --noconfirm --needed \
    rofi-wayland \
    hyprshot \
    wlogout \
    swaylock-effects \
    2>>"$AIOS_LOG" || warn "Some AUR packages may have failed"

  log "✓ AUR packages installed"
}

# ── AI Stack ──────────────────────────────────────────────────────────────────
install_ollama() {
  section "Installing Ollama (Local LLM Runtime)"

  if command -v ollama &>/dev/null; then
    log "✓ Ollama already installed"
  else
    log "Installing Ollama..."
    curl -fsSL https://ollama.ai/install.sh | sh 2>>"$AIOS_LOG"
    log "✓ Ollama installed"
  fi

  # Enable and start service
  sudo systemctl enable ollama 2>>"$AIOS_LOG" || true
  sudo systemctl start ollama 2>>"$AIOS_LOG" || true

  log "Pulling default models (this may take a while)..."
  log "Pulling llama3.2:3b (general assistant)..."
  ollama pull llama3.2:3b 2>>"$AIOS_LOG" || warn "Failed to pull llama3.2:3b"

  log "Pulling qwen2.5-coder:7b (code assistant)..."
  ollama pull qwen2.5-coder:7b 2>>"$AIOS_LOG" || warn "Failed to pull qwen2.5-coder:7b"

  log "✓ Ollama setup complete"
}

install_open_webui() {
  section "Installing Open WebUI"

  if command -v docker &>/dev/null; then
    log "Installing Open WebUI via Docker..."
    docker run -d \
      --name open-webui \
      --restart always \
      -p 3000:8080 \
      -v open-webui:/app/backend/data \
      --network host \
      ghcr.io/open-webui/open-webui:main \
      2>>"$AIOS_LOG" || warn "Open WebUI Docker install failed"
  else
    log "Installing Open WebUI via pip..."
    pip install open-webui 2>>"$AIOS_LOG" || warn "open-webui pip install failed"
  fi

  log "✓ Open WebUI setup"
}

install_voice_stack() {
  section "Installing Voice Stack"

  log "Installing Whisper.cpp dependencies..."
  sudo pacman -S --noconfirm --needed \
    ffmpeg \
    portaudio \
    2>>"$AIOS_LOG" || warn "Voice deps failed"

  log "Installing Python voice packages..."
  pip install --user \
    openai-whisper \
    sounddevice \
    numpy \
    piper-tts \
    2>>"$AIOS_LOG" || warn "Python voice packages failed"

  log "✓ Voice stack installed"
}

install_python_ai_deps() {
  section "Installing Python AI Dependencies"

  pip install --user \
    ollama \
    langchain \
    langchain-community \
    langchain-ollama \
    chromadb \
    sentence-transformers \
    watchdog \
    rich \
    typer \
    httpx \
    pydantic \
    aiofiles \
    2>>"$AIOS_LOG" || warn "Some Python AI packages failed"

  log "✓ Python AI dependencies installed"
}

# ── AIOS Core ─────────────────────────────────────────────────────────────────
install_aios_core() {
  section "Installing AIOS Core"

  log "Creating AIOS directories..."
  mkdir -p "$AIOS_DIR"/{memory,logs,models,tools,cache}
  mkdir -p "$AIOS_CONFIG"

  log "Copying AIOS configurations..."
  cp -r "$REPO_DIR/config/"* "$AIOS_CONFIG/" 2>>"$AIOS_LOG" || true

  log "Installing AIOS daemon..."
  cp -r "$REPO_DIR/core/" "$AIOS_DIR/core/"

  log "Installing Python dependencies for AIOS daemon..."
  if [[ -f "$AIOS_DIR/core/ai-daemon/requirements.txt" ]]; then
    pip install --user -r "$AIOS_DIR/core/ai-daemon/requirements.txt" 2>>"$AIOS_LOG" || true
  fi

  log "Installing AIOS systemd services..."
  cp "$REPO_DIR/services/"*.service /tmp/ 2>/dev/null || true
  for service in /tmp/aios-*.service; do
    [[ -f "$service" ]] && sudo cp "$service" /etc/systemd/system/
  done

  log "Setting up AIOS CLI..."
  sudo cp "$REPO_DIR/scripts/aios-cli.sh" /usr/local/bin/aios
  sudo cp "$REPO_DIR/core/ai-shell/aish.py" /usr/local/bin/aish-py
  sudo cp "$REPO_DIR/scripts/ai-cmd.sh" /usr/local/bin/ai
  sudo chmod +x /usr/local/bin/aios /usr/local/bin/ai

  sudo systemctl daemon-reload
  sudo systemctl enable aios-daemon 2>>"$AIOS_LOG" || warn "Could not enable aios-daemon"
  sudo systemctl start aios-daemon 2>>"$AIOS_LOG" || warn "Could not start aios-daemon"

  log "✓ AIOS core installed"
}

# ── UI Configuration ──────────────────────────────────────────────────────────
configure_ui() {
  section "Configuring UI"

  local config_dir="$HOME/.config"
  mkdir -p "$config_dir"

  log "Copying Hyprland config..."
  mkdir -p "$config_dir/hypr"
  cp "$REPO_DIR/ui/hyprland/"* "$config_dir/hypr/" 2>>"$AIOS_LOG" || true

  log "Copying Waybar config..."
  mkdir -p "$config_dir/waybar"
  cp "$REPO_DIR/ui/waybar/"* "$config_dir/waybar/" 2>>"$AIOS_LOG" || true

  log "Copying Rofi config..."
  mkdir -p "$config_dir/rofi"
  cp "$REPO_DIR/ui/rofi/"* "$config_dir/rofi/" 2>>"$AIOS_LOG" || true

  log "Copying Kitty config..."
  mkdir -p "$config_dir/kitty"
  cp "$REPO_DIR/ui/kitty/"* "$config_dir/kitty/" 2>>"$AIOS_LOG" || true

  log "Copying Dunst config..."
  mkdir -p "$config_dir/dunst"
  cp "$REPO_DIR/ui/dunst/"* "$config_dir/dunst/" 2>>"$AIOS_LOG" || true

  log "Copying Neovim config..."
  mkdir -p "$config_dir/nvim"
  cp "$REPO_DIR/ui/neovim/"* "$config_dir/nvim/" 2>>"$AIOS_LOG" || true

  log "✓ UI configured"
}

# ── Shell Setup ───────────────────────────────────────────────────────────────
configure_shell() {
  section "Configuring Shell (Zsh)"

  if ! command -v zsh &>/dev/null; then
    sudo pacman -S --noconfirm zsh
  fi

  # Install Oh My Zsh if not present
  if [[ ! -d "$HOME/.oh-my-zsh" ]]; then
    log "Installing Oh My Zsh..."
    sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" "" --unattended 2>>"$AIOS_LOG" || true
  fi

  # Add AIOS zsh integration
  log "Adding AIOS shell integration..."
  cat >> "$HOME/.zshrc" << 'ZSHEOF'

# ── AIOS Shell Integration ────────────────────────────────────────────
source "$HOME/.aios/core/ai-shell/aish.zsh" 2>/dev/null || true

# AIOS aliases
alias ai='aish'
alias aios-chat='open http://localhost:3000'
alias models='aios models'

# Better defaults
alias ls='eza --icons --group-directories-first'
alias ll='eza -la --icons --group-directories-first'
alias cat='bat'
alias grep='rg'
alias find='fd'

# AIOS environment
export AIOS_DIR="$HOME/.aios"
export AIOS_MODEL="${AIOS_MODEL:-llama3.2:3b}"
export OLLAMA_HOST="${OLLAMA_HOST:-http://localhost:11434}"
ZSHEOF

  # Set zsh as default shell
  if [[ "$SHELL" != "$(which zsh)" ]]; then
    log "Setting zsh as default shell..."
    chsh -s "$(which zsh)" 2>>"$AIOS_LOG" || warn "Could not change shell. Run: chsh -s $(which zsh)"
  fi

  log "✓ Shell configured"
}

# ── Hyprland Autostart ────────────────────────────────────────────────────────
setup_display_manager() {
  section "Setting Up Display Manager"

  # Create Hyprland session for SDDM/GDM or direct TTY start
  sudo mkdir -p /usr/share/wayland-sessions/
  sudo tee /usr/share/wayland-sessions/hyprland.desktop > /dev/null << 'EOF'
[Desktop Entry]
Name=Hyprland
Comment=An intelligent dynamic tiling Wayland compositor
Exec=Hyprland
Type=Application
EOF

  # Auto-start Hyprland from TTY1 if no DM
  cat >> "$HOME/.bash_profile" << 'EOF'

# Auto-start Hyprland on login from TTY1
if [ -z "${WAYLAND_DISPLAY}" ] && [ "${XDG_VTNR}" -eq 1 ]; then
  exec Hyprland
fi
EOF

  cat >> "$HOME/.zprofile" << 'EOF'

# Auto-start Hyprland on login from TTY1
if [ -z "${WAYLAND_DISPLAY}" ] && [ "${XDG_VTNR}" -eq 1 ]; then
  exec Hyprland
fi
EOF

  log "✓ Display manager / session configured"
}

# ── GPU-specific setup ────────────────────────────────────────────────────────
setup_gpu() {
  section "GPU Setup: $GPU_TYPE"

  case "$GPU_TYPE" in
    nvidia)
      log "Installing NVIDIA drivers..."
      sudo pacman -S --noconfirm --needed \
        nvidia nvidia-utils nvidia-settings \
        cuda cudnn \
        2>>"$AIOS_LOG" || warn "NVIDIA packages failed"
      log "✓ NVIDIA setup complete"
      ;;
    amd)
      log "Installing AMD ROCm for GPU compute..."
      sudo pacman -S --noconfirm --needed \
        rocm-opencl-runtime \
        rocm-hip-runtime \
        2>>"$AIOS_LOG" || warn "AMD ROCm packages failed"
      log "✓ AMD ROCm setup complete"
      ;;
    intel)
      log "Intel GPU — using integrated graphics"
      sudo pacman -S --noconfirm --needed \
        intel-media-driver \
        2>>"$AIOS_LOG" || warn "Intel GPU packages failed"
      ;;
    *)
      warn "No GPU — AI will run on CPU only"
      ;;
  esac
}

# ── Summary ───────────────────────────────────────────────────────────────────
print_summary() {
  section "Installation Complete!"

  echo -e "${GREEN}${BOLD}"
  cat << 'EOF'
  ╔══════════════════════════════════════════════╗
  ║          AIOS SUCCESSFULLY INSTALLED!        ║
  ╚══════════════════════════════════════════════╝
EOF
  echo -e "${RESET}"

  echo -e "${BOLD}What was installed:${RESET}"
  echo -e "  ✅ Arch base packages"
  echo -e "  ✅ Hyprland Wayland compositor"
  echo -e "  ✅ Waybar + Rofi + Kitty + Dunst"
  echo -e "  ✅ Ollama local LLM runtime"
  echo -e "  ✅ AI models (llama3.2:3b, qwen2.5-coder:7b)"
  echo -e "  ✅ Voice stack (Whisper + Piper)"
  echo -e "  ✅ AIOS daemon + CLI tools"
  echo -e "  ✅ AI shell integration"

  echo -e "\n${BOLD}Quick start:${RESET}"
  echo -e "  ${CYAN}ai \"what files did I edit today\"${RESET}     # AI shell query"
  echo -e "  ${CYAN}aios status${RESET}                           # Check AIOS health"
  echo -e "  ${CYAN}aios chat${RESET}                             # Open Web UI"

  echo -e "\n${BOLD}Reboot to start Hyprland:${RESET}"
  echo -e "  ${CYAN}sudo reboot${RESET}"

  echo -e "\n${YELLOW}Log file: $AIOS_LOG${RESET}\n"
}

# ── Main ──────────────────────────────────────────────────────────────────────
main() {
  print_banner

  echo -e "${BOLD}This will install AIOS on your Arch Linux system.${RESET}"
  echo -e "Components: Hyprland, Ollama, AI Shell, Voice, AIOS Daemon\n"

  read -rp "Continue? [y/N] " confirm
  [[ "$confirm" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 0; }

  > "$AIOS_LOG"

  preflight_checks
  install_base_packages
  install_aur_helper
  install_ui_packages
  install_aur_packages
  setup_gpu
  install_ollama
  install_voice_stack
  install_python_ai_deps
  install_aios_core
  configure_ui
  configure_shell
  setup_display_manager
  install_open_webui

  print_summary
}

main "$@"
