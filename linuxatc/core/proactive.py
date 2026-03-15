"""
Proactive ATC — trasmissioni automatiche del controllore.

Il controllore non aspetta sempre che il pilota parli.
Questo modulo gestisce:
  - ATIS automatico all'avvio
  - Handoff di frequenza
  - Traffic calls
  - Altitude reminders
  - Missed approach go-around instructions
"""
from __future__ import annotations
import asyncio
import logging
import random
from dataclasses import dataclass, field
from typing import Callable, Awaitable

from linuxatc.core.state import FlightState, FlightPhase
from linuxatc.config.settings import settings

logger = logging.getLogger(__name__)


@dataclass
class Transmission:
    text: str
    log: str = ""
    delay_s: float = 0.0  # ritardo prima di trasmettere (realismo)


class ProactiveATC:
    """
    Ascolta i cambi di fase e genera trasmissioni ATC automatiche.
    Viene istanziato dopo FlightState e iniettato come listener.
    """

    def __init__(
        self,
        state: FlightState,
        on_transmit: Callable[[str, str], Awaitable[None]],
    ) -> None:
        """
        on_transmit(text, log) — callback che parla via TTS e logga.
        """
        self.state = state
        self._transmit = on_transmit
        self._atis_letter = self._random_atis_letter()
        self._handoff_done: set[str] = set()

        # Registra il listener di fase
        state.on_phase_change(self._on_phase_change)

    # -------------------------------------------------------------------------
    # Phase change handler
    # -------------------------------------------------------------------------

    async def _on_phase_change(self, old: FlightPhase, new: FlightPhase) -> None:
        tx = self._select_transmission(old, new)
        if tx:
            if tx.delay_s > 0:
                await asyncio.sleep(tx.delay_s)
            await self._transmit(tx.text, tx.log)

    def _select_transmission(
        self, old: FlightPhase, new: FlightPhase
    ) -> Transmission | None:
        cs  = settings.aircraft_callsign
        atc = settings.atc_callsign

        # ── Startup → trasmette ATIS ──────────────────────────────────────
        if new == FlightPhase.STARTUP and old == FlightPhase.PARKED:
            return Transmission(
                text=self._atis_text(),
                log=f"ATIS {self._atis_letter} broadcast",
                delay_s=2.0,
            )

        # ── Takeoff → passa a Departure ───────────────────────────────────
        if new == FlightPhase.DEPARTURE and old == FlightPhase.TAKEOFF:
            if "departure" not in self._handoff_done:
                self._handoff_done.add("departure")
                dep_freq = "120 decimal 9"
                return Transmission(
                    text=(
                        f"{cs}, contact {settings.airport_icao} Departure "
                        f"{dep_freq}. Good day."
                    ),
                    log=f"Handoff to Departure {dep_freq}",
                    delay_s=1.5,
                )

        # ── Descent → passa ad Approach ───────────────────────────────────
        if new == FlightPhase.APPROACH and old in (FlightPhase.DESCENT, FlightPhase.ENROUTE):
            if "approach" not in self._handoff_done:
                self._handoff_done.add("approach")
                app_freq = "119 decimal 2"
                return Transmission(
                    text=(
                        f"{cs}, descend to flight level one one zero. "
                        f"Contact {settings.airport_icao} Approach {app_freq}."
                    ),
                    log=f"Handoff to Approach {app_freq}",
                    delay_s=1.0,
                )

        # ── Approach → ILS intercept reminder ────────────────────────────
        if new == FlightPhase.APPROACH and old == FlightPhase.DESCENT:
            rwy = self.state.assigned_runway or "16 right"
            return Transmission(
                text=(
                    f"{cs}, {atc}. "
                    f"Expect ILS approach runway {rwy}. "
                    f"Report established."
                ),
                log="ILS approach expectation issued",
                delay_s=3.0,
            )

        # ── Taxi in dopo atterraggio ──────────────────────────────────────
        if new == FlightPhase.TAXI_IN and old == FlightPhase.LANDING:
            vacate_exit = random.choice(["Juliet", "Kilo", "Lima"])
            return Transmission(
                text=(
                    f"{cs}, {atc}. "
                    f"Vacate runway via {vacate_exit}. "
                    f"Contact Ground one two one decimal eight."
                ),
                log=f"Vacate runway via {vacate_exit}",
                delay_s=0.5,
            )

        return None

    # -------------------------------------------------------------------------
    # ATIS
    # -------------------------------------------------------------------------

    def _atis_text(self) -> str:
        """
        Genera un ATIS sintetico realistico.
        In produzione questo verrebbe caricato da METAR/dati reali.
        """
        airport  = settings.airport_icao
        letter   = self._atis_letter
        rwy      = self.state.assigned_runway or "16 right"
        wind_dir = random.choice([150, 160, 170, 340, 350])
        wind_kts = random.randint(4, 12)
        vis_km   = random.choice([10, 10, 10, 8, 6])
        cloud    = random.choice(["few at 3000", "scattered at 2500", "clear"])
        temp     = random.randint(10, 28)
        dew      = temp - random.randint(3, 10)
        qnh      = random.randint(1005, 1025)

        return (
            f"{airport} information {letter}. "
            f"Wind {wind_dir} degrees {wind_kts} knots. "
            f"Visibility {vis_km} kilometres. "
            f"{cloud.capitalize()}. "
            f"Temperature {temp}, dew point {dew}. "
            f"Q N H {self._spell_qnh(qnh)}. "
            f"Runway in use {rwy}. "
            f"Advise on first contact you have information {letter}."
        )

    @staticmethod
    def _spell_qnh(qnh: int) -> str:
        words = {
            "0": "zero", "1": "one", "2": "two", "3": "three",
            "4": "four", "5": "five", "6": "six", "7": "seven",
            "8": "eight", "9": "nine",
        }
        return " ".join(words[d] for d in str(qnh))

    @staticmethod
    def _random_atis_letter() -> str:
        import string
        return random.choice(string.ascii_uppercase[:20])
