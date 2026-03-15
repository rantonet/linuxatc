"""
Rules Engine — phraseology ICAO Europa.

Deterministico: dato un intent e lo stato corrente,
restituisce sempre la risposta ATC corretta senza LLM.
Il NLU è usato solo per parsare l'input del pilota.
"""
from __future__ import annotations
import random
import logging
from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional

from linuxatc.core.state import FlightState, FlightPhase
from linuxatc.config.settings import settings

logger = logging.getLogger(__name__)


class PilotIntent(Enum):
    """Intent riconoscibili dall'NLU."""
    UNKNOWN             = auto()
    REQUEST_TAXI        = auto()   # "request taxi" / "pronto al taxi"
    READY_FOR_DEPARTURE = auto()   # "ready for departure" / "pronto al decollo"
    LINEUP_ACKNOWLEDGED = auto()   # "lineup and wait, <callsign>"
    TAKEOFF_ACKNOWLEDGED = auto()  # "cleared takeoff, <callsign>"
    INITIAL_CONTACT     = auto()   # primo contatto con una frequenza
    READBACK_SQUAWK     = auto()   # "squawk XXXX"
    REQUEST_QNH         = auto()
    REPORT_POSITION     = auto()
    CONFIRM_ALTITUDE    = auto()
    MISSED_APPROACH     = auto()
    REQUEST_AGAIN       = auto()   # "say again"


@dataclass
class ATCResponse:
    text: str                          # Testo da sintetizzare (TTS)
    log: str = ""                      # Log leggibile (UI)
    phase_advance: Optional[FlightPhase] = None  # se la risposta avanza la fase ATC


