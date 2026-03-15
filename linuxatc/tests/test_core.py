import asyncio
import pytest

from linuxatc.core.state import FlightState, FlightPhase, AircraftData
from linuxatc.core.rules import RulesEngine, PilotIntent
from linuxatc.core.nlu import NLUModule


@pytest.mark.asyncio
async def test_phase_startup():
    state = FlightState()
    await state.update(AircraftData(engines_running=True, on_ground=True, speed_kts=0))
    assert state.phase == FlightPhase.STARTUP


@pytest.mark.asyncio
async def test_phase_taxi():
    state = FlightState()
    state.phase = FlightPhase.STARTUP
    await state.update(AircraftData(engines_running=True, on_ground=True, speed_kts=15))
    assert state.phase == FlightPhase.TAXI_OUT


@pytest.mark.asyncio
async def test_phase_change_callback():
    state = FlightState()
    transitions = []
    async def on_change(old, new):
        transitions.append((old, new))
    state.on_phase_change(on_change)
    await state.update(AircraftData(engines_running=True, on_ground=True, speed_kts=0))
    assert len(transitions) == 1
    assert transitions[0][1] == FlightPhase.STARTUP


def test_taxi_clearance():
    state = FlightState()
    state.phase = FlightPhase.PARKED
    engine = RulesEngine(state)
    resp = engine.respond(PilotIntent.REQUEST_TAXI)
    assert resp is not None
    assert "taxi" in resp.text.lower()
    assert state.taxi_clearance_issued is True


def test_no_duplicate_taxi():
    state = FlightState()
    state.phase = FlightPhase.PARKED
    engine = RulesEngine(state)
    engine.respond(PilotIntent.REQUEST_TAXI)
    resp2 = engine.respond(PilotIntent.REQUEST_TAXI)
    assert "already issued" in resp2.text.lower()


def test_full_taxi_departure_sequence():
    state = FlightState()
    state.phase = FlightPhase.PARKED
    engine = RulesEngine(state)
    r1 = engine.respond(PilotIntent.REQUEST_TAXI)
    assert r1 is not None
    assert state.taxi_clearance_issued
    state.phase = FlightPhase.TAXI_OUT
    r2 = engine.respond(PilotIntent.READY_FOR_DEPARTURE)
    assert r2 is not None
    assert "line up" in r2.text.lower()
    state.phase = FlightPhase.LINEUP
    r3 = engine.respond(PilotIntent.LINEUP_ACKNOWLEDGED)
    assert r3 is not None
    assert "cleared for takeoff" in r3.text.lower()
    assert state.takeoff_clearance_issued


def test_runway_spelling():
    state = FlightState()
    engine = RulesEngine(state)
    assert engine._spell_runway("16R") == "1 6 right"
    assert engine._spell_runway("34L") == "3 4 left"


def test_squawk_spelling():
    state = FlightState()
    engine = RulesEngine(state)
    assert engine._spell_squawk("2043") == "two zero four three"


@pytest.mark.asyncio
async def test_nlu_taxi():
    nlu = NLUModule()
    intent, _ = await nlu.parse("Fiumicino Ground, ITY101 request taxi")
    assert intent == PilotIntent.REQUEST_TAXI


@pytest.mark.asyncio
async def test_nlu_say_again():
    nlu = NLUModule()
    intent, _ = await nlu.parse("Say again please")
    assert intent == PilotIntent.REQUEST_AGAIN


@pytest.mark.asyncio
async def test_nlu_unknown():
    nlu = NLUModule()
    from linuxatc.config import settings as s
    original = s.settings.ollama_enabled
    s.settings.ollama_enabled = False
    intent, _ = await nlu.parse("asdkjfhaksdjfh nonsense")
    assert intent == PilotIntent.UNKNOWN
    s.settings.ollama_enabled = original
