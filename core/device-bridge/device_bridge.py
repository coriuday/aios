#!/usr/bin/env python3
"""
AIOS Device Bridge
Controls other devices on the network and via hardware protocols.

Supported devices:
  - Android phone (KDE Connect)
  - Other Linux machines (SSH)
  - Arduino/microcontrollers (serial)
  - Raspberry Pi (SSH + GPIO via API)
  - Any REST API device
  - MQTT devices (sensors, actuators)
  - Bluetooth devices

This is how AIOS extends beyond the one computer
to control the owner's entire digital environment.
"""

import asyncio
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Optional, Any

logger = logging.getLogger("aios.devices")

AIOS_DIR      = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
DEVICES_FILE  = AIOS_DIR / "config" / "devices.json"


# ── Device Registry ───────────────────────────────────────────────────────────
class DeviceRegistry:
    """
    Maintains list of all known devices.
    Devices can be added via: aios device add
    """

    def __init__(self):
        self._devices: dict = self._load()

    def _load(self) -> dict:
        if DEVICES_FILE.exists():
            try:
                return json.loads(DEVICES_FILE.read_text())
            except Exception:
                pass
        return {}

    def save(self):
        DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
        DEVICES_FILE.write_text(json.dumps(self._devices, indent=2))

    def add(self, name: str, device_type: str, config: dict):
        self._devices[name] = {"type": device_type, **config}
        self.save()
        logger.info(f"Device registered: {name} ({device_type})")

    def get(self, name: str) -> Optional[dict]:
        return self._devices.get(name)

    def list_all(self) -> dict:
        return self._devices.copy()


# ── Phone Bridge (KDE Connect) ────────────────────────────────────────────────
class PhoneBridge:
    """
    Controls Android phone via KDE Connect.
    Install: sudo pacman -S kdeconnect
    Pair:    kdeconnect-cli --pair -d <device_id>
    """

    def __init__(self):
        self._device_id: Optional[str] = None
        self._available = False

    async def connect(self) -> bool:
        try:
            result = subprocess.run(
                ["kdeconnect-cli", "--list-available", "--id-only"],
                capture_output=True, text=True, timeout=5
            )
            devices = [l.strip() for l in result.stdout.split("\n") if l.strip()]
            if devices:
                self._device_id = devices[0]
                self._available = True
                logger.info(f"Phone connected via KDE Connect: {self._device_id}")
                return True
        except FileNotFoundError:
            logger.info("KDE Connect not installed (sudo pacman -S kdeconnect)")
        except Exception as e:
            logger.debug(f"Phone bridge error: {e}")
        return False

    def _run(self, *args) -> str:
        if not self._available:
            return "Phone not connected"
        try:
            result = subprocess.run(
                ["kdeconnect-cli", "-d", self._device_id] + list(args),
                capture_output=True, text=True, timeout=10
            )
            return result.stdout.strip() or result.stderr.strip() or "Done"
        except Exception as e:
            return f"Error: {e}"

    async def send_notification(self, title: str, message: str) -> str:
        return self._run("--send-notification", f"--title={title}", f"--body={message}")

    async def ring_phone(self) -> str:
        """Make the phone ring — useful for finding it."""
        return self._run("--ring")

    async def get_battery(self) -> str:
        """Get phone battery level."""
        return self._run("--battery")

    async def send_sms(self, number: str, message: str) -> str:
        """Send SMS from phone via KDE Connect."""
        return self._run("--send-sms", message, f"--destination={number}")

    async def share_file(self, filepath: str) -> str:
        """Share a file to the phone."""
        return self._run("--share", filepath)

    async def get_clipboard_from_phone(self) -> str:
        return self._run("--request-photo")  # or share clipboard

    async def lock_phone(self) -> str:
        return self._run("--lock")

    async def status(self) -> dict:
        if not self._available:
            return {"connected": False}
        battery = await self.get_battery()
        return {
            "connected":  True,
            "device_id":  self._device_id,
            "battery":    battery,
        }


