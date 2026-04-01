#!/usr/bin/env python3
"""
AIOS Presence Engine
Detects human presence using multiple signal sources and fuses them
into a single confidence score (0.0 = absent, 1.0 = definitely present).

Signal sources:
  - Keyboard / mouse activity
  - Microphone voice activity detection (VAD)
  - Webcam face detection (OpenCV)
  - Bluetooth device proximity (phone nearby?)
  - Screen lock state
  - System idle time
"""

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.presence")

# ── Presence Score Thresholds ─────────────────────────────────────────────────
PRESENT_THRESHOLD   = 0.75   # Above this → ASSISTANT mode
UNCERTAIN_THRESHOLD = 0.35   # Between this and above → WATCHFUL mode
# Below UNCERTAIN_THRESHOLD → AUTONOMOUS mode


@dataclass
class PresenceSignal:
    """A single presence signal from one sensor."""
    source:     str
    score:      float          # 0.0 – 1.0
    confidence: float          # How reliable is this sensor right now
    timestamp:  float = field(default_factory=time.time)
    raw:        dict  = field(default_factory=dict)

    def age_seconds(self) -> float:
        return time.time() - self.timestamp

    def decayed_score(self, decay_seconds: float = 30.0) -> float:
        """Score decays toward 0 as it ages."""
        age    = self.age_seconds()
        decay  = max(0.0, 1.0 - (age / decay_seconds))
        return self.score * decay * self.confidence


# ── Individual Detectors ──────────────────────────────────────────────────────

class InputActivityDetector:
    """
    Detects human presence via keyboard/mouse activity.
    Uses /proc or evdev — works without X11/Wayland perms.
    """
    name            = "input_activity"
    IDLE_ABSENT_SEC = 300   # 5 min idle = probably absent

    def __init__(self):
        self._last_activity = time.time()
        self._monitoring    = False

    async def start(self):
        """Start monitoring input activity in background."""
        self._monitoring = True
        asyncio.create_task(self._monitor_loop())
        logger.info("Input activity detector started")

    async def _monitor_loop(self):
        """Try to monitor via evdev, fall back to idle time heuristic."""
        try:
            import evdev
            devices = [evdev.InputDevice(p) for p in evdev.list_devices()]
            keyboards_mice = [
                d for d in devices
                if any(k in d.name.lower() for k in ["keyboard","mouse","touchpad","pointer"])
            ]
            if keyboards_mice:
                logger.info(f"Monitoring {len(keyboards_mice)} input device(s) via evdev")
                tasks = [self._watch_device(d) for d in keyboards_mice]
                await asyncio.gather(*tasks, return_exceptions=True)
        except ImportError:
            logger.info("evdev not available — using idle time heuristic")
        except Exception as e:
            logger.warning(f"evdev monitoring failed: {e}")

    async def _watch_device(self, device):
        try:
            async for event in device.async_read_loop():
                self._last_activity = time.time()
        except Exception:
            pass

    def record_activity(self):
        """Call this whenever any user input is detected."""
        self._last_activity = time.time()

    async def read(self) -> PresenceSignal:
        idle_sec = time.time() - self._last_activity

        if idle_sec < 30:
            score = 1.0
        elif idle_sec < 120:
            score = 0.8
        elif idle_sec < self.IDLE_ABSENT_SEC:
            score = 0.5 * (1.0 - idle_sec / self.IDLE_ABSENT_SEC)
        else:
            score = 0.0

        return PresenceSignal(
            source     = self.name,
            score      = score,
            confidence = 0.9,
            raw        = {"idle_seconds": idle_sec},
        )


