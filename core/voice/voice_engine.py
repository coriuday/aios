#!/usr/bin/env python3
"""
AIOS Voice Engine — Full Conversational Voice
Wake word detection → Speech-to-text → AI response → Text-to-speech

Flow:
  Always listening (low CPU)
  Hears "Hey AIOS" → activates
  Records your speech → Whisper transcribes
  Sends to AI daemon → gets response
  Piper TTS speaks response aloud
  Returns to listening

Feels exactly like talking to JARVIS.
"""

import asyncio
import json
import logging
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional, Callable

logger = logging.getLogger("aios.voice")

AIOS_DIR     = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
DAEMON_SOCK  = AIOS_DIR / "daemon.sock"
VOICE_DIR    = AIOS_DIR / "voice"
VOICE_DIR.mkdir(parents=True, exist_ok=True)

# Wake words (any of these activates AIOS)
WAKE_WORDS   = ["hey aios", "aios", "hey jarvis", "computer"]
SAMPLE_RATE  = 16000
CHANNELS     = 1


class WakeWordDetector:
    """
    Lightweight always-on wake word detection.
    Uses Vosk (offline, fast) or falls back to energy-based detection.
    CPU usage: ~2% when idle.
    """

    def __init__(self, wake_words: list[str] = WAKE_WORDS):
        self.wake_words   = [w.lower() for w in wake_words]
        self._callback:   Optional[Callable] = None
        self._running     = False
        self._vosk_available = False
        self._setup_vosk()

    def _setup_vosk(self):
        try:
            from vosk import Model, KaldiRecognizer
            model_path = VOICE_DIR / "vosk-model-small-en"
            if not model_path.exists():
                logger.info("Vosk model not found — will download on first run")
                return
            self._vosk_model     = Model(str(model_path))
            self._vosk_available = True
            logger.info("Vosk wake word detection ready")
        except ImportError:
            logger.info("Vosk not installed — using energy-based wake detection")
        except Exception as e:
            logger.warning(f"Vosk setup failed: {e}")

    def on_wake(self, callback: Callable):
        self._callback = callback

    async def start(self):
        self._running = True
        if self._vosk_available:
            thread = threading.Thread(target=self._vosk_listen_loop, daemon=True)
        else:
            thread = threading.Thread(target=self._energy_listen_loop, daemon=True)
        thread.start()
        logger.info(f"Wake word detector listening for: {self.wake_words}")

    def _vosk_listen_loop(self):
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer
            import json as _json

            rec = KaldiRecognizer(self._vosk_model, SAMPLE_RATE)
            rec.SetWords(True)

            with sd.RawInputStream(
                samplerate=SAMPLE_RATE, blocksize=8000,
                dtype="int16", channels=1,
            ) as stream:
                logger.info("Vosk wake word loop running")
                while self._running:
                    data, _ = stream.read(4000)
                    if rec.AcceptWaveform(bytes(data)):
                        result = _json.loads(rec.Result())
                        text   = result.get("text", "").lower()
                        if text and any(w in text for w in self.wake_words):
                            logger.info(f"Wake word detected: '{text}'")
                            if self._callback:
                                asyncio.run_coroutine_threadsafe(
                                    self._callback(text),
                                    asyncio.get_event_loop()
                                )
        except Exception as e:
            logger.error(f"Vosk listen loop error: {e}")

    def _energy_listen_loop(self):
        """
        Fallback: energy-based detection.
        Not wake-word specific, but activates on loud sounds.
        """
        try:
            import sounddevice as sd
            import numpy as np

            THRESHOLD = 0.02
            WINDOW    = 0.5   # seconds
            FRAMES    = int(SAMPLE_RATE * WINDOW)

            logger.info("Energy-based voice activation running")
            while self._running:
                audio = sd.rec(FRAMES, samplerate=SAMPLE_RATE,
                               channels=1, dtype="float32")
                sd.wait()
                rms = np.sqrt(np.mean(audio**2))
                if rms > THRESHOLD:
                    logger.debug(f"Voice energy detected: {rms:.4f}")
                    if self._callback:
                        asyncio.run_coroutine_threadsafe(
                            self._callback("voice_activity"),
                            asyncio.get_event_loop()
                        )
                    time.sleep(1)   # brief pause after activation
        except Exception as e:
            logger.error(f"Energy listen loop error: {e}")

    def stop(self):
        self._running = False


