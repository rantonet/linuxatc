from __future__ import annotations
import asyncio
import logging
import queue
import threading
import numpy as np
from typing import Callable, Awaitable

logger = logging.getLogger(__name__)

try:
    import sounddevice as sd
    _SD_AVAILABLE = True
except ImportError:
    _SD_AVAILABLE = False

try:
    from faster_whisper import WhisperModel
    _WHISPER_AVAILABLE = True
except ImportError:
    logger.warning("faster-whisper not available — STT disabled")
    _WHISPER_AVAILABLE = False


class STTModule:
    def __init__(
        self,
        model_size: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        sample_rate: int = 16000,
        silence_threshold: float = 0.02,
        silence_duration: float = 1.2,
        language: str = "en",
        on_transcription: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.silence_threshold = silence_threshold
        self.silence_duration = silence_duration
        self.language = language
        self.on_transcription = on_transcription
        self._running = False
        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._model = None
        self._loop = None

        if _WHISPER_AVAILABLE:
            logger.info("Loading Whisper model '%s' on %s...", model_size, device)
            self._model = WhisperModel(model_size, device=device, compute_type=compute_type)
            logger.info("Whisper ready.")
        else:
            logger.warning("STT running in mock mode")

    async def start(self) -> None:
        self._running = True
        self._loop = asyncio.get_event_loop()
        if not _WHISPER_AVAILABLE:
            logger.warning("STT not available — mock mode")
            return
        # Server headless: niente microfono locale, aspetta audio dal WebSocket
        logger.info("STT ready — waiting for audio from WebSocket client")
        await self._transcription_loop()

    def stop(self) -> None:
        self._running = False

    async def _transcription_loop(self) -> None:
        while self._running:
            try:
                audio = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: self._audio_queue.get(timeout=0.5)
                )
            except Exception:
                continue
            text = await self._transcribe(audio)
            if text and self.on_transcription:
                await self.on_transcription(text)

    async def _transcribe(self, audio: np.ndarray) -> str:
        if not self._model:
            return ""
        loop = asyncio.get_event_loop()
        try:
            segments, _ = await loop.run_in_executor(
                None,
                lambda: self._model.transcribe(
                    audio,
                    language=self.language,
                    beam_size=3,
                    vad_filter=True,
                )
            )
            text = " ".join(s.text.strip() for s in segments).strip()
            if text:
                logger.info("STT: %s", text)
            return text
        except Exception as e:
            logger.error("Transcription error: %s", e)
            return ""

    async def transcribe_array(self, audio: np.ndarray) -> None:
        if not _WHISPER_AVAILABLE or self._model is None:
            return
        self._audio_queue.put_nowait(audio)

    async def inject_text(self, text: str) -> None:
        if self.on_transcription and text:
            await self.on_transcription(text)
