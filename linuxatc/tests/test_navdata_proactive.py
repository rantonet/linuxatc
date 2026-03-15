import asyncio
import pytest

from linuxatc.core.state import FlightState, FlightPhase, AircraftData
from linuxatc.core.navdata import NavData, Runway
from linuxatc.core.proactive import ProactiveATC


def test_builtin_airports_loaded():
    nd = NavData()
    nd.load()
    assert nd.get_airport("LIRF") is not None
    assert nd.get_airport("EDDF") is not None


def test_builtin_runways():
    nd = NavData()
    nd.load()
    lirf = nd.get_airport("LIRF")
    assert lirf is not None
    assert len(lirf.runways) >= 2


def test_runway_by_id():
    nd = NavData()
    nd.load()
    lirf = nd.get_airport("LIRF")
    rwy = lirf.runway_by_id("16L")
    assert rwy is not None
    assert rwy.heading == 162
    assert rwy.ils_available is True


def test_best_runway_selection():
    nd = NavData()
    nd.load()
    lirf = nd.get_airport("LIRF")
    best = lirf.best_runway(330)
    assert best is not None
    assert best.id.startswith("34")


def test_runway_reciprocal():
    rwy = Runway("16L", 162, 3900)
    assert rwy.reciprocal == "34R"
    rwy2 = Runway("09R", 91, 3000)
    assert rwy2.reciprocal == "27L"


def test_unknown_airport_returns_none():
    nd = NavData()
    nd.load()
    assert nd.get_airport("ZZZZ") is None


@pytest.mark.asyncio
async def test_atis_on_startup():
    state = FlightState()
    state.phase = FlightPhase.PARKED
    transmitted = []

    async def capture(text, log):
        transmitted.append((text, log))

    ProactiveATC(state, capture)
    await state.update(AircraftData(engines_running=True, on_ground=True, speed_kts=0))
    await asyncio.sleep(2.5)
    assert any("information" in t.lower() for t, _ in transmitted)


@pytest.mark.asyncio
async def test_departure_handoff():
    state = FlightState()
    state.phase = FlightPhase.TAKEOFF
    transmitted = []

    async def capture(text, log):
        transmitted.append((text, log))

    ProactiveATC(state, capture)
    data = AircraftData(
        engines_running=True, on_ground=False,
        speed_kts=200, altitude_agl_ft=1200, vs_fpm=1800,
    )
    await state.update(data)
    await asyncio.sleep(2.0)
    assert any("departure" in t.lower() or "contact" in t.lower() for t, _ in transmitted)