class RulesEngine:
    """
    Genera risposte ATC ICAO deterministiche.
    Ogni metodo gestisce un intent specifico.
    """

    def __init__(self, state: FlightState) -> None:
        self.state = state
        self._qnh_hpa = self._random_qnh()
        self._runways = self._default_runways()

    # -------------------------------------------------------------------------
    # Entry point principale
    # -------------------------------------------------------------------------

    def respond(self, intent: PilotIntent, extras: dict | None = None) -> ATCResponse | None:
        """
        Dato un intent, restituisce la risposta ATC appropriata
        oppure None se l'intent non è gestibile in questa fase.
        """
        extras = extras or {}
        cs = settings.aircraft_callsign
        atc = settings.atc_callsign

        handlers = {
            PilotIntent.REQUEST_TAXI:         self._handle_request_taxi,
            PilotIntent.READY_FOR_DEPARTURE:  self._handle_ready_departure,
            PilotIntent.LINEUP_ACKNOWLEDGED:  self._handle_lineup_ack,
            PilotIntent.TAKEOFF_ACKNOWLEDGED: self._handle_takeoff_ack,
            PilotIntent.INITIAL_CONTACT:      self._handle_initial_contact,
            PilotIntent.READBACK_SQUAWK:      self._handle_readback_squawk,
            PilotIntent.REQUEST_QNH:          self._handle_qnh,
            PilotIntent.REPORT_POSITION:      self._handle_position_report,
            PilotIntent.REQUEST_AGAIN:        self._handle_say_again,
        }

        handler = handlers.get(intent)
        if handler is None:
            logger.debug("No handler for intent %s", intent.name)
            return None

        return handler(cs, atc, extras)

    # -------------------------------------------------------------------------
    # Handlers
    # -------------------------------------------------------------------------

    def _handle_request_taxi(self, cs: str, atc: str, _: dict) -> ATCResponse | None:
        if self.state.taxi_clearance_issued:
            return ATCResponse(
                text=f"{cs}, taxi clearance already issued. Proceed as instructed.",
                log="Duplicate taxi request"
            )
        if self.state.phase not in (FlightPhase.PARKED, FlightPhase.STARTUP):
            return None

        rwy = self._assign_runway()
        self.state.assigned_runway = rwy
        self.state.taxi_clearance_issued = True

        # Phraseology ICAO standard
        via = self._random_taxi_route(rwy)
        text = (
            f"{cs}, {atc}. "
            f"Taxi to holding point {rwy} via {via}. "
            f"Q N H {self._qnh_str()}, runway {self._spell_runway(rwy)}."
        )
        return ATCResponse(text=text, log=f"Taxi clearance issued: RWY {rwy} via {via}")

    def _handle_ready_departure(self, cs: str, atc: str, _: dict) -> ATCResponse | None:
        if not self.state.taxi_clearance_issued:
            return ATCResponse(
                text=f"{cs}, {atc}. Taxi clearance not yet issued. Request taxi first.",
                log="Departure request before taxi clearance"
            )
        if self.state.takeoff_clearance_issued:
            return ATCResponse(
                text=f"{cs}, hold position. Takeoff clearance already issued.",
                log="Duplicate departure request"
            )

        rwy = self.state.assigned_runway or self._assign_runway()

        # Prima: lineup and wait
        self.state.phase = FlightPhase.LINEUP
        text = (
            f"{cs}, {atc}. "
            f"Runway {self._spell_runway(rwy)}, line up and wait. "
            f"Traffic on final."
        )
        return ATCResponse(
            text=text,
            log=f"Lineup and wait RWY {rwy}",
            phase_advance=FlightPhase.LINEUP
        )

    def _handle_lineup_ack(self, cs: str, atc: str, _: dict) -> ATCResponse | None:
        if self.state.phase != FlightPhase.LINEUP:
            return None

        rwy = self.state.assigned_runway
        dep_freq = "120 decimal 9"
        initial_climb = "5000"

        self.state.takeoff_clearance_issued = True
        text = (
            f"{cs}, {atc}. "
            f"Runway {self._spell_runway(rwy)}, cleared for takeoff. "
            f"Wind calm. "
            f"Climb to {initial_climb} feet, "
            f"contact departure {dep_freq} passing {int(int(initial_climb)//2)} feet."
        )
        return ATCResponse(
            text=text,
            log=f"Cleared for takeoff RWY {rwy}",
            phase_advance=FlightPhase.TAKEOFF
        )

    def _handle_takeoff_ack(self, cs: str, atc: str, _: dict) -> ATCResponse | None:
        # Pilota ha letto back la clearance — nessuna risposta necessaria di norma
        return ATCResponse(
            text="",  # silenzio — ATC non risponde al readback
            log="Takeoff clearance acknowledged by pilot"
        )

    def _handle_initial_contact(self, cs: str, atc: str, extras: dict) -> ATCResponse:
        # Primo contatto con una frequenza (es. Approach)
        squawk = self._assign_squawk()
        self.state.assigned_squawk = squawk
        self.state.approach_contact_made = True

        alt_ft = int(self.state.aircraft.altitude_msl_ft)
        text = (
            f"{cs}, {atc}, identified. "
            f"Descend to 4000 feet, QNH {self._qnh_str()}. "
            f"Squawk {self._spell_squawk(squawk)}. "
            f"Expect ILS approach runway {self._spell_runway(self._assign_runway())}."
        )
        return ATCResponse(
            text=text,
            log=f"Initial contact acknowledged, squawk {squawk}",
            phase_advance=FlightPhase.APPROACH
        )

    def _handle_readback_squawk(self, cs: str, atc: str, extras: dict) -> ATCResponse:
        return ATCResponse(
            text=f"{cs}, {atc}, readback correct.",
            log="Squawk readback correct"
        )

    def _handle_qnh(self, cs: str, atc: str, _: dict) -> ATCResponse:
        return ATCResponse(
            text=f"{cs}, Q N H {self._qnh_str()}.",
            log=f"QNH: {self._qnh_hpa} hPa"
        )

    def _handle_position_report(self, cs: str, atc: str, extras: dict) -> ATCResponse:
        alt = int(self.state.aircraft.altitude_msl_ft)
        return ATCResponse(
            text=f"{cs}, {atc}, roger. Report final.",
            log="Position report acknowledged"
        )

    def _handle_say_again(self, cs: str, atc: str, _: dict) -> ATCResponse:
        return ATCResponse(
            text=f"{cs}, say again.",
            log="Say again requested"
        )

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _assign_runway(self) -> str:
        if self.state.assigned_runway:
            return self.state.assigned_runway
        return self._runways[0]

    def _assign_squawk(self) -> str:
        # Range transponder ICAO non-discretionary
        return str(random.randint(2001, 2077)).zfill(4)

    def _random_taxi_route(self, rwy: str) -> str:
        routes = {
            "16R": "Alpha, Bravo, Golf",
            "16L": "Alpha, Charlie, Hotel",
            "34R": "Delta, Echo, November",
            "34L": "Delta, Foxtrot, Lima",
        }
        return routes.get(rwy, "Alpha, Bravo")

    def _spell_runway(self, rwy: str) -> str:
        """'16R' → 'one six right'"""
        mapping = {"L": "left", "R": "right", "C": "centre"}
        num = ""
        suffix = ""
        for ch in rwy:
            if ch.isdigit():
                num += ch
            else:
                suffix = mapping.get(ch, ch)
        spelled = " ".join(num)  # '16' → '1 6'
        return f"{spelled} {suffix}".strip()

    def _spell_squawk(self, sq: str) -> str:
        """'2043' → 'two zero four three'"""
        words = {
            "0": "zero", "1": "one", "2": "two", "3": "three",
            "4": "four", "5": "five", "6": "six", "7": "seven",
        }
        return " ".join(words.get(d, d) for d in sq)

    def _qnh_str(self) -> str:
        """1013 → 'one zero one three'"""
        return self._spell_squawk(str(self._qnh_hpa))

    @staticmethod
    def _random_qnh() -> int:
        return random.randint(995, 1030)

    @staticmethod
    def _default_runways() -> list[str]:
        """Piste di default (LIRF)."""
        return ["16R", "16L", "34R", "34L"]
