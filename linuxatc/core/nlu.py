from __future__ import annotations
import re
import json
import logging
import httpx

from linuxatc.core.rules import PilotIntent
from linuxatc.config.settings import settings

logger = logging.getLogger(__name__)

_PATTERNS: list[tuple[re.Pattern, PilotIntent]] = [
    (re.compile(r"\b(request\s+taxi|taxi\s+request|ready\s+to\s+taxi|pronto\s+taxi)\b", re.I), PilotIntent.REQUEST_TAXI),
    (re.compile(r"\b(ready\s+for\s+departure|ready\s+for\s+takeoff|ready\s+departure)\b", re.I), PilotIntent.READY_FOR_DEPARTURE),
    (re.compile(r"\b(line\s*up\s*and\s*wait|lining\s*up)\b", re.I), PilotIntent.LINEUP_ACKNOWLEDGED),
    (re.compile(r"\b(cleared\s+for\s+take\s*off|cleared\s+take\s*off)\b", re.I), PilotIntent.TAKEOFF_ACKNOWLEDGED),
    (re.compile(r"\b(say\s+again|repeat|come\s+in)\b", re.I), PilotIntent.REQUEST_AGAIN),
    (re.compile(r"\b(qnh|q\.?n\.?h|altimeter)\b", re.I), PilotIntent.REQUEST_QNH),
    (re.compile(r"\bsquawk\b", re.I), PilotIntent.READBACK_SQUAWK),
    (re.compile(r"\b(good\s+(day|morning|afternoon|evening)|with\s+you|checking\s+in|bonjour)\b", re.I), PilotIntent.INITIAL_CONTACT),
    (re.compile(r"\b(position\s+report|reporting|overhead|abeam)\b", re.I), PilotIntent.REPORT_POSITION),
]

_SYSTEM_PROMPT = """You are an aviation phraseology parser. Given a pilot's radio transmission,
return ONLY a JSON object with field "intent" set to one of these exact values:
REQUEST_TAXI, READY_FOR_DEPARTURE, LINEUP_ACKNOWLEDGED, TAKEOFF_ACKNOWLEDGED,
INITIAL_CONTACT, READBACK_SQUAWK, REQUEST_QNH, REPORT_POSITION, REQUEST_AGAIN, UNKNOWN.
Also extract any "squawk" (4-digit code) and "altitude" (number in feet) if present.
Return only valid JSON, no explanation."""


class NLUModule:
    def __init__(self) -> None:
        self._last_response: str = ""

    async def parse(self, text: str) -> tuple[PilotIntent, dict]:
        text = text.strip()
        if not text:
            return PilotIntent.UNKNOWN, {}

        for pattern, intent in _PATTERNS:
            if pattern.search(text):
                logger.debug("Keyword match: %s → %s", text[:60], intent.name)
                return intent, self._extract_extras(text)

        if settings.ollama_enabled:
            return await self._ollama_parse(text)

        return PilotIntent.UNKNOWN, {}

    def _extract_extras(self, text: str) -> dict:
        extras = {}
        sq = re.search(r"\b([0-7]{4})\b", text)
        if sq:
            extras["squawk"] = sq.group(1)
        alt = re.search(r"\b(\d{3,5})\s*(feet|ft|foot)?\b", text, re.I)
        if alt:
            extras["altitude"] = int(alt.group(1))
        return extras

    async def _ollama_parse(self, text: str) -> tuple[PilotIntent, dict]:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    f"{settings.ollama_url}/api/chat",
                    json={
                        "model": settings.ollama_model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": _SYSTEM_PROMPT},
                            {"role": "user", "content": text},
                        ],
                    }
                )
                resp.raise_for_status()
                content = resp.json()["message"]["content"]
                data = json.loads(content)
                intent_str = data.get("intent", "UNKNOWN").upper()
                intent = PilotIntent[intent_str] if intent_str in PilotIntent.__members__ else PilotIntent.UNKNOWN
                extras = {k: v for k, v in data.items() if k != "intent"}
                return intent, extras
        except Exception as e:
            logger.warning("Ollama NLU failed: %s", e)
            return PilotIntent.UNKNOWN, {}