class VoiceActivityDetector:
    """
    Detects human presence via microphone voice activity.
    Uses WebRTC VAD or a simple energy-based fallback.
    """
    name         = "voice_activity"
    SAMPLE_RATE  = 16000
    FRAME_MS     = 30
    FRAME_BYTES  = SAMPLE_RATE * 2 * FRAME_MS // 1000  # 16-bit mono

    def __init__(self):
        self._last_voice    = 0.0
        self._vad_available = False
        self._stream        = None
        self._running       = False

    async def start(self):
        try:
            import webrtcvad
            import sounddevice as sd
            self._vad     = webrtcvad.Vad(2)   # aggressiveness 0-3
            self._running = True
            self._vad_available = True
            asyncio.create_task(self._vad_loop())
            logger.info("Voice activity detector started (WebRTC VAD)")
        except ImportError:
            logger.info("webrtcvad/sounddevice not available — voice detection disabled")

    async def _vad_loop(self):
        import sounddevice as sd
        import webrtcvad
        import numpy as np

        CHUNK = self.FRAME_BYTES // 2  # samples

        def callback(indata, frames, time_info, status):
            if status:
                return
            pcm = (indata[:, 0] * 32767).astype("int16").tobytes()
            try:
                if self._vad.is_speech(pcm[:self.FRAME_BYTES], self.SAMPLE_RATE):
                    self._last_voice = time.time()
            except Exception:
                pass

        try:
            with sd.InputStream(
                samplerate = self.SAMPLE_RATE,
                channels   = 1,
                dtype      = "float32",
                blocksize  = CHUNK,
                callback   = callback,
            ):
                while self._running:
                    await asyncio.sleep(0.5)
        except Exception as e:
            logger.warning(f"VAD stream error: {e}")

    async def read(self) -> PresenceSignal:
        if not self._vad_available:
            return PresenceSignal(
                source="voice_activity", score=0.5,
                confidence=0.0, raw={"available": False}
            )

        since_voice = time.time() - self._last_voice if self._last_voice else 9999

        if since_voice < 5:
            score = 1.0
        elif since_voice < 30:
            score = 0.8
        elif since_voice < 120:
            score = 0.4
        else:
            score = 0.0

        return PresenceSignal(
            source     = self.name,
            score      = score,
            confidence = 0.95,
            raw        = {"seconds_since_voice": since_voice},
        )


class FaceDetector:
    """
    Detects human face via webcam using OpenCV.
    Runs detection periodically to save CPU.
    """
    name            = "face_detection"
    CHECK_INTERVAL  = 10   # seconds between checks
    HAAR_CASCADE    = "haarcascade_frontalface_default.xml"

    def __init__(self):
        self._last_face     = 0.0
        self._available     = False
        self._running       = False

    async def start(self):
        try:
            import cv2
            cascade_path = cv2.data.haarcascades + self.HAAR_CASCADE
            self._cascade  = cv2.CascadeClassifier(cascade_path)
            self._cap      = cv2.VideoCapture(0)
            if not self._cap.isOpened():
                logger.info("No webcam found — face detection disabled")
                return
            self._available = True
            self._running   = True
            asyncio.create_task(self._detection_loop())
            logger.info("Face detection started")
        except ImportError:
            logger.info("OpenCV not available — face detection disabled")
        except Exception as e:
            logger.warning(f"Face detector init failed: {e}")

    async def _detection_loop(self):
        import cv2
        while self._running:
            try:
                ret, frame = self._cap.read()
                if ret:
                    gray  = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    faces = self._cascade.detectMultiScale(
                        gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
                    )
                    if len(faces) > 0:
                        self._last_face = time.time()
                        logger.debug(f"Face detected ({len(faces)} face(s))")
            except Exception as e:
                logger.debug(f"Face detection frame error: {e}")
            await asyncio.sleep(self.CHECK_INTERVAL)

    async def stop(self):
        self._running = False
        try:
            import cv2
            if self._cap:
                self._cap.release()
        except Exception:
            pass

    async def read(self) -> PresenceSignal:
        if not self._available:
            return PresenceSignal(
                source="face_detection", score=0.5,
                confidence=0.0, raw={"available": False}
            )

        since_face = time.time() - self._last_face if self._last_face else 9999

        if since_face < 15:
            score = 1.0
        elif since_face < 60:
            score = 0.7
        elif since_face < 300:
            score = 0.2
        else:
            score = 0.0

        return PresenceSignal(
            source     = self.name,
            score      = score,
            confidence = 0.85,
            raw        = {"seconds_since_face": since_face},
        )


