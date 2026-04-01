# AIOS Installation Guide

## Prerequisites

- A machine with Arch Linux installed (base system only)
- Internet connection
- At least 20GB free disk space
- Recommended: 8GB+ RAM, dedicated GPU (NVIDIA/AMD)

---

## Step 1 — Install Arch Linux

If you haven't already, install Arch Linux using the official installer:

```bash
# Boot from Arch ISO, then:
archinstall
```

Choose:
- Disk: your drive
- Profile: minimal (no desktop environment — AIOS provides this)
- Network: configure your connection
- User: create a regular user account

---

## Step 2 — Clone and Run AIOS Installer

After booting into your fresh Arch install:

```bash
# Install git first
sudo pacman -S git

# Clone AIOS
git clone https://github.com/yourusername/aios.git
cd aios

# Run installer
chmod +x install.sh
./install.sh
```

The installer will:
1. Install all required packages
2. Set up Hyprland Wayland compositor
3. Install and configure Ollama
4. Pull default AI models
5. Install AIOS daemon and CLI tools
6. Configure your shell (zsh)
7. Set up Neovim with AI plugins

---

## Step 3 — Reboot

```bash
sudo reboot
```

Hyprland will start automatically when you log in from TTY1.

---

## Step 4 — First Use

Once in Hyprland:

| Shortcut | Action |
|----------|--------|
| `Super + Space` | Open AI launcher |
| `Super + Return` | Open terminal (Kitty) |
| `Super + A` | Quick AI query |
| `Super + R` | App launcher |

In the terminal:
```bash
# Check AIOS is running
aios status

# Ask AI something
ai "summarize my system resources"

# Interactive AI session
ai -i

# Generate code
ai --code "write a bash script to backup my home directory"
```

---

## Troubleshooting

### Ollama not responding
```bash
sudo systemctl status ollama
sudo systemctl start ollama
ollama list    # check models are pulled
```

### AIOS daemon not running
```bash
systemctl --user status aios-daemon
systemctl --user start aios-daemon
aios logs 50   # check logs
```

### No models available
```bash
ollama pull llama3.2:3b
ollama pull qwen2.5-coder:7b
```

### Hyprland won't start
Check GPU drivers are installed:
```bash
# NVIDIA
sudo pacman -S nvidia nvidia-utils

# AMD
sudo pacman -S mesa vulkan-radeon
```

---

## Configuration

Edit `~/.config/aios/aios.conf` to customize:

```bash
aios config
# or
nvim ~/.config/aios/aios.conf
```

Key settings:
- `AIOS_MODEL` — default AI model
- `AIOS_CODE_MODEL` — model for code generation
- `AIOS_WHISPER_MODEL` — voice recognition quality

---

## Updating

```bash
aios update
```

This updates AIOS code and refreshes all Ollama models.