class SpeechToText:
    """
    Transcribes speech to text using OpenAI Whisper (local).
    Records until silence detected, then transcribes.
    """

    def __init__(self, model_size: str = "base"):
        self.model_size = model_size
        self._model     = None
        self._load_model()

    def _load_model(self):
        try:
            import whisper
            self._model = whisper.load_model(self.model_size)
            logger.info(f"Whisper STT model loaded: {self.model_size}")
        except ImportError:
            logger.warning("openai-whisper not installed")
        except Exception as e:
            logger.warning(f"Whisper load failed: {e}")

    async def listen_and_transcribe(self,
                                     max_seconds: float = 8.0,
                                     silence_threshold: float = 0.01,
                                     silence_duration: float = 1.2) -> Optional[str]:
        """
        Record audio until silence, then transcribe.
        Returns transcribed text or None.
        """
        if not self._model:
            return None

        import sounddevice as sd
        import numpy as np

        logger.info("STT: Recording...")
        chunks   = []
        silent   = 0.0
        chunk_s  = 0.1  # 100ms chunks
        chunk_n  = int(SAMPLE_RATE * chunk_s)
        total    = 0.0

        # Start recording
        stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                                 dtype="float32", blocksize=chunk_n)
        stream.start()

        try:
            while total < max_seconds:
                audio_chunk, _ = stream.read(chunk_n)
                chunks.append(audio_chunk.copy())
                rms     = float(np.sqrt(np.mean(audio_chunk**2)))
                total  += chunk_s

                if rms < silence_threshold:
                    silent += chunk_s
                    if silent >= silence_duration and total > 0.5:
                        break   # Enough silence — done speaking
                else:
                    silent = 0.0
        finally:
            stream.stop()
            stream.close()

        if not chunks:
            return None

        # Combine all chunks
        audio = np.concatenate(chunks, axis=0).flatten()

        if float(np.sqrt(np.mean(audio**2))) < 0.005:
            logger.debug("STT: Audio too quiet, skipping")
            return None

        # Save to temp file and transcribe
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            tmp_path = f.name

        try:
            import soundfile as sf
            sf.write(tmp_path, audio, SAMPLE_RATE)
            result = self._model.transcribe(tmp_path, language="en", fp16=False)
            text   = result["text"].strip()
            logger.info(f"STT transcribed: '{text}'")
            return text if text else None
        except Exception as e:
            logger.error(f"Transcription error: {e}")
            return None
        finally:
            Path(tmp_path).unlink(missing_ok=True)


class TextToSpeech:
    """
    Converts AI responses to natural speech using Piper TTS.
    Piper runs locally, no internet needed, sounds natural.
    """

    # Piper voice options (install with: pip install piper-tts)
    DEFAULT_VOICE = "en_US-lessac-medium"

    def __init__(self, voice: str = None):
        self.voice   = voice or os.environ.get("AIOS_TTS_VOICE", self.DEFAULT_VOICE)
        self._piper  = None
        self._setup()

    def _setup(self):
        try:
            from piper.voice import PiperVoice
            model_path = VOICE_DIR / f"{self.voice}.onnx"
            if not model_path.exists():
                logger.info(f"Piper voice model not found: {model_path}")
                logger.info("Install with: python -m piper.download en_US-lessac-medium")
                return
            self._piper = PiperVoice.load(str(model_path))
            logger.info(f"Piper TTS ready: {self.voice}")
        except ImportError:
            logger.info("piper-tts not installed — trying espeak fallback")
        except Exception as e:
            logger.warning(f"Piper setup failed: {e}")

    async def speak(self, text: str):
        """Speak text aloud. Non-blocking — runs in thread."""
        # Clean text for speech (remove markdown, code blocks)
        import re
        text = re.sub(r"```[\s\S]*?```", "code block omitted", text)
        text = re.sub(r"`[^`]+`",        "", text)
        text = re.sub(r"\*+([^*]+)\*+",  r"\1", text)
        text = re.sub(r"#{1,6}\s",       "", text)
        text = text.strip()

        if not text:
            return

        # Truncate very long responses for speech
        if len(text) > 500:
            text = text[:500] + "... I'll show the full response on screen."

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._speak_sync, text)

    def _speak_sync(self, text: str):
        """Synchronous TTS — runs in thread pool."""
        if self._piper:
            self._speak_piper(text)
        else:
            self._speak_espeak(text)

    def _speak_piper(self, text: str):
        try:
            import sounddevice as sd
            import numpy as np

            audio_chunks = []
            with self._piper.to_stream(text) as stream:
                for chunk in stream:
                    audio_chunks.append(chunk)

            if audio_chunks:
                audio = np.concatenate(audio_chunks)
                sd.play(audio, samplerate=self._piper.config.sample_rate)
                sd.wait()
        except Exception as e:
            logger.error(f"Piper TTS error: {e}")
            self._speak_espeak(text)

    def _speak_espeak(self, text: str):
        """Fallback TTS using espeak (available on most Linux)."""
        try:
            subprocess.run(
                ["espeak", "-s", "160", "-v", "en", text],
                timeout=30, capture_output=True
            )
        except FileNotFoundError:
            try:
                subprocess.run(
                    ["festival", "--tts"],
                    input=text.encode(), timeout=30, capture_output=True
                )
            except Exception:
                logger.warning("No TTS available (install espeak or piper-tts)")
        except Exception as e:
            logger.error(f"espeak error: {e}")


