from __future__ import annotations
import asyncio
import logging
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Awaitable

logger = logging.getLogger(__name__)


class FlightPhase(Enum):
    UNKNOWN      = auto()
    PARKED       = auto()
    STARTUP      = auto()
    TAXI_OUT     = auto()
    LINEUP       = auto()
    TAKEOFF      = auto()
    DEPARTURE    = auto()
    ENROUTE      = auto()
    DESCENT      = auto()
    APPROACH     = auto()
    LANDING      = auto()
    TAXI_IN      = auto()
    SHUTDOWN     = auto()


_CLIMB_AGL_FT       = 500
_DEPARTURE_AGL_FT   = 3000
_APPROACH_AGL_FT    = 6000
_APPROACH_SPEED_KTS = 180
_TAXI_SPEED_KTS     = 30
_GROUND_SPEED_MIN   = 0.5


@dataclass
class AircraftData:
    latitude:        float = 0.0
    longitude:       float = 0.0
    altitude_msl_ft: float = 0.0
    altitude_agl_ft: float = 0.0
    speed_kts:       float = 0.0
    heading_true:    float = 0.0
    vs_fpm:          float = 0.0
    on_ground:       bool  = True
    engines_running: bool  = False
    flaps_ratio:     float = 0.0
    gear_down:       bool  = True
    squawk:          str   = "2000"
    com1_freq:       float = 121.500


@dataclass
class FlightState:
    phase:    FlightPhase = FlightPhase.UNKNOWN
    aircraft: AircraftData = field(default_factory=AircraftData)

    taxi_clearance_issued:    bool = False
    takeoff_clearance_issued: bool = False
    approach_contact_made:    bool = False
    landing_clearance_issued: bool = False
    assigned_runway:          str  = ""
    assigned_squawk:          str  = ""
    cleared_altitude_ft:      int  = 0

    _phase_listeners: list[Callable[[FlightPhase, FlightPhase], Awaitable[None]]] = field(
        default_factory=list, repr=False
    )

    def on_phase_change(self, cb: Callable[[FlightPhase, FlightPhase], Awaitable[None]]) -> None:
        self._phase_listeners.append(cb)

    async def update(self, data: AircraftData) -> None:
        self.aircraft = data
        new_phase = self._infer_phase(data)
        if new_phase != self.phase:
            old = self.phase
            self.phase = new_phase
            logger.info("Phase: %s → %s", old.name, new_phase.name)
            for cb in self._phase_listeners:
                await cb(old, new_phase)

    def _infer_phase(self, d: AircraftData) -> FlightPhase:
        if not d.engines_running and d.on_ground:
            if self.phase in (FlightPhase.TAXI_IN, FlightPhase.LANDING):
                return FlightPhase.SHUTDOWN
            return FlightPhase.PARKED

        if d.on_ground and d.engines_running:
            if d.speed_kts < _GROUND_SPEED_MIN:
                if self.phase == FlightPhase.UNKNOWN:
                    return FlightPhase.STARTUP
                if self.phase == FlightPhase.PARKED:
                    return FlightPhase.STARTUP
                if self.phase == FlightPhase.STARTUP:
                    return FlightPhase.STARTUP
                if self.phase in (FlightPhase.TAXI_IN, FlightPhase.SHUTDOWN):
                    return FlightPhase.SHUTDOWN
                return self.phase
            if d.speed_kts < _TAXI_SPEED_KTS:
                if self.phase in (FlightPhase.LANDING,):
                    return FlightPhase.TAXI_IN
                return FlightPhase.TAXI_OUT
            return FlightPhase.TAKEOFF

        if d.altitude_agl_ft < _CLIMB_AGL_FT:
            return FlightPhase.LANDING if d.vs_fpm < -100 else FlightPhase.TAKEOFF
        if d.altitude_agl_ft < _DEPARTURE_AGL_FT:
            return FlightPhase.DEPARTURE
        if d.altitude_agl_ft < _APPROACH_AGL_FT and d.speed_kts < _APPROACH_SPEED_KTS:
            return FlightPhase.APPROACH
        if d.vs_fpm < -300:
            return FlightPhase.DESCENT
        return FlightPhase.ENROUTE

    def reset_atc_flags(self) -> None:
        self.taxi_clearance_issued    = False
        self.takeoff_clearance_issued = False
        self.approach_contact_made    = False
        self.landing_clearance_issued = False
        self.assigned_runway          = ""
        self.assigned_squawk          = ""
        self.cleared_altitude_ft      = 0
