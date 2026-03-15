from __future__ import annotations
import asyncio
import json
import logging
import struct
import time
from typing import Set

try:
    import websockets
    from websockets.server import WebSocketServerProtocol
    _WS_AVAILABLE = True
except ImportError:
    _WS_AVAILABLE = False

import numpy as np

logger = logging.getLogger(__name__)


def _make_wav_header(num_samples: int, sample_rate: int = 22050) -> bytes:
    num_channels    = 1
    bits_per_sample = 16
    byte_rate   = sample_rate * num_channels * bits_per_sample // 8
    block_align = num_channels * bits_per_sample // 8
    data_size   = num_samples * block_align
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + data_size, b"WAVE",
        b"fmt ", 16, 1, num_channels,
        sample_rate, byte_rate, block_align, bits_per_sample,
        b"data", data_size,
    )


def raw_pcm_to_wav(raw_bytes: bytes, sample_rate: int = 22050) -> bytes:
    num_samples = len(raw_bytes) // 2
    return _make_wav_header(num_samples, sample_rate) + raw_bytes


class ATCWebSocketServer:
    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8765,
        on_audio_received=None,
    ) -> None:
        self.host = host
        self.port = port
        self.on_audio_received = on_audio_received
        self._clients: Set = set()
        self._server = None

    async def start(self) -> None:
        if not _WS_AVAILABLE:
            logger.error("websockets not installed — WS server disabled")
            return
        self._server = await websockets.serve(
            self._handler, self.host, self.port,
            max_size=10 * 1024 * 1024,
            ping_interval=20,
            ping_timeout=10,
        )
        logger.info("WebSocket server on ws://%s:%d", self.host, self.port)
        await self._server.wait_closed()

    def stop(self) -> None:
        if self._server:
            self._server.close()

    async def _handler(self, ws) -> None:
        self._clients.add(ws)
        logger.info("Client connected: %s (total: %d)", ws.remote_address, len(self._clients))
        await self._send_event(ws, "connected", {"server": "LinuxATC", "version": "0.1.0"})
        try:
            async for message in ws:
                if isinstance(message, bytes):
                    await self._handle_audio(message)
                elif isinstance(message, str):
                    await self._handle_command(ws, message)
        except Exception as e:
            logger.debug("Client disconnected: %s", e)
        finally:
            self._clients.discard(ws)

    async def _handle_audio(self, data: bytes) -> None:
        if self.on_audio_received and len(data) > 0:
            audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            await self.on_audio_received(audio)

    async def _handle_command(self, ws, raw: str) -> None:
        try:
            cmd = json.loads(raw)
            if cmd.get("action") == "ping":
                await self._send_event(ws, "pong", {"timestamp": time.time()})
        except json.JSONDecodeError:
            pass

    async def broadcast_wav(self, raw_pcm: bytes, sample_rate: int = 22050) -> None:
        if not self._clients:
            return
        wav = raw_pcm_to_wav(raw_pcm, sample_rate)
        await self._broadcast_binary(wav)

    async def broadcast_event(self, event_type: str, data: dict) -> None:
        msg = json.dumps({"type": event_type, "data": data, "ts": time.time()})
        dead = set()
        for ws in list(self._clients):
            try:
                await ws.send(msg)
            except Exception:
                dead.add(ws)
        self._clients -= dead

    async def _broadcast_binary(self, data: bytes) -> None:
        dead = set()
        for ws in list(self._clients):
            try:
                await ws.send(data)
            except Exception:
                dead.add(ws)
        self._clients -= dead

    async def _send_event(self, ws, event_type: str, data: dict) -> None:
        try:
            await ws.send(json.dumps({"type": event_type, "data": data}))
        except Exception:
            pass

    @property
    def connected_clients(self) -> int:
        return len(self._clients)