class VoiceEngine:
    """
    The complete voice interface.
    Always listening, conversational, natural.

    Usage:
      engine = VoiceEngine()
      await engine.start()   # starts listening forever
    """

    def __init__(self):
        self.wake_detector = WakeWordDetector(WAKE_WORDS)
        self.stt           = SpeechToText(
            model_size=os.environ.get("AIOS_WHISPER_MODEL", "base")
        )
        self.tts           = TextToSpeech()
        self._active       = False   # True when processing a command
        self._running      = False
        self._conv_history: list[dict] = []

    async def start(self):
        """Start the always-on voice loop."""
        self._running = True
        self.wake_detector.on_wake(self._on_wake_word)
        await self.wake_detector.start()

        # Announce ready
        await asyncio.sleep(1)
        await self.tts.speak("AIOS voice interface ready. Say 'Hey AIOS' to activate.")
        logger.info("Voice engine started and listening")

        # Keep running
        while self._running:
            await asyncio.sleep(0.5)

    async def _on_wake_word(self, detected_text: str):
        """Called when wake word is detected."""
        if self._active:
            return   # Already processing

        self._active = True
        try:
            await self._handle_voice_command()
        finally:
            self._active = False

    async def _handle_voice_command(self):
        """Record, transcribe, query AI, and speak response."""
        # Signal activation (short beep or visual cue)
        await self._activation_signal()

        # Record and transcribe
        text = await self.stt.listen_and_transcribe()
        if not text:
            await self.tts.speak("I didn't catch that. Try again.")
            return

        logger.info(f"Voice command: '{text}'")

        # Handle exit commands
        if any(w in text.lower() for w in ["stop listening", "go to sleep", "quiet mode"]):
            await self.tts.speak("Going quiet. Say 'Hey AIOS' to wake me.")
            return

        # Query AIOS daemon
        response = await self._query_daemon(text)

        # Speak response
        if response:
            await self.tts.speak(response)

            # Show on screen too (desktop notification for long responses)
            if len(response) > 200:
                subprocess.Popen([
                    "notify-send", "AIOS", response[:300],
                    "--urgency=low", "--icon=computer"
                ], stderr=subprocess.DEVNULL)

    async def _activation_signal(self):
        """Short audio/visual signal that AIOS heard the wake word."""
        try:
            # Play a short beep
            subprocess.Popen(
                ["paplay", "--volume=30000",
                 "/usr/share/sounds/freedesktop/stereo/message.oga"],
                stderr=subprocess.DEVNULL
            )
        except Exception:
            pass

    async def _query_daemon(self, prompt: str) -> Optional[str]:
        """Send voice query to AIOS daemon and get response."""
        payload = json.dumps({
            "action": "query",
            "prompt": prompt,
            "source": "voice",
        }).encode()

        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.connect(str(DAEMON_SOCK))
            sock.sendall(payload)
            sock.shutdown(socket.SHUT_WR)

            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            sock.close()

            result   = json.loads(b"".join(chunks).decode())
            response = result.get("response", "Sorry, I had trouble processing that.")
            return response

        except Exception as e:
            logger.error(f"Daemon query error: {e}")
            return "I'm having trouble connecting to my core. Please check if AIOS daemon is running."

    async def say(self, text: str):
        """Directly speak text (called by other modules)."""
        await self.tts.speak(text)

    def stop(self):
        self._running = False
        self.wake_detector.stop()


# ── Standalone entry point ────────────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def main():
        engine = VoiceEngine()
        await engine.start()

    asyncio.run(main())
