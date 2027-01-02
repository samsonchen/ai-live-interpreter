"""Recognition by a local server with /v1/audio/transcriptions, such as Qwen3-ASR on vLLM (docs/design.md §7.3).

Such a server takes finished sound only. To make it live, we send the sentence so far again and again while the person speaks,
and all of it once more at the end.

Measured with Qwen3-ASR (docs/m0-results.md):
- For noise it invents words such as "Okay." or 嗯, so sound without a voice is never sent.
- Told the phone's language, it sometimes translates into it instead of writing what was said. Then nobody could see that somebody
  else was speaking. So it is told the language only for short unfinished sound, where it guesses badly without.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import re
import wave
from collections import deque
from collections.abc import AsyncIterator

import httpx

from ..languages import LANGUAGES
from ..local_server import client, label
from .base import BUSY, KEY_REFUSED, UNAVAILABLE, Heard, SttError
from .endpoint import RATE
from .voicing import Voicing

log = logging.getLogger(__name__)

EVERY = RATE // 2 * 2  # bytes: ask again after 0.5 s more of sound
TELL_LANGUAGE_UNTIL = 3 * RATE * 2  # bytes: 3 s
TIMEOUT = 10.0
STATUS = {401: KEY_REFUSED, 403: KEY_REFUSED, 429: BUSY}
# What it writes for room noise that sounds a little like a voice. As a whole sentence, these say nothing anyway.
NOTHING_SAID = re.compile(r"(?:[嗯呃啊唔、，。.,!！?？…\s]|\b(?:um+|uh+|u?h?mm+|hm+)\b)+", re.IGNORECASE)
NOT_THIS_SOUND = {400, 413, 422}  # nothing wrong with the server; trying again wouldn't help


def _wav(pcm: bytes) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(pcm)
    return file.getvalue()


class _Sentence:
    def __init__(self) -> None:
        self.audio = bytearray()
        self.voice = Voicing()
        self.asked = 0  # bytes in the newest call
        self.text = ""
        self.last: asyncio.Task[str | None] | None = None  # the call with all of it


class LocalStream:
    def __init__(self, ask, lang: str) -> None:
        self._ask, self._lang = ask, lang
        self._speaking = _Sentence()
        self._over: deque[_Sentence] = deque()  # without a final answer yet
        self._changed = asyncio.Event()

    async def feed(self, pcm: bytes) -> None:
        self._speaking.audio += pcm
        self._speaking.voice.feed(pcm)
        self._changed.set()

    async def commit(self) -> None:
        sentence, self._speaking = self._speaking, _Sentence()
        sentence.last = asyncio.create_task(self._all_of(sentence))  # at once, whatever else is running
        self._over.append(sentence)
        self._changed.set()

    async def _all_of(self, sentence: _Sentence) -> str | None:
        return await self._ask(bytes(sentence.audio), None) if sentence.voice.found else ""

    async def events(self) -> AsyncIterator[Heard]:
        while True:
            self._changed.clear()
            if self._over:
                text = await self._over[0].last
                sentence = self._over.popleft()
                yield Heard(sentence.text if text is None else text, True)
                continue
            sentence = self._speaking
            if len(sentence.audio) - sentence.asked < EVERY or not sentence.voice.found:
                await self._changed.wait()
                continue
            sentence.asked = len(sentence.audio)
            text = await self._unless_over(sentence)
            if text and text != sentence.text:
                sentence.text = text
                yield Heard(text, False)

    async def _unless_over(self, sentence: _Sentence) -> str | None:
        """The text so far; None when the sentence ended in the meantime, because then only the last answer counts."""
        lang = self._lang if len(sentence.audio) < TELL_LANGUAGE_UNTIL else None
        call = asyncio.create_task(self._ask(bytes(sentence.audio), lang))
        try:
            while not call.done() and sentence.last is None:
                self._changed.clear()
                change = asyncio.create_task(self._changed.wait())
                try:
                    await asyncio.wait({call, change}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    change.cancel()
            return await call if call.done() and sentence.last is None else None
        finally:
            await _drop(call)

    async def close(self) -> None:
        for sentence in self._over:
            await _drop(sentence.last)


async def _drop(call: asyncio.Task) -> None:
    call.cancel()
    with contextlib.suppress(asyncio.CancelledError, SttError):
        await call


class LocalRecognizer:
    needs_audio = True

    def __init__(self, url: str, key: str, model: str) -> None:
        self._http, self._model = client(url, key, TIMEOUT), model
        self.label = label(model)

    async def open(self, lang: str) -> LocalStream:
        return LocalStream(self._ask, lang)

    async def check(self) -> None:
        """Half a second of silence: a server for text only would refuse it."""
        try:
            if await self._ask(bytes(RATE), None) is None:
                raise SttError(UNAVAILABLE)
        finally:
            await self._http.aclose()

    async def _ask(self, pcm: bytes, lang: str | None) -> str | None:
        """The text; None if the server can't use this sound."""
        try:
            answer = await self._http.post("audio/transcriptions", files={"file": ("speech.wav", _wav(pcm), "audio/wav")}, data={
                "model": self._model, "temperature": "0", "response_format": "json",
                # A limit, because the model sometimes repeats itself without end.
                "max_completion_tokens": str(50 + 15 * len(pcm) // (RATE * 2)), **({"language": LANGUAGES[lang].stt} if lang else {})})
            if answer.status_code in NOT_THIS_SOUND:
                log.warning("local recognition: HTTP %s", answer.status_code)
                return None
            if answer.status_code != 200:
                log.warning("local recognition: HTTP %s", answer.status_code)
                raise SttError(STATUS.get(answer.status_code, UNAVAILABLE))
            text = str(answer.json()["text"]).strip()
            return "" if NOTHING_SAID.fullmatch(text) else text
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            log.warning("local recognition: %s", type(error).__name__)
            raise SttError(UNAVAILABLE) from None
