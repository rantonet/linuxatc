from __future__ import annotations
import asyncio
import logging
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("linuxatc.main")

from linuxatc.config.settings import settings
from linuxatc.core.state import FlightState, FlightPhase
from linuxatc.core.rules import RulesEngine, PilotIntent
from linuxatc.core.nlu import NLUModule
from linuxatc.core.proactive import ProactiveATC
from linuxatc.core.navdata import nav_data
from linuxatc.audio.stt import STTModule
from linuxatc.audio.tts import TTSModule, MockTTS
from linuxatc.bridge.xplane import XPlaneBridge, SimulatedBridge
from linuxatc.bridge.ws_server import ATCWebSocketServer
from linuxatc.ui.dashboard import Dashboard


class LinuxATC:
    def __init__(self, simulated: bool = False) -> None:
        self.simulated = simulated
        self.state = FlightState()
        self.rules   = RulesEngine(self.state)
        self.nlu     = NLUModule()
        self.tts     = self._init_tts()
        self.stt     = self._init_stt()
        self.bridge  = self._init_bridge(simulated)
        self.dashboard = Dashboard(self.state)
        self._airport_detected = False

        # Collega TTS → WebSocket broadcast
        if hasattr(self.tts, 'on_audio_ready'):
            self.tts.on_audio_ready = self._on_tts_audio

        # WebSocket server
        self.ws_server = ATCWebSocketServer(
            host=getattr(settings, 'ws_host', '0.0.0.0'),
            port=getattr(settings, 'ws_port', 8765),
            on_audio_received=self._on_ws_audio,
        )

        # NavData — carica aeroporto da .env come default
        nav_data.load()
        airport = nav_data.get_airport(settings.airport_icao)
        if airport and airport.runways:
            self.state.assigned_runway = airport.runways[0].id
            logger.info("NavData: %s — default runway %s",
                        settings.airport_icao, self.state.assigned_runway)

        # ProactiveATC
        self.proactive = ProactiveATC(
            state=self.state,
            on_transmit=self._on_atc_transmit,
        )

        self.state.on_phase_change(self._on_phase_change)

    # -------------------------------------------------------------------------
    # Inizializzazione moduli
    # -------------------------------------------------------------------------

    def _init_tts(self) -> TTSModule | MockTTS:
        piper = Path(settings.piper_bin)
        if piper.exists():
            return TTSModule(
                piper_bin=str(piper),
                model=settings.piper_model,
                speed=settings.piper_speed,
            )
        logger.warning("Piper not found — using MockTTS")
        return MockTTS()

    def _init_stt(self) -> STTModule:
        return STTModule(
            model_size=settings.whisper_model,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
            sample_rate=settings.mic_sample_rate,
            silence_threshold=settings.mic_silence_threshold,
            silence_duration=settings.mic_silence_duration,
            language=settings.whisper_language,
            on_transcription=self._on_pilot_speech,
        )

    def _init_bridge(self, simulated: bool) -> XPlaneBridge | SimulatedBridge:
        if simulated:
            return SimulatedBridge(on_update=self._on_xplane_data)
        return XPlaneBridge(
            host=settings.xplane_host,
            port=settings.xplane_port,
            on_update=self._on_xplane_data,
        )

    # -------------------------------------------------------------------------
    # Callbacks
    # -------------------------------------------------------------------------

    async def _on_xplane_data(self, data) -> None:
        await self.state.update(data)
        # Rilevamento automatico aeroporto dal GPS
        if not self._airport_detected and data.latitude != 0.0 and data.longitude != 0.0:
            airport = nav_data.nearest_airport(data.latitude, data.longitude)
            if airport:
                self._airport_detected = True
                settings.airport_icao = airport.icao
                settings.atc_callsign = f"{airport.icao} Ground"
                if airport.runways:
                    self.state.assigned_runway = airport.runways[0].id
                self.dashboard.add_log("SYS", f"Aeroporto rilevato: {airport.icao} — {airport.name}")
                logger.info("Auto-detected airport: %s", airport.icao)
                await self.ws_server.broadcast_event("airport_detected", {
                    "icao": airport.icao,
                    "name": airport.name,
                    "runway": self.state.assigned_runway,
                })

    async def _on_pilot_speech(self, text: str) -> None:
        logger.info("Pilot: %s", text)
        self.dashboard.add_log("PILOT", text)
        intent, extras = await self.nlu.parse(text)
        logger.info("Intent: %s %s", intent.name, extras)
        response = self.rules.respond(intent, extras)
        if response is None:
            self.dashboard.add_log("SYS", f"No response for {intent.name} in {self.state.phase.name}")
            return
        if response.text:
            self.dashboard.add_log("ATC", response.text)
            await self.tts.speak(response.text)
            await self.ws_server.broadcast_event("atc_log", {"text": response.text})

    async def _on_ws_audio(self, audio_np) -> None:
        await self.stt.transcribe_array(audio_np)

    async def _on_tts_audio(self, raw_pcm: bytes, sample_rate: int) -> None:
        await self.ws_server.broadcast_wav(raw_pcm, sample_rate)

    async def _on_atc_transmit(self, text: str, log: str) -> None:
        if text:
            self.dashboard.add_log("ATC", text)
            await self.tts.speak(text)
            await self.ws_server.broadcast_event("atc_log", {"text": text})
        if log:
            logger.info("Proactive ATC: %s", log)

    async def _on_phase_change(self, old: FlightPhase, new: FlightPhase) -> None:
        self.dashboard.add_log("SYS", f"Phase: {old.name} → {new.name}")
        await self.ws_server.broadcast_event("phase_change", {
            "old": old.name, "new": new.name
        })

    # -------------------------------------------------------------------------
    # Keyboard loop
    # -------------------------------------------------------------------------

    async def _keyboard_loop(self) -> None:
        loop = asyncio.get_event_loop()
        while True:
            try:
                line = await loop.run_in_executor(None, input, "> ")
                line = line.strip()
                if not line:
                    continue
                if line == "/quit":
                    break
                if line == "/phase":
                    print(f"  Phase: {self.state.phase.name}")
                    continue
                if line == "/airport":
                    print(f"  Airport: {settings.airport_icao}")
                    continue
                await self.stt.inject_text(line)
            except (EOFError, KeyboardInterrupt):
                break

    # -------------------------------------------------------------------------
    # Run
    # -------------------------------------------------------------------------

    async def run(self) -> None:
        logger.info("Starting LinuxATC — airport: %s, callsign: %s",
                    settings.airport_icao, settings.aircraft_callsign)
        self.dashboard.add_log("SYS", f"LinuxATC started — {settings.airport_icao} / {settings.aircraft_callsign}")

        tasks = [
            asyncio.create_task(self.bridge.start(), name="bridge"),
            asyncio.create_task(self.ws_server.start(), name="ws_server"),
            asyncio.create_task(self.dashboard.start(), name="dashboard"),
            asyncio.create_task(self._keyboard_loop(), name="keyboard"),
        ]
        try:
            tasks.append(asyncio.create_task(self.stt.start(), name="stt"))
        except Exception as e:
            logger.warning("STT not started: %s", e)

        try:
            await asyncio.gather(*tasks)
        except (asyncio.CancelledError, KeyboardInterrupt):
            pass
        finally:
            self._cleanup()

    def _cleanup(self) -> None:
        self.bridge.stop()
        self.ws_server.stop()
        self.dashboard.stop()
        self.stt.stop()
        logger.info("LinuxATC stopped.")


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="LinuxATC — ATC assistant for X-Plane 12")
    parser.add_argument("--sim", action="store_true", help="Simulated X-Plane data")
    parser.add_argument("--debug", action="store_true", help="Debug logging")
    args = parser.parse_args()
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)
    app = LinuxATC(simulated=args.sim)
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
