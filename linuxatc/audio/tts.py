from __future__ import annotations
import asyncio
import logging
import numpy as np
from pathlib import Path

logger = logging.getLogger(__name__)

try:
    import sounddevice as sd
    _SD_AVAILABLE = True
except ImportError:
    _SD_AVAILABLE = False


class TTSModule:
    def __init__(
        self,
        piper_bin: str = "./bin/piper/piper",
        model: str = "./models/piper/en_US-lessac-high.onnx",
        speed: float = 1.1,
        radio_effect: bool = True,
        mode: str = "stream",
    ) -> None:
        self.piper_bin = piper_bin
        self.model = model
        self.speed = speed
        self.radio_effect = radio_effect
        self.mode = mode
        self._lock = asyncio.Lock()
        self.on_audio_ready = None

    async def speak(self, text: str) -> bytes | None:
        if not text.strip():
            return None
        async with self._lock:
            raw = await self._synthesize(text)
            if raw is None:
                return None
            if self.radio_effect:
                raw = self._apply_radio_effect_raw(raw)
            if self.mode == "stream" and self.on_audio_ready:
                await self.on_audio_ready(raw, 22050)
                return raw
            elif self.mode == "local":
                await self._play_local(raw)
                return None
            return raw

    async def _synthesize(self, text: str) -> bytes | None:
        if not Path(self.piper_bin).exists():
            logger.warning("Piper not found at '%s'", self.piper_bin)
            return None
        cmd = [
            self.piper_bin,
            "--model", self.model,
            "--output-raw",
            "--length-scale", str(round(1.0 / self.speed, 3)),
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await asyncio.wait_for(
                proc.communicate(input=text.encode()),
                timeout=15.0
            )
            return stdout if stdout else None
        except FileNotFoundError:
            logger.warning("Piper binary not found")
            return None
        except asyncio.TimeoutError:
            logger.warning("Piper timeout: %s", text[:50])
            return None

    def _apply_radio_effect_raw(self, raw: bytes) -> bytes:
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        audio = self._radio_filter(audio, 22050)
        audio = np.clip(audio, -1.0, 1.0)
        return (audio * 32767).astype(np.int16).tobytes()

    @staticmethod
    def _radio_filter(audio: np.ndarray, sr: int) -> np.ndarray:
        try:
            from scipy.signal import butter, sosfilt
            nyq = sr / 2.0
            sos = butter(4, [300 / nyq, 3400 / nyq], btype="band", output="sos")
            audio = sosfilt(sos, audio).astype(np.float32)
        except ImportError:
            pass
        noise = np.random.normal(0, 0.003, audio.shape).astype(np.float32)
        return np.tanh((audio + noise) * 1.2).astype(np.float32)

    async def _play_local(self, raw: bytes) -> None:
        if not _SD_AVAILABLE:
            return
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None, lambda: sd.play(audio, samplerate=22050, blocking=True)
        )


class MockTTS:
    on_audio_ready = None

    async def speak(self, text: str) -> None:
        if text.strip():
            logger.info("ATC: %s", text)
            print(f"\n[ATC] {text}\n")