# ── SSH Device Controller ─────────────────────────────────────────────────────
class SSHDeviceController:
    """
    Controls remote Linux machines via SSH.
    Enables AIOS to run commands on Raspberry Pi, home server, etc.
    """

    def __init__(self, host: str, user: str = None,
                 port: int = 22, key_path: str = None):
        self.host     = host
        self.user     = user or os.environ.get("USER", "pi")
        self.port     = port
        self.key_path = key_path or str(Path.home() / ".ssh" / "id_rsa")

    def _ssh_args(self) -> list:
        args = [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "ConnectTimeout=5",
            "-o", "BatchMode=yes",
            "-p", str(self.port),
        ]
        if Path(self.key_path).exists():
            args += ["-i", self.key_path]
        args.append(f"{self.user}@{self.host}")
        return args

    async def run(self, command: str, timeout: int = 30) -> str:
        """Run a command on the remote device."""
        try:
            result = subprocess.run(
                self._ssh_args() + [command],
                capture_output=True, text=True, timeout=timeout
            )
            output = result.stdout.strip()
            if result.returncode != 0:
                output += f"\nSTDERR: {result.stderr.strip()}"
            return output or "Command completed (no output)"
        except subprocess.TimeoutExpired:
            return f"Command timed out after {timeout}s"
        except Exception as e:
            return f"SSH error: {e}"

    async def ping(self) -> bool:
        """Check if device is reachable."""
        try:
            result = subprocess.run(
                ["ping", "-c", "1", "-W", "2", self.host],
                capture_output=True, timeout=5
            )
            return result.returncode == 0
        except Exception:
            return False

    async def get_status(self) -> str:
        """Get basic system status from remote device."""
        return await self.run("uptime && free -h | head -2 && df -h / | tail -1")

    async def reboot(self, confirm_fn=None) -> str:
        if confirm_fn:
            ok = await confirm_fn(f"Reboot {self.host}?")
            if not ok:
                return "Reboot cancelled"
        return await self.run("sudo reboot")


# ── Arduino / Serial Device ───────────────────────────────────────────────────
class ArduinoBridge:
    """
    Communicates with Arduino/microcontrollers via serial port.
    Used for hardware sensors, actuators, custom electronics.

    Protocol: JSON over serial
    Arduino sends: {"type":"sensor","name":"temp","value":23.5}
    AIOS sends:    {"command":"set_led","value":1}
    """

    def __init__(self, port: str = "/dev/ttyUSB0", baud: int = 9600):
        self.port      = port
        self.baud      = baud
        self._serial   = None
        self._available = False
        self._latest_readings: dict = {}

    async def connect(self) -> bool:
        try:
            import serial
            import serial.threaded

            self._serial   = serial.Serial(self.port, self.baud, timeout=1)
            self._available = True
            asyncio.create_task(self._read_loop())
            logger.info(f"Arduino connected: {self.port} @ {self.baud}")
            return True
        except ImportError:
            logger.info("pyserial not installed (pip install pyserial)")
        except Exception as e:
            logger.info(f"Arduino not connected: {e}")
        return False

    async def _read_loop(self):
        """Continuously read sensor data from Arduino."""
        import serial
        while self._available and self._serial:
            try:
                line = self._serial.readline().decode("utf-8", errors="replace").strip()
                if line:
                    try:
                        data = json.loads(line)
                        if data.get("type") == "sensor":
                            self._latest_readings[data["name"]] = data["value"]
                    except json.JSONDecodeError:
                        pass  # Raw serial data
            except Exception:
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.01)

    async def send_command(self, command: str, value: Any = None) -> bool:
        """Send a command to the Arduino."""
        if not self._available or not self._serial:
            return False
        try:
            payload = json.dumps({"command": command, "value": value}) + "\n"
            self._serial.write(payload.encode())
            return True
        except Exception as e:
            logger.error(f"Arduino command error: {e}")
            return False

    async def get_sensor(self, name: str) -> Optional[Any]:
        return self._latest_readings.get(name)

    async def get_all_sensors(self) -> dict:
        return self._latest_readings.copy()

    async def set_pin(self, pin: int, value: bool) -> bool:
        return await self.send_command("set_pin", {"pin": pin, "value": int(value)})

    async def set_led(self, on: bool) -> bool:
        return await self.send_command("set_led", int(on))

    async def set_servo(self, angle: int) -> bool:
        return await self.send_command("set_servo", angle)

    async def status(self) -> dict:
        return {
            "connected": self._available,
            "port":      self.port,
            "readings":  self._latest_readings,
        }