class BluetoothProximityDetector:
    """
    Detects if user's paired phone/device is nearby via Bluetooth.
    Acts as a strong presence signal — if phone is here, user is here.
    """
    name           = "bluetooth_proximity"
    CHECK_INTERVAL = 30   # seconds
    KNOWN_DEVICES_FILE = Path.home() / ".config/aios/known_bt_devices.txt"

    def __init__(self):
        self._device_present = False
        self._available      = False
        self._known_devices: list[str] = []
        self._load_known_devices()

    def _load_known_devices(self):
        if self.KNOWN_DEVICES_FILE.exists():
            self._known_devices = [
                line.strip() for line in
                self.KNOWN_DEVICES_FILE.read_text().splitlines()
                if line.strip() and not line.startswith("#")
            ]

    async def start(self):
        try:
            import subprocess
            result = subprocess.run(["bluetoothctl", "list"], capture_output=True, text=True)
            if result.returncode == 0:
                self._available = True
                asyncio.create_task(self._scan_loop())
                logger.info("Bluetooth proximity detector started")
        except Exception:
            logger.info("Bluetooth not available")

    async def _scan_loop(self):
        import subprocess
        while True:
            try:
                result = subprocess.run(
                    ["bluetoothctl", "devices", "Connected"],
                    capture_output=True, text=True, timeout=10
                )
                connected = result.stdout.lower()
                if self._known_devices:
                    self._device_present = any(
                        dev.lower() in connected
                        for dev in self._known_devices
                    )
                else:
                    # Any connected device counts
                    self._device_present = "device" in connected
            except Exception:
                pass
            await asyncio.sleep(self.CHECK_INTERVAL)

    async def read(self) -> PresenceSignal:
        if not self._available:
            return PresenceSignal(
                source="bluetooth_proximity", score=0.5,
                confidence=0.0, raw={"available": False}
            )
        score = 0.9 if self._device_present else 0.1
        return PresenceSignal(
            source     = self.name,
            score      = score,
            confidence = 0.8,
            raw        = {"device_present": self._device_present},
        )


class ScreenStateDetector:
    """
    Detects screen lock state — locked screen = user absent.
    """
    name = "screen_state"

    async def read(self) -> PresenceSignal:
        import subprocess
        try:
            # Check loginctl for lock state
            result = subprocess.run(
                ["loginctl", "show-session", "self", "--property=LockedHint"],
                capture_output=True, text=True, timeout=5
            )
            locked = "yes" in result.stdout.lower()
            score  = 0.05 if locked else 0.7
            return PresenceSignal(
                source     = self.name,
                score      = score,
                confidence = 0.95,
                raw        = {"locked": locked},
            )
        except Exception:
            return PresenceSignal(
                source="screen_state", score=0.5,
                confidence=0.0, raw={"available": False}
            )


# ── Presence Engine (Fusion) ──────────────────────────────────────────────────

