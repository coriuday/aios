#!/usr/bin/env python3
"""
AIOS Smart Home Bridge
Connects AIOS to Home Assistant for full physical environment control.

Controls via natural language:
  "turn off the lights"         → HA service call
  "set temperature to 22"       → thermostat control
  "lock the front door"         → smart lock
  "what's the temperature?"     → sensor reading
  "turn on my work mode scene"  → scene activation

Setup:
  1. Install Home Assistant (local or cloud)
  2. Get a Long-Lived Access Token from HA
  3. Add to ~/.config/aios/aios.conf:
       HA_URL=http://homeassistant.local:8123
       HA_TOKEN=your_long_lived_token
"""

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.smart_home")

AIOS_DIR  = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
HA_URL    = os.environ.get("HA_URL",   "http://homeassistant.local:8123")
HA_TOKEN  = os.environ.get("HA_TOKEN", "")


class HomeAssistantBridge:
    """
    Communicates with Home Assistant REST API.
    Full read + write access to all HA entities.
    """

    def __init__(self, url: str = None, token: str = None):
        self.url   = (url   or HA_URL).rstrip("/")
        self.token = token or HA_TOKEN
        self._headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type":  "application/json",
        }
        self._available = False
        self._entities:  dict = {}

    async def connect(self) -> bool:
        """Test connection to Home Assistant."""
        if not self.token:
            logger.info("No HA token configured — smart home disabled")
            return False
        try:
            import httpx
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(f"{self.url}/api/", headers=self._headers)
                if r.status_code == 200:
                    self._available = True
                    logger.info(f"Home Assistant connected: {self.url}")
                    await self._load_entities()
                    return True
        except Exception as e:
            logger.info(f"Home Assistant not available: {e}")
        return False

    async def _load_entities(self):
        """Load all HA entities for quick lookup."""
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(f"{self.url}/api/states", headers=self._headers)
                if r.status_code == 200:
                    states = r.json()
                    self._entities = {s["entity_id"]: s for s in states}
                    logger.info(f"Loaded {len(self._entities)} HA entities")
        except Exception as e:
            logger.warning(f"HA entity load failed: {e}")

    # ── Read State ─────────────────────────────────────────────────────────────
    async def get_state(self, entity_id: str) -> Optional[dict]:
        """Get current state of an entity."""
        if not self._available:
            return None
        try:
            import httpx
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(
                    f"{self.url}/api/states/{entity_id}",
                    headers=self._headers
                )
                return r.json() if r.status_code == 200 else None
        except Exception as e:
            logger.error(f"HA get_state error: {e}")
            return None

    async def get_all_states(self) -> list[dict]:
        """Get states of all entities."""
        if not self._available:
            return []
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(f"{self.url}/api/states", headers=self._headers)
                return r.json() if r.status_code == 200 else []
        except Exception as e:
            logger.error(f"HA get_all_states error: {e}")
            return []

    async def get_sensors(self) -> list[dict]:
        """Get all sensor readings."""
        states = await self.get_all_states()
        return [s for s in states if s["entity_id"].startswith("sensor.")]

    async def get_temperature(self, area: str = None) -> Optional[float]:
        """Get temperature from sensors."""
        sensors = await self.get_sensors()
        temp_sensors = [
            s for s in sensors
            if "temperature" in s["entity_id"].lower()
            and (area is None or area.lower() in s["entity_id"].lower())
        ]
        if temp_sensors:
            try:
                return float(temp_sensors[0]["state"])
            except (ValueError, KeyError):
                pass
        return None

    # ── Control ────────────────────────────────────────────────────────────────
    async def call_service(self, domain: str, service: str,
                            entity_id: str = None, **data) -> bool:
        """Call a Home Assistant service."""
        if not self._available:
            return False
        payload = dict(data)
        if entity_id:
            payload["entity_id"] = entity_id
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.post(
                    f"{self.url}/api/services/{domain}/{service}",
                    headers=self._headers,
                    json=payload,
                )
                success = r.status_code in (200, 201)
                if success:
                    logger.info(f"HA service called: {domain}.{service} → {entity_id}")
                else:
                    logger.warning(f"HA service failed: {r.status_code} {r.text[:100]}")
                return success
        except Exception as e:
            logger.error(f"HA call_service error: {e}")
            return False

    # ── Lights ────────────────────────────────────────────────────────────────
    async def lights_on(self, area: str = None, brightness: int = None) -> str:
        entity = f"light.{area.lower().replace(' ','_')}" if area else "light.all"
        data   = {}
        if brightness:
            data["brightness_pct"] = brightness
        ok = await self.call_service("light", "turn_on", entity, **data)
        return f"Lights on{' in ' + area if area else ''}" if ok else "Failed"

    async def lights_off(self, area: str = None) -> str:
        entity = f"light.{area.lower().replace(' ','_')}" if area else "light.all"
        ok = await self.call_service("light", "turn_off", entity)
        return f"Lights off{' in ' + area if area else ''}" if ok else "Failed"

    async def set_light_brightness(self, area: str, brightness: int) -> str:
        entity = f"light.{area.lower().replace(' ','_')}"
        ok = await self.call_service("light", "turn_on", entity,
                                      brightness_pct=brightness)
        return f"Brightness set to {brightness}%" if ok else "Failed"

    async def set_light_color(self, area: str, color: str) -> str:
        color_map = {
            "red": [255,0,0], "green": [0,255,0], "blue": [0,0,255],
            "white": [255,255,255], "warm": [255,147,41], "purple": [147,0,211],
            "cyan": [0,212,255], "orange": [255,140,0], "pink": [255,105,180],
        }
        rgb = color_map.get(color.lower(), [255,255,255])
        entity = f"light.{area.lower().replace(' ','_')}"
        ok = await self.call_service("light", "turn_on", entity, rgb_color=rgb)
        return f"Light color set to {color}" if ok else "Failed"

    # ── Climate ────────────────────────────────────────────────────────────────
    async def set_temperature(self, temp: float, area: str = None) -> str:
        entity = f"climate.{area.lower().replace(' ','_')}" if area else "climate.thermostat"
        ok = await self.call_service("climate", "set_temperature", entity,
                                      temperature=temp)
        return f"Temperature set to {temp}°" if ok else "Failed"

    async def get_room_temperature(self) -> str:
        temp = await self.get_temperature()
        return f"Current temperature: {temp}°C" if temp else "Temperature unavailable"

    # ── Switches & Plugs ───────────────────────────────────────────────────────
    async def switch_on(self, entity_name: str) -> str:
        entity = f"switch.{entity_name.lower().replace(' ','_')}"
        ok = await self.call_service("switch", "turn_on", entity)
        return f"Switched on: {entity_name}" if ok else "Failed"

    async def switch_off(self, entity_name: str) -> str:
        entity = f"switch.{entity_name.lower().replace(' ','_')}"
        ok = await self.call_service("switch", "turn_off", entity)
        return f"Switched off: {entity_name}" if ok else "Failed"

    # ── Scenes ────────────────────────────────────────────────────────────────
    async def activate_scene(self, scene_name: str) -> str:
        entity = f"scene.{scene_name.lower().replace(' ','_')}"
        ok = await self.call_service("scene", "turn_on", entity)
        return f"Scene activated: {scene_name}" if ok else f"Scene not found: {scene_name}"

    # ── Work Mode Scene ────────────────────────────────────────────────────────
    async def work_mode(self) -> str:
        """Activate 'work mode' — bright lights, do not disturb."""
        results = []
        r1 = await self.lights_on(brightness=90)
        results.append(r1)
        r2 = await self.activate_scene("work_mode")
        results.append(r2)
        return "Work mode activated — " + ", ".join(results)

    async def sleep_mode(self) -> str:
        """Activate 'sleep mode' — dim lights, quiet."""
        results = []
        r1 = await self.lights_off()
        results.append(r1)
        r2 = await self.activate_scene("sleep_mode")
        results.append(r2)
        return "Sleep mode activated"

    async def away_mode(self) -> str:
        """Activate 'away mode' — everything off, security on."""
        await self.lights_off()
        await self.call_service("alarm_control_panel", "alarm_arm_away",
                                 "alarm_control_panel.home")
        return "Away mode activated — lights off, alarm armed"

    # ── Natural Language Router ───────────────────────────────────────────────
    async def handle_command(self, command: str) -> str:
        """
        Parse and execute a natural language smart home command.
        Used when AIOS receives a command like "turn off the lights".
        """
        if not self._available:
            return "Smart home not connected. Check HA_URL and HA_TOKEN in config."

        cmd = command.lower()

        # Lights
        if "light" in cmd or "lamp" in cmd:
            if "off" in cmd:
                area = self._extract_area(cmd)
                return await self.lights_off(area)
            elif "on" in cmd:
                area = self._extract_area(cmd)
                return await self.lights_on(area)
            elif "dim" in cmd or "50%" in cmd:
                area = self._extract_area(cmd)
                return await self.set_light_brightness(area or "all", 50)

        # Temperature
        if "temperature" in cmd or "thermostat" in cmd or "degrees" in cmd:
            import re
            match = re.search(r"(\d+(?:\.\d+)?)\s*(?:degrees?|°)?", cmd)
            if match:
                return await self.set_temperature(float(match.group(1)))
            return await self.get_room_temperature()

        # Scenes
        if "work mode" in cmd or "focus mode" in cmd:
            return await self.work_mode()
        if "sleep mode" in cmd or "bedtime" in cmd:
            return await self.sleep_mode()
        if "away" in cmd and "mode" in cmd:
            return await self.away_mode()
        if "scene" in cmd:
            import re
            match = re.search(r"(?:scene|activate)\s+([a-z\s]+)", cmd)
            if match:
                return await self.activate_scene(match.group(1).strip())

        # Switches
        if "turn on" in cmd or "switch on" in cmd:
            import re
            match = re.search(r"(?:turn|switch) on (?:the )?(.+)", cmd)
            if match:
                return await self.switch_on(match.group(1).strip())

        if "turn off" in cmd or "switch off" in cmd:
            import re
            match = re.search(r"(?:turn|switch) off (?:the )?(.+)", cmd)
            if match:
                return await self.switch_off(match.group(1).strip())

        # Status queries
        if "status" in cmd or "what" in cmd:
            states = await self.get_all_states()
            lights_on = [s for s in states
                         if s["entity_id"].startswith("light.") and s["state"] == "on"]
            temp = await self.get_temperature()
            result = f"{len(lights_on)} lights on"
            if temp:
                result += f", temperature {temp}°C"
            return result

        return f"I understood a smart home command but couldn't map it: '{command}'"

    def _extract_area(self, text: str) -> Optional[str]:
        """Extract room/area from text."""
        areas = [
            "bedroom", "living room", "kitchen", "bathroom",
            "office", "hallway", "garage", "garden", "all"
        ]
        for area in areas:
            if area in text:
                return area
        return None

    def status(self) -> dict:
        return {
            "connected":    self._available,
            "url":          self.url,
            "entity_count": len(self._entities),
        }
