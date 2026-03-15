from __future__ import annotations
import asyncio
import socket
import struct
import logging
from typing import Callable, Awaitable

from linuxatc.core.state import AircraftData

logger = logging.getLogger(__name__)

_ROW_SPEEDS   = 3
_ROW_ATTITUDE = 17
_ROW_LATLON   = 20
_ROW_GEAR     = 134
_ROW_THROTTLE = 37


class XPlaneBridge:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 49000,
        on_update: Callable[[AircraftData], Awaitable[None]] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.on_update = on_update
        self._data: AircraftData = AircraftData()
        self._running = False
        self._sock = None

    async def start(self) -> None:
        self._running = True
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self._sock.setblocking(False)
        logger.info("XPlane bridge listening on %s:%d", self.host, self.port)
        loop = asyncio.get_event_loop()
        while self._running:
            try:
                raw = await loop.sock_recv(self._sock, 4096)
                self._parse_packet(raw)
                if self.on_update:
                    await self.on_update(self._data)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug("UDP recv error: %s", e)
                await asyncio.sleep(0.05)

    def stop(self) -> None:
        self._running = False
        if self._sock:
            self._sock.close()

    def _parse_packet(self, raw: bytes) -> None:
        if len(raw) < 5:
            return
        if raw[:4] != b"DATA":
            return
        offset = 5
        record_size = 4 + 8 * 4
        while offset + record_size <= len(raw):
            row_idx = struct.unpack_from("<i", raw, offset)[0]
            floats  = struct.unpack_from("<8f", raw, offset + 4)
            offset += record_size
            self._apply_row(row_idx, floats)
        self._data.on_ground = self._data.altitude_agl_ft < 5.0

    def _apply_row(self, row: int, v: tuple) -> None:
        d = self._data
        if row == _ROW_SPEEDS:
            d.speed_kts = v[0]
        elif row == _ROW_ATTITUDE:
            d.vs_fpm       = v[2] * 196.85
            d.heading_true = v[2]
        elif row == _ROW_LATLON:
            d.latitude       = v[0]
            d.longitude      = v[1]
            d.altitude_msl_ft = v[2] * 3.28084
            d.altitude_agl_ft = v[3] * 3.28084
        elif row == _ROW_GEAR:
            d.gear_down = v[0] > 0.5
        elif row == _ROW_THROTTLE:
            d.engines_running = any(vv > 100.0 for vv in v[:4])


class SimulatedBridge:
    def __init__(
        self,
        on_update: Callable[[AircraftData], Awaitable[None]] | None = None,
        hz: int = 10,
    ) -> None:
        self.on_update = on_update
        self.hz = hz
        self._t = 0.0

    async def start(self) -> None:
        logger.info("SimulatedBridge running (no X-Plane needed)")
        while True:
            data = self._tick()
            if self.on_update:
                await self.on_update(data)
            await asyncio.sleep(1.0 / self.hz)
            self._t += 1.0 / self.hz

    def stop(self) -> None:
        pass

    def _tick(self) -> AircraftData:
        t = self._t
        d = AircraftData()
        if t < 10:
            d.engines_running = False
            d.on_ground = True
        elif t < 20:
            d.engines_running = True
            d.on_ground = True
            d.speed_kts = 0
        elif t < 60:
            d.engines_running = True
            d.on_ground = True
            d.speed_kts = 15 + (t - 20) * 0.1
        elif t < 70:
            d.engines_running = True
            d.on_ground = True
            d.speed_kts = 80 + (t - 60) * 12
        else:
            elapsed = t - 70
            d.engines_running = True
            d.on_ground = False
            d.speed_kts = 200 + elapsed * 2
            d.altitude_agl_ft = elapsed * 300
            d.altitude_msl_ft = d.altitude_agl_ft + 13
            d.vs_fpm = 1800
        return d
