from __future__ import annotations
import asyncio
import logging
from collections import deque
from datetime import datetime

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from linuxatc.core.state import FlightState, FlightPhase

logger = logging.getLogger(__name__)

_PHASE_COLORS = {
    FlightPhase.UNKNOWN:   "dim",
    FlightPhase.PARKED:    "white",
    FlightPhase.STARTUP:   "yellow",
    FlightPhase.TAXI_OUT:  "cyan",
    FlightPhase.LINEUP:    "bright_cyan",
    FlightPhase.TAKEOFF:   "bright_yellow",
    FlightPhase.DEPARTURE: "bright_green",
    FlightPhase.ENROUTE:   "green",
    FlightPhase.DESCENT:   "blue",
    FlightPhase.APPROACH:  "bright_blue",
    FlightPhase.LANDING:   "magenta",
    FlightPhase.TAXI_IN:   "cyan",
    FlightPhase.SHUTDOWN:  "dim",
}


class Dashboard:
    def __init__(self, state: FlightState, max_log: int = 20) -> None:
        self.state = state
        self._log: deque = deque(maxlen=max_log)
        self._console = Console()
        self._running = False

    def add_log(self, speaker: str, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self._log.append((ts, speaker, text))

    async def start(self) -> None:
        self._running = True
        with Live(
            self._render(),
            console=self._console,
            refresh_per_second=4,
            screen=False,
        ) as live:
            while self._running:
                live.update(self._render())
                await asyncio.sleep(0.25)

    def stop(self) -> None:
        self._running = False

    def _render(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(self._status_panel(), size=10),
            Layout(self._log_panel()),
        )
        return layout

    def _status_panel(self) -> Panel:
        s = self.state
        a = s.aircraft
        phase_color = _PHASE_COLORS.get(s.phase, "white")

        table = Table.grid(expand=True, padding=(0, 2))
        table.add_column(style="dim", width=18)
        table.add_column(width=22)
        table.add_column(style="dim", width=18)
        table.add_column(width=22)

        table.add_row("Phase",   Text(s.phase.name, style=f"bold {phase_color}"),
                      "Runway",  Text(s.assigned_runway or "—", style="bright_white"))
        table.add_row("Alt MSL", f"{a.altitude_msl_ft:,.0f} ft",
                      "Squawk",  Text(s.assigned_squawk or "2000", style="bright_white"))
        table.add_row("Speed",   f"{a.speed_kts:.0f} kts",
                      "Engines", Text("ON" if a.engines_running else "OFF",
                                      style="green" if a.engines_running else "dim"))
        table.add_row("VS",      f"{a.vs_fpm:+.0f} fpm",
                      "Ground",  Text("YES" if a.on_ground else "NO"))

        return Panel(table, title="[bold]LinuxATC — Flight Status[/bold]", border_style="blue")

    def _log_panel(self) -> Panel:
        table = Table(show_header=True, header_style="bold dim", expand=True, box=None)
        table.add_column("Time",    style="dim", width=10)
        table.add_column("Speaker", width=12)
        table.add_column("Message")

        for ts, speaker, text in self._log:
            color = {"ATC": "bright_green", "PILOT": "bright_cyan", "SYS": "dim yellow"}.get(speaker, "white")
            table.add_row(ts, Text(speaker, style=color), text)

        return Panel(table, title="Communications Log", border_style="dim")