# ── MQTT Bridge ───────────────────────────────────────────────────────────────
class MQTTBridge:
    """
    MQTT client for IoT device communication.
    Connects to any MQTT broker (Mosquitto, etc.)
    Works with smart plugs, sensors, custom devices.
    """

    def __init__(self, broker: str = "localhost", port: int = 1883,
                 username: str = None, password: str = None):
        self.broker   = broker
        self.port     = port
        self.username = username
        self.password = password
        self._client  = None
        self._available = False
        self._subscriptions: dict = {}   # topic → latest payload

    async def connect(self) -> bool:
        try:
            import paho.mqtt.client as mqtt

            self._client = mqtt.Client("aios")
            if self.username:
                self._client.username_pw_set(self.username, self.password)

            def on_connect(client, userdata, flags, rc):
                if rc == 0:
                    self._available = True
                    logger.info(f"MQTT connected: {self.broker}:{self.port}")
                else:
                    logger.warning(f"MQTT connection failed: rc={rc}")

            def on_message(client, userdata, msg):
                topic   = msg.topic
                payload = msg.payload.decode("utf-8", errors="replace")
                self._subscriptions[topic] = payload

            self._client.on_connect = on_connect
            self._client.on_message = on_message
            self._client.connect(self.broker, self.port, keepalive=60)
            self._client.loop_start()
            return True

        except ImportError:
            logger.info("paho-mqtt not installed (pip install paho-mqtt)")
        except Exception as e:
            logger.info(f"MQTT not available: {e}")
        return False

    async def publish(self, topic: str, payload: str) -> bool:
        if not self._available or not self._client:
            return False
        try:
            result = self._client.publish(topic, payload)
            return result.rc == 0
        except Exception as e:
            logger.error(f"MQTT publish error: {e}")
            return False

    async def subscribe(self, topic: str):
        if self._client:
            self._client.subscribe(topic)

    async def get_reading(self, topic: str) -> Optional[str]:
        return self._subscriptions.get(topic)

    def status(self) -> dict:
        return {
            "connected":    self._available,
            "broker":       self.broker,
            "subscriptions":list(self._subscriptions.keys()),
        }


# ── Unified Device Bridge ─────────────────────────────────────────────────────
class DeviceBridge:
    """
    Unified interface to all device types.
    Natural language router for device control.
    """

    def __init__(self):
        self.registry = DeviceRegistry()
        self.phone    = PhoneBridge()
        self.arduino  = ArduinoBridge()
        self.mqtt     = MQTTBridge(
            broker   = os.environ.get("MQTT_BROKER", "localhost"),
            username = os.environ.get("MQTT_USER"),
            password = os.environ.get("MQTT_PASS"),
        )
        self._ssh_devices: dict[str, SSHDeviceController] = {}

    async def start(self):
        """Initialize all device connections."""
        await self.phone.connect()
        await self.arduino.connect()
        await self.mqtt.connect()

        # Load SSH devices from registry
        for name, config in self.registry.list_all().items():
            if config.get("type") == "ssh":
                self._ssh_devices[name] = SSHDeviceController(
                    host     = config["host"],
                    user     = config.get("user"),
                    port     = config.get("port", 22),
                    key_path = config.get("key_path"),
                )
        logger.info(
            f"Device bridge initialized: "
            f"phone={'✅' if self.phone._available else '❌'}, "
            f"arduino={'✅' if self.arduino._available else '❌'}, "
            f"mqtt={'✅' if self.mqtt._available else '❌'}, "
            f"ssh={len(self._ssh_devices)} devices"
        )

    def add_ssh_device(self, name: str, host: str, user: str = None,
                        port: int = 22, key_path: str = None):
        config = {"type": "ssh", "host": host, "user": user,
                  "port": port, "key_path": key_path}
        self.registry.add(name, "ssh", config)
        self._ssh_devices[name] = SSHDeviceController(host, user, port, key_path)

    async def run_on_device(self, device_name: str, command: str) -> str:
        """Run a command on a named SSH device."""
        dev = self._ssh_devices.get(device_name)
        if not dev:
            return f"Device not found: {device_name}"
        return await dev.run(command)

    async def handle_command(self, command: str) -> str:
        """Route a natural language device command."""
        cmd = command.lower()

        # Phone commands
        if "phone" in cmd:
            if "ring" in cmd or "find" in cmd:
                return await self.phone.ring_phone()
            if "battery" in cmd:
                return await self.phone.get_battery()
            if "notification" in cmd or "notify" in cmd:
                import re
                msg = re.sub(r"(?:send|push|notify).*?(?:phone|notification)", "", cmd).strip()
                return await self.phone.send_notification("AIOS", msg)
            if "lock" in cmd:
                return await self.phone.lock_phone()

        # Arduino/sensor commands
        if "sensor" in cmd or "arduino" in cmd:
            readings = await self.arduino.get_all_sensors()
            if readings:
                return "Sensor readings: " + json.dumps(readings)
            return "No sensor readings available"

        if "led" in cmd:
            on = "on" in cmd
            await self.arduino.set_led(on)
            return f"LED {'on' if on else 'off'}"

        # Raspberry Pi / SSH device
        for name in self._ssh_devices:
            if name.lower() in cmd:
                import re
                cmd_match = re.search(r"(?:run|execute|on " + name + r")\s+(.+)", cmd)
                if cmd_match:
                    return await self.run_on_device(name, cmd_match.group(1))
                status = await self._ssh_devices[name].get_status()
                return f"{name} status:\n{status}"

        return f"Device command not understood: {command}"

    async def status(self) -> dict:
        return {
            "phone":   await self.phone.status(),
            "arduino": await self.arduino.status(),
            "mqtt":    self.mqtt.status(),
            "ssh":     {name: {"host": dev.host}
                        for name, dev in self._ssh_devices.items()},
        }
