#!/usr/bin/env python3
"""
AIOS Full OS Control Engine
Complete autonomous control of the operating system.

Controls:
  - Applications (open, close, focus, arrange)
  - Windows (move, resize, tile, workspace)
  - System settings (brightness, volume, network, power)
  - Files and directories (with safety tiers)
  - Processes (monitor, manage)
  - Package management (query, install with confirmation)
  - Clipboard, screenshots
  - Desktop notifications
  - Wallpaper, themes
  - Services (start, stop, status)
"""

import asyncio
import json
import logging
import os
import subprocess
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.os_control")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))


class OSController:
    """
    Full OS control — every action tier-classified for safety.
    Tier 1: Safe, silent (read + reversible actions)
    Tier 2: Notify but auto-execute
    Tier 3: Always require confirmation
    """

    def __init__(self, mode_fn=None, confirm_fn=None, notify_fn=None):
        """
        mode_fn:    async fn() → str  (returns current mode)
        confirm_fn: async fn(msg) → bool (asks for confirmation)
        notify_fn:  async fn(title, msg) (sends notification)
        """
        self._get_mode = mode_fn    or (lambda: "ASSISTANT")
        self._confirm  = confirm_fn or self._default_confirm
        self._notify   = notify_fn  or self._default_notify

    # ── Application Control ───────────────────────────────────────────────────
    async def open_app(self, app_name: str) -> str:
        """Open an application by name."""
        app_map = {
            "browser":    "firefox",
            "firefox":    "firefox",
            "terminal":   "kitty",
            "kitty":      "kitty",
            "files":      "nautilus",
            "editor":     "nvim",
            "neovim":     "kitty -e nvim",
            "code":       "code",
            "vscode":     "code",
            "discord":    "discord",
            "spotify":    "spotify",
            "slack":      "slack",
        }
        cmd = app_map.get(app_name.lower(), app_name)
        try:
            subprocess.Popen(cmd.split(), start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return f"Opened {app_name}"
        except FileNotFoundError:
            return f"Application not found: {app_name}"
        except Exception as e:
            return f"Failed to open {app_name}: {e}"

    async def close_window(self, window_title: str = None) -> str:
        """Close the active or named window."""
        try:
            if window_title:
                result = subprocess.run(
                    ["hyprctl", "dispatch", "closewindow", f"title:{window_title}"],
                    capture_output=True, text=True
                )
            else:
                result = subprocess.run(
                    ["hyprctl", "dispatch", "closewindow", "active"],
                    capture_output=True, text=True
                )
            return "Window closed" if result.returncode == 0 else result.stderr
        except Exception as e:
            return f"Close window error: {e}"

    async def focus_window(self, title: str) -> str:
        """Focus a window by title."""
        try:
            result = subprocess.run(
                ["hyprctl", "dispatch", "focuswindow", f"title:{title}"],
                capture_output=True, text=True
            )
            return f"Focused: {title}" if result.returncode == 0 else result.stderr
        except Exception as e:
            return f"Focus error: {e}"

    async def move_to_workspace(self, workspace: int) -> str:
        """Move active window to workspace."""
        try:
            subprocess.run(["hyprctl", "dispatch", "movetoworkspace", str(workspace)],
                           capture_output=True)
            return f"Moved to workspace {workspace}"
        except Exception as e:
            return f"Workspace error: {e}"

    async def list_windows(self) -> list[dict]:
        """List all open windows."""
        try:
            result = subprocess.run(
                ["hyprctl", "clients", "-j"],
                capture_output=True, text=True
            )
            return json.loads(result.stdout) if result.returncode == 0 else []
        except Exception:
            return []

    # ── System Settings ────────────────────────────────────────────────────────
    async def set_volume(self, level: int) -> str:
        """Set audio volume 0-100."""
        level = max(0, min(100, level))
        try:
            subprocess.run(
                ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{level}%"],
                capture_output=True
            )
            return f"Volume set to {level}%"
        except Exception as e:
            return f"Volume error: {e}"

    async def get_volume(self) -> int:
        """Get current volume level."""
        try:
            result = subprocess.run(
                ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
                capture_output=True, text=True
            )
            parts = result.stdout.strip().split()
            return int(float(parts[-1]) * 100) if parts else 50
        except Exception:
            return 50

    async def set_brightness(self, level: int) -> str:
        """Set screen brightness 1-100."""
        level = max(1, min(100, level))
        try:
            subprocess.run(
                ["brightnessctl", "set", f"{level}%"],
                capture_output=True
            )
            return f"Brightness set to {level}%"
        except Exception as e:
            return f"Brightness error: {e}"

    async def mute(self, mute: bool = True) -> str:
        action = "1" if mute else "0"
        try:
            subprocess.run(
                ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", action],
                capture_output=True
            )
            return "Muted" if mute else "Unmuted"
        except Exception as e:
            return f"Mute error: {e}"

    # ── Network ────────────────────────────────────────────────────────────────
    async def get_network_info(self) -> dict:
        """Get current network status."""
        try:
            result = subprocess.run(
                ["nmcli", "-t", "-f", "DEVICE,STATE,CONNECTION", "device"],
                capture_output=True, text=True
            )
            interfaces = []
            for line in result.stdout.strip().split("\n"):
                parts = line.split(":")
                if len(parts) >= 3:
                    interfaces.append({
                        "device": parts[0],
                        "state":  parts[1],
                        "name":   parts[2],
                    })
            return {"interfaces": interfaces}
        except Exception as e:
            return {"error": str(e)}

    async def wifi_on(self) -> str:
        try:
            subprocess.run(["nmcli", "radio", "wifi", "on"], capture_output=True)
            return "WiFi enabled"
        except Exception as e:
            return f"WiFi error: {e}"

    async def wifi_off(self) -> str:
        try:
            subprocess.run(["nmcli", "radio", "wifi", "off"], capture_output=True)
            return "WiFi disabled"
        except Exception as e:
            return f"WiFi error: {e}"

    # ── Power Management ───────────────────────────────────────────────────────
    async def lock_screen(self) -> str:
        try:
            subprocess.Popen(["swaylock", "-f", "-c", "000000"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "Screen locked"
        except Exception as e:
            return f"Lock error: {e}"

    async def suspend(self) -> str:
        """Suspend system — requires confirmation."""
        confirmed = await self._confirm("Suspend the system?")
        if not confirmed:
            return "Suspended cancelled"
        try:
            subprocess.run(["systemctl", "suspend"])
            return "Suspending..."
        except Exception as e:
            return f"Suspend error: {e}"

    async def shutdown(self) -> str:
        """Shutdown — ALWAYS requires explicit confirmation."""
        confirmed = await self._confirm(
            "SHUTDOWN: This will turn off the system. Are you sure?"
        )
        if not confirmed:
            return "Shutdown cancelled"
        try:
            subprocess.run(["systemctl", "poweroff"])
            return "Shutting down..."
        except Exception as e:
            return f"Shutdown error: {e}"

    async def reboot(self) -> str:
        """Reboot — ALWAYS requires confirmation."""
        confirmed = await self._confirm("Reboot the system?")
        if not confirmed:
            return "Reboot cancelled"
        try:
            subprocess.run(["systemctl", "reboot"])
            return "Rebooting..."
        except Exception as e:
            return f"Reboot error: {e}"

    # ── Screenshots ────────────────────────────────────────────────────────────
    async def screenshot(self, output_path: str = None) -> str:
        """Take a screenshot."""
        if not output_path:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = str(Path.home() / "Pictures" / "Screenshots" / f"aios_{ts}.png")
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(["grim", output_path], capture_output=True)
            return output_path
        except Exception as e:
            return f"Screenshot error: {e}"

    async def screenshot_region(self) -> str:
        """Interactive region screenshot."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = str(Path.home() / "Pictures" / "Screenshots" / f"aios_region_{ts}.png")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        try:
            region = subprocess.run(["slurp"], capture_output=True, text=True)
            if region.returncode == 0:
                subprocess.run(["grim", "-g", region.stdout.strip(), path])
                return path
            return "Screenshot cancelled"
        except Exception as e:
            return f"Screenshot error: {e}"

    # ── Clipboard ─────────────────────────────────────────────────────────────
    async def get_clipboard(self) -> str:
        try:
            result = subprocess.run(["wl-paste"], capture_output=True, text=True)
            return result.stdout[:2000]
        except Exception:
            return ""

    async def set_clipboard(self, text: str) -> str:
        try:
            proc = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE)
            proc.communicate(text.encode())
            return f"Copied {len(text)} chars to clipboard"
        except Exception as e:
            return f"Clipboard error: {e}"

    # ── Process Management ────────────────────────────────────────────────────
    async def list_processes(self, sort_by: str = "cpu") -> list[dict]:
        """List running processes sorted by CPU or memory."""
        try:
            import psutil
            procs = []
            for p in psutil.process_iter(["pid","name","cpu_percent","memory_percent","status"]):
                try:
                    procs.append(p.info)
                except Exception:
                    pass
            sort_key = "cpu_percent" if sort_by == "cpu" else "memory_percent"
            procs.sort(key=lambda x: x.get(sort_key) or 0, reverse=True)
            return procs[:20]
        except ImportError:
            result = subprocess.run(
                ["ps", "aux", "--sort=-%cpu"],
                capture_output=True, text=True
            )
            return [{"raw": line} for line in result.stdout.split("\n")[1:21]]

    async def kill_process(self, pid: int = None, name: str = None) -> str:
        """Kill a process — ALWAYS requires confirmation."""
        target = f"PID {pid}" if pid else f"'{name}'"
        confirmed = await self._confirm(f"Kill process {target}?")
        if not confirmed:
            return "Kill cancelled"
        try:
            if pid:
                import signal as sig
                os.kill(pid, sig.SIGTERM)
                return f"Sent SIGTERM to PID {pid}"
            elif name:
                subprocess.run(["pkill", "-f", name], capture_output=True)
                return f"Sent SIGTERM to processes matching '{name}'"
        except Exception as e:
            return f"Kill error: {e}"

    # ── Service Management ────────────────────────────────────────────────────
    async def service_status(self, service: str) -> str:
        try:
            result = subprocess.run(
                ["systemctl", "is-active", service],
                capture_output=True, text=True
            )
            return result.stdout.strip()
        except Exception as e:
            return f"Error: {e}"

    async def service_restart(self, service: str) -> str:
        """Restart a system service."""
        confirmed = await self._confirm(f"Restart service: {service}?")
        if not confirmed:
            return "Restart cancelled"
        try:
            result = subprocess.run(
                ["sudo", "systemctl", "restart", service],
                capture_output=True, text=True
            )
            return f"Restarted {service}" if result.returncode == 0 else result.stderr
        except Exception as e:
            return f"Service restart error: {e}"

    # ── Package Management ─────────────────────────────────────────────────────
    async def check_updates(self) -> str:
        """Check for available updates (read-only, always safe)."""
        try:
            result = subprocess.run(
                ["pacman", "-Qu"],
                capture_output=True, text=True
            )
            updates = result.stdout.strip().split("\n")
            updates = [u for u in updates if u.strip()]
            if updates:
                return f"{len(updates)} updates available:\n" + "\n".join(updates[:10])
            return "System is up to date"
        except Exception as e:
            return f"Update check error: {e}"

    async def install_package(self, package: str) -> str:
        """Install a package — ALWAYS requires confirmation."""
        confirmed = await self._confirm(f"Install package: {package}?")
        if not confirmed:
            return f"Install cancelled: {package}"
        try:
            result = subprocess.run(
                ["yay", "-S", "--noconfirm", package],
                capture_output=True, text=True, timeout=300
            )
            return f"Installed {package}" if result.returncode == 0 else result.stderr[:200]
        except Exception as e:
            return f"Install error: {e}"

    # ── Wallpaper / Theme ──────────────────────────────────────────────────────
    async def set_wallpaper(self, image_path: str) -> str:
        try:
            p = Path(image_path).expanduser()
            if not p.exists():
                return f"Image not found: {image_path}"
            subprocess.run(
                ["hyprctl", "hyprpaper", "wallpaper", f",{p}"],
                capture_output=True
            )
            return f"Wallpaper set: {p.name}"
        except Exception as e:
            return f"Wallpaper error: {e}"

    # ── Notifications ──────────────────────────────────────────────────────────
    async def notify(self, title: str, message: str,
                      urgency: str = "normal", timeout: int = 5000):
        """Send a desktop notification."""
        try:
            subprocess.Popen([
                "notify-send", title, message,
                f"--urgency={urgency}",
                f"--expire-time={timeout}",
                "--icon=computer",
                "--app-name=AIOS",
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            logger.debug(f"Notify error: {e}")

    # ── Defaults ──────────────────────────────────────────────────────────────
    async def _default_confirm(self, message: str) -> bool:
        """Default confirmation via notification + reply. Override for voice."""
        logger.warning(f"Confirmation required (auto-denied in headless): {message}")
        return False

    async def _default_notify(self, title: str, msg: str):
        await self.notify(title, msg)

    # ── Dispatcher (for LLM tool calling) ────────────────────────────────────
    async def execute_action(self, action: str, params: dict = None) -> str:
        """Route an action string to the right method."""
        params = params or {}
        dispatch = {
            "open_app":          lambda: self.open_app(params.get("app", "")),
            "close_window":      lambda: self.close_window(params.get("title")),
            "focus_window":      lambda: self.focus_window(params.get("title", "")),
            "set_volume":        lambda: self.set_volume(params.get("level", 50)),
            "set_brightness":    lambda: self.set_brightness(params.get("level", 50)),
            "mute":              lambda: self.mute(params.get("mute", True)),
            "lock_screen":       lambda: self.lock_screen(),
            "screenshot":        lambda: self.screenshot(params.get("path")),
            "get_clipboard":     lambda: self.get_clipboard(),
            "set_clipboard":     lambda: self.set_clipboard(params.get("text", "")),
            "list_processes":    lambda: self.list_processes(params.get("sort", "cpu")),
            "kill_process":      lambda: self.kill_process(params.get("pid"), params.get("name")),
            "check_updates":     lambda: self.check_updates(),
            "install_package":   lambda: self.install_package(params.get("package", "")),
            "service_status":    lambda: self.service_status(params.get("service", "")),
            "service_restart":   lambda: self.service_restart(params.get("service", "")),
            "wifi_on":           lambda: self.wifi_on(),
            "wifi_off":          lambda: self.wifi_off(),
            "notify":            lambda: self.notify(params.get("title","AIOS"), params.get("message","")),
            "suspend":           lambda: self.suspend(),
            "reboot":            lambda: self.reboot(),
            "shutdown":          lambda: self.shutdown(),
        }
        fn = dispatch.get(action)
        if fn:
            result = await fn()
            return str(result) if result is not None else "Done"
        return f"Unknown action: {action}"
