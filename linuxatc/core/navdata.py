from __future__ import annotations
import csv
import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).parent.parent / "data"


@dataclass
class Runway:
    id: str
    heading: int
    length_m: int
    ils_available: bool = False
    ils_freq: float = 0.0

    @property
    def reciprocal(self) -> str:
        num = int(self.id[:2])
        suffix_map = {"L": "R", "R": "L", "C": "C", "": ""}
        suffix = suffix_map.get(self.id[2:] if len(self.id) > 2 else "", "")
        recip_num = (num + 18) % 36 or 36
        return f"{recip_num:02d}{suffix}"


@dataclass
class Airport:
    icao: str
    name: str
    lat: float
    lon: float
    elevation_ft: int
    runways: list[Runway] = field(default_factory=list)

    def best_runway(self, wind_dir_deg: int) -> Optional[Runway]:
        if not self.runways:
            return None
        def crosswind(rwy: Runway) -> int:
            diff = abs(rwy.heading - wind_dir_deg) % 360
            return min(diff, 360 - diff)
        return min(self.runways, key=crosswind)

    def runway_by_id(self, rwy_id: str) -> Optional[Runway]:
        for r in self.runways:
            if r.id.upper() == rwy_id.upper():
                return r
        return None


class NavData:
    def __init__(self) -> None:
        self._airports: dict[str, Airport] = {}
        self._loaded = False

    def load(self, data_dir: Path = _DATA_DIR) -> None:
        self._load_airports(data_dir / "airports.csv")
        self._load_runways(data_dir / "runways.csv")
        self._loaded = True
        logger.info("NavData: loaded %d airports", len(self._airports))

    def get_airport(self, icao: str) -> Optional[Airport]:
        if not self._loaded:
            self.load()
        return self._airports.get(icao.upper())

    def nearest_airport(self, lat: float, lon: float, max_dist_km: float = 50.0) -> Optional[Airport]:
        """Trova l'aeroporto più vicino alle coordinate date (entro max_dist_km)."""
        if not self._loaded:
            self.load()
        best = None
        best_dist = float("inf")
        for ap in self._airports.values():
            dist = self._haversine(lat, lon, ap.lat, ap.lon)
            if dist < best_dist and dist <= max_dist_km:
                best_dist = dist
                best = ap
        if best:
            logger.info("Nearest airport: %s (%s) — %.1f km", best.icao, best.name, best_dist)
        return best

    @staticmethod
    def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        R = 6371.0
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
        return R * 2 * math.asin(math.sqrt(a))

    def _load_airports(self, path: Path) -> None:
        if not path.exists():
            logger.warning("airports.csv not found at %s — using built-in defaults", path)
            self._load_builtin_airports()
            return
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                ap = Airport(
                    icao=row["icao"].strip().upper(),
                    name=row["name"].strip(),
                    lat=float(row["lat"]),
                    lon=float(row["lon"]),
                    elevation_ft=int(row["elevation_ft"]),
                )
                self._airports[ap.icao] = ap

    def _load_runways(self, path: Path) -> None:
        if not path.exists():
            logger.warning("runways.csv not found — using built-in runway data")
            self._load_builtin_runways()
            return
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                icao = row["airport_icao"].strip().upper()
                if icao not in self._airports:
                    continue
                rwy = Runway(
                    id=row["id"].strip(),
                    heading=int(row["heading"]),
                    length_m=int(row["length_m"]),
                    ils_available=row.get("ils_available", "false").lower() == "true",
                    ils_freq=float(row.get("ils_freq", 0) or 0),
                )
                self._airports[icao].runways.append(rwy)

    def _load_builtin_airports(self) -> None:
        defaults = [
            Airport("LIRF", "Roma Fiumicino", 41.7993, 12.2462, 13),
            Airport("LIMC", "Milano Malpensa", 45.6306, 8.7281, 768),
            Airport("LIPZ", "Venezia Marco Polo", 45.5053, 12.3519, 7),
            Airport("LIRN", "Napoli Capodichino", 40.8860, 14.2908, 294),
            Airport("LICC", "Catania Fontanarossa", 37.4668, 15.0664, 39),
            Airport("LIML", "Milano Linate", 45.4454, 9.2768, 353),
            Airport("LYBE", "Belgrado Nikola Tesla", 44.8184, 20.3091, 335),
            Airport("EDDF", "Francoforte", 50.0264, 8.5432, 364),
            Airport("EGLL", "Londra Heathrow", 51.4775, -0.4614, 83),
            Airport("LFPG", "Parigi Charles de Gaulle", 49.0097, 2.5478, 392),
        ]
        for ap in defaults:
            self._airports[ap.icao] = ap

    def _load_builtin_runways(self) -> None:
        builtin: dict[str, list[Runway]] = {
            "LIRF": [
                Runway("16L", 162, 3900, True, 109.30),
                Runway("34R", 342, 3900, True, 110.10),
                Runway("16R", 162, 3600, True, 111.75),
                Runway("34L", 342, 3600, True, 108.90),
            ],
            "LIMC": [
                Runway("35L", 353, 3920, True, 110.55),
                Runway("17R", 173, 3920, True, 109.90),
                Runway("35R", 353, 3700, True, 111.10),
                Runway("17L", 173, 3700, True, 108.70),
            ],
            "LIPZ": [
                Runway("04R", 41, 3300, True, 110.90),
                Runway("22L", 221, 3300, True, 109.50),
            ],
            "LIML": [
                Runway("35", 354, 2442, True, 109.75),
                Runway("17", 174, 2442, True, 110.50),
            ],
            "EDDF": [
                Runway("07L", 71, 4000, True, 110.30),
                Runway("25R", 251, 4000, True, 111.50),
                Runway("07R", 71, 4000, True, 109.10),
                Runway("25L", 251, 4000, True, 108.30),
            ],
            "EGLL": [
                Runway("09L", 91, 3902, True, 110.30),
                Runway("27R", 271, 3902, True, 109.50),
                Runway("09R", 91, 3658, True, 110.10),
                Runway("27L", 271, 3658, True, 111.10),
            ],
        }
        for icao, runways in builtin.items():
            if icao in self._airports:
                self._airports[icao].runways = runways


nav_data = NavData()
