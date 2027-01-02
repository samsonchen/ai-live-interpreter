"""ElevenLabs Scribe v3 Live (docs/design.md §7.3). Our own program decides when a sentence ends."""

from __future__ import annotations

import base64
import json
import logging
import ssl
from collections.abc import AsyncIterator
from urllib.parse import urlencode

import certifi
import websockets

from ..languages import LANGUAGES
from .base import BUSY, KEY_REFUSED, QUOTA, UNAVAILABLE, Heard, SttError
from .endpoint import RATE

log = logging.getLogger(__name__)

URL = "wss://api.elevenlabs.io/v1/speech-to-text/realtime"
MODEL = "scribe_v3_live"

ERRORS = {
    "auth_error": KEY_REFUSED,
    "unaccepted_terms": KEY_REFUSED,
    "quota_exceeded": QUOTA,
    "rate_limited": BUSY,
    "queue_overflow": BUSY,
    "resource_exhausted": BUSY,
    "commit_throttled": BUSY,
}
# Not problems: the connection is simply opened again when there is more to hear.
HARMLESS = {"insufficient_audio_activity", "session_time_limit_exceeded"}
STATUS = {401: KEY_REFUSED, 403: KEY_REFUSED, 402: QUOTA, 429: BUSY}


class ElevenLabsStream:
    def __init__(self, ws: websockets.ClientConnection) -> None:
        self.ws = ws

    async def _send(self, pcm: bytes, commit: bool) -> None:
        try:
            await self.ws.send(json.dumps({"message_type": "input_audio_chunk", "audio_base_64": base64.b64encode(pcm).decode(),
                                           "commit": commit, "sample_rate": RATE}))
        except websockets.ConnectionClosed:
            pass  # events() says why

    async def feed(self, pcm: bytes) -> None:
        await self._send(pcm, False)

    async def commit(self) -> None:
        await self._send(b"", True)

    async def events(self) -> AsyncIterator[Heard]:
        try:
            async for raw in self.ws:
                event = json.loads(raw)
                kind = event.get("message_type", "")
                if kind == "partial_transcript":
                    if event["text"].strip():
                        yield Heard(event["text"], False)
                elif kind == "committed_transcript":
                    yield Heard(event["text"], True)
                elif kind in HARMLESS:
                    return
                elif "error" in event:
                    log.warning("elevenlabs: %s", kind if kind.replace("_", "").isalpha() else "error")
                    raise SttError(ERRORS.get(kind, UNAVAILABLE))
        except websockets.ConnectionClosedError:
            raise SttError(UNAVAILABLE) from None

    async def close(self) -> None:
        await self.ws.close()


class ElevenLabs:
    label = "ElevenLabs"
    needs_audio = True

    def __init__(self, key: str, url: str = URL) -> None:
        self._key, self._url = key, url
        self._ssl = ssl.create_default_context(cafile=certifi.where()) if url.startswith("wss:") else None

    async def open(self, lang: str) -> ElevenLabsStream:
        query = urlencode({"model_id": MODEL, "audio_format": f"pcm_{RATE}", "commit_strategy": "manual", "language_code": LANGUAGES[lang].stt})
        ws = None
        try:
            ws = await websockets.connect(f"{self._url}?{query}", additional_headers={"xi-api-key": self._key}, ssl=self._ssl, close_timeout=2)
            first = json.loads(await ws.recv())
        except websockets.InvalidStatus as error:
            raise SttError(STATUS.get(error.response.status_code, UNAVAILABLE)) from None
        except (OSError, TimeoutError, ValueError, websockets.WebSocketException) as error:
            log.warning("elevenlabs: %s", type(error).__name__)
            raise SttError(UNAVAILABLE) from None
        except BaseException:
            if ws:
                ws.transport.abort()
            raise
        if first.get("message_type") != "session_started":
            await ws.close()
            raise SttError(ERRORS.get(first.get("message_type"), UNAVAILABLE))
        return ElevenLabsStream(ws)

    async def check(self) -> None:
        """Opens the service and sends no sound, so it costs nothing."""
        await (await self.open("en")).close()