class PresenceEngine:
    """
    Fuses all presence signals into a single score and operating mode.

    Score fusion uses weighted average, biased toward high-confidence signals.
    """

    # Signal weights — how much each detector contributes
    WEIGHTS = {
        "input_activity":     0.35,
        "voice_activity":     0.25,
        "face_detection":     0.20,
        "bluetooth_proximity":0.12,
        "screen_state":       0.08,
    }

    def __init__(self):
        self.detectors = {
            "input_activity":      InputActivityDetector(),
            "voice_activity":      VoiceActivityDetector(),
            "face_detection":      FaceDetector(),
            "bluetooth_proximity": BluetoothProximityDetector(),
            "screen_state":        ScreenStateDetector(),
        }
        self._current_score = 0.5
        self._current_mode  = "WATCHFUL"
        self._history: list[dict] = []
        self._callbacks: list     = []
        self._last_mode   = None
        self._running     = False

    async def start(self):
        """Start all detectors."""
        logger.info("Starting Presence Engine...")
        for name, detector in self.detectors.items():
            if hasattr(detector, "start"):
                try:
                    await detector.start()
                except Exception as e:
                    logger.warning(f"Detector {name} failed to start: {e}")
        self._running = True
        asyncio.create_task(self._fusion_loop())
        logger.info("Presence Engine running")

    async def _fusion_loop(self):
        """Continuously fuse signals and update score."""
        while self._running:
            await self._update_score()
            await asyncio.sleep(2)   # re-evaluate every 2 seconds

    async def _update_score(self):
        signals: dict[str, PresenceSignal] = {}

        for name, detector in self.detectors.items():
            try:
                sig = await asyncio.wait_for(detector.read(), timeout=3)
                signals[name] = sig
            except Exception as e:
                logger.debug(f"Signal read error ({name}): {e}")

        if not signals:
            return

        # Weighted fusion — only use signals with non-zero confidence
        total_weight = 0.0
        weighted_sum = 0.0

        for name, sig in signals.items():
            if sig.confidence > 0:
                w = self.WEIGHTS.get(name, 0.1) * sig.confidence
                weighted_sum  += sig.score * w
                total_weight  += w

        if total_weight > 0:
            new_score = weighted_sum / total_weight
        else:
            new_score = 0.5   # unknown

        # Smooth score changes (avoid flickering)
        self._current_score = 0.7 * self._current_score + 0.3 * new_score

        # Determine mode
        if self._current_score >= PRESENT_THRESHOLD:
            new_mode = "ASSISTANT"
        elif self._current_score >= UNCERTAIN_THRESHOLD:
            new_mode = "WATCHFUL"
        else:
            new_mode = "AUTONOMOUS"

        # Fire callbacks on mode change
        if new_mode != self._last_mode:
            logger.info(
                f"Presence mode change: {self._last_mode} → {new_mode} "
                f"(score={self._current_score:.2f})"
            )
            self._last_mode    = new_mode
            self._current_mode = new_mode
            for cb in self._callbacks:
                try:
                    await cb(new_mode, self._current_score)
                except Exception as e:
                    logger.error(f"Presence callback error: {e}")

        self._current_mode = new_mode

        # Record history
        self._history.append({
            "timestamp": datetime.now().isoformat(),
            "score":     round(self._current_score, 3),
            "mode":      new_mode,
            "signals":   {
                k: {"score": round(v.score, 2), "confidence": round(v.confidence, 2)}
                for k, v in signals.items()
            },
        })
        if len(self._history) > 500:
            self._history = self._history[-500:]

    def on_mode_change(self, callback):
        """Register callback for mode changes: callback(mode, score)"""
        self._callbacks.append(callback)

    def record_input(self):
        """Call this when any user input is detected."""
        detector = self.detectors.get("input_activity")
        if detector:
            detector.record_activity()

    @property
    def score(self) -> float:
        return round(self._current_score, 3)

    @property
    def mode(self) -> str:
        return self._current_mode

    @property
    def is_present(self) -> bool:
        return self._current_mode == "ASSISTANT"

    @property
    def is_absent(self) -> bool:
        return self._current_mode == "AUTONOMOUS"

    def status(self) -> dict:
        return {
            "score":    self.score,
            "mode":     self.mode,
            "history":  self._history[-10:],
        }

    async def stop(self):
        self._running = False
        face_det = self.detectors.get("face_detection")
        if face_det and hasattr(face_det, "stop"):
            await face_det.stop()
        voice_det = self.detectors.get("voice_activity")
        if voice_det:
            voice_det._running = False


# ── Standalone test ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def main():
        engine = PresenceEngine()

        async def on_change(mode, score):
            print(f"\n🔔 MODE CHANGED → {mode} (score={score:.2f})\n")

        engine.on_mode_change(on_change)
        await engine.start()

        print("Presence Engine running. Press Ctrl+C to stop.")
        print("Try: move your mouse, speak, show face to camera\n")

        while True:
            await asyncio.sleep(3)
            print(
                f"Score: {engine.score:.2f}  Mode: {engine.mode}  "
                f"Present: {engine.is_present}"
            )

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
