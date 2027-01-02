"""EXPERIMENT: reads finished translations aloud, for each person who asks for it. Needs a local voice server (vLLM-Omni with Qwen3-TTS)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncIterator, Callable

import httpx

from .chinese import _converter
from .echo import Echo
from .config import LocalServer
from .faster import Faster, Half, levels
from .local_server import client

log = logging.getLogger(__name__)
RATE = 24000
VOICES = {  # language -> its name for the model, and the voices, so that two speakers sound different
    "zh-TW": ("Chinese", ("serena", "uncle_fu", "vivian")), "en": ("English", ("ryan", "serena", "aiden")), "ja": ("Japanese", ("ono_anna", "ryan", "serena")),
    "ko": ("Korean", ("sohee", "ryan", "serena")), "es": ("Spanish", ("serena", "ryan", "aiden")), "de": ("German", ("ryan", "serena", "aiden")),
}
# How much faster than the model speaks. Asked to speak fast, it already does a little, most of all in English. Together: about double,
# except where that was too fast to follow.
SPEED = {"en": 1.35, "zh-TW": 1.07, "ja": 1.0, "ko": 1.0, "es": 1.0, "de": 1.25}
OTHER_SPEED = 1.0
SECOND = {"id": 0.9, "vi": 1.04}  # languages of the second server, with their speeds
SPEED |= SECOND
NATURAL = {"ja"}  # not even asked to speak fast
BURST = 1.0  # the phone waits at least this long before it plays: with all three models on one GPU the sound comes in bursts
ON_THE_WAY = 0.15  # from here to the phone's speaker
MICROPHONE_CLOSES = 0.6
AHEAD = 1.0  # start the next sentence when this much is left to play
WAITING = 2  # more than this waiting: leave out the oldest; they can be read


class Voice:
    def __init__(self, first: LocalServer, second: LocalServer) -> None:
        self.http = client(first.url, first.key, 30)
        self.second = client(second.url, second.key, 30) if second.url else None
        self.languages = VOICES.keys() | (SECOND if self.second else {})
        self.pace = 0.6  # seconds to make one second of speech, lately
        self.letters: dict[str, float] = {}  # language -> letters in a second of speech, lately

    def wait(self, text: str, lang: str) -> float:
        """How long to wait with playing, so that the sound doesn't run out before the end."""
        lasts = len(text) / self.letters.get(lang, 5.0 if lang in ("zh-TW", "ja", "ko") else 18.0)
        return min(4.0, max(BURST, lasts * (self.pace - 1 / SPEED.get(lang, OTHER_SPEED)) + 0.5))

    def learn(self, text: str, lang: str, took: float, lasted: float) -> None:
        if lasted > 1:
            self.pace += (took / lasted - self.pace) * 0.3
            self.letters[lang] = len(text) / lasted

    async def say(self, text: str, lang: str, who: int) -> AsyncIterator[bytes]:
        if lang in SECOND:  # 48 kHz, one voice for everybody
            half = Half()
            async for pcm in self._stream(self.second, {"input": text, "response_format": "pcm", "stream": True, "stream_format": "audio"}):
                yield half.feed(pcm)
            return
        name, voices = VOICES[lang]
        if lang == "zh-TW":
            text = _converter("tw2s").convert(text)  # the model misreads many Traditional characters; nobody sees this text
        body = {"input": text, "voice": voices[who % len(voices)], "language": name, "response_format": "pcm", "stream": True, "stream_format": "audio", "initial_codec_chunk_frames": 12}
        if lang not in NATURAL:
            body["instructions"] = "Speak very fast."
        async for pcm in self._stream(self.http, body):
            yield pcm

    async def _stream(self, http: httpx.AsyncClient, body: dict) -> AsyncIterator[bytes]:
        async with http.stream("POST", "audio/speech", json=body) as answer:
            answer.raise_for_status()
            rest = b""
            async for data in answer.aiter_bytes():
                data = rest + data
                even = len(data) // 2 * 2
                rest = data[even:]
                if even:
                    yield data[:even]

    async def close(self) -> None:
        await self.http.aclose()
        if self.second:
            await self.second.aclose()


class Reader:
    """One person's voice: one sentence after the other, never far behind the conversation."""

    def __init__(self, voice: Voice, send: Callable[[dict | bytes], None], echo: Echo, whole: bool = False) -> None:
        self.voice, self.send, self.echo = voice, send, echo
        self.whole = whole  # send finished sentences only, for a phone that plays them like music files
        self.waiting: deque[tuple[str, str, str, int, float]] = deque()
        self.said: set[str] = set()
        self.until = 0.0  # when the phone will have played everything
        self.more = asyncio.Event()
        self.task = asyncio.create_task(self.run())

    def add(self, id_: str, text: str, lang: str, who: int) -> None:
        if id_ in self.said:
            return
        self.said.add(id_)
        self.waiting.append((id_, text, lang, who, time.monotonic()))
        while len(self.waiting) > WAITING:
            self.waiting.popleft()
            log.info("voice: one sentence left out, too far behind")
        self.more.set()

    def drop(self, id_: str) -> None:
        self.waiting = deque(w for w in self.waiting if w[0] != id_)

    async def run(self) -> None:
        while True:
            await self.more.wait()
            await asyncio.sleep(max(0.0, self.until - time.monotonic() - AHEAD))
            if not self.waiting:
                self.more.clear()
                continue
            _, text, lang, who, since = self.waiting.popleft()
            try:
                await self._say(text, lang, who, since)
            except httpx.HTTPError as error:
                log.warning("voice: %s", type(error).__name__)

    async def _say(self, text: str, lang: str, who: int, since: float) -> None:
        asked, first, lasted, played = time.monotonic(), 0.0, 0.0, None
        faster, rest, late = Faster(SPEED.get(lang, OTHER_SPEED)), b"", 0.0

        def out(pcm: bytes) -> None:
            nonlocal first, played, rest, late
            if not pcm:
                return
            now = time.monotonic()
            if not first:
                first, wait = now, self.voice.wait(text, lang)
                self.until = max(now + wait, self.until)
                self.send({"type": "voice", "wait": round(wait, 2)})
                played = self.echo.plays(text, self.until + ON_THE_WAY)
            if now > self.until:  # it ran out: the phone is silent until this arrives
                late += now - self.until
                self.until = now
                played.end = now + ON_THE_WAY
            self.until += len(pcm) / 2 / RATE
            rest += pcm
            whole = len(rest) // 960 * 960
            self.echo.sound(played, levels(rest[:whole]))
            rest = rest[whole:]
            self.send(b"\x02\x00\x00\x00" + pcm)

        pieces = []
        async for pcm in self.voice.say(text, lang, who):
            lasted += len(pcm) / 2 / RATE
            pieces.append(faster.feed(pcm))
            if not self.whole:
                out(pieces.pop())
        pieces.append(faster.feed(b"", last=True))
        if self.whole:
            pcm = b"".join(pieces)
            start = max(time.monotonic() + MICROPHONE_CLOSES, self.until)
            played = self.echo.plays(text, start + ON_THE_WAY)
            self.echo.sound(played, levels(pcm))
            self.until = start + len(pcm) / 2 / RATE
            self.send(b"\x02\x00\x00\x00" + pcm)
        else:
            out(pieces.pop())
        self.voice.learn(text, lang, time.monotonic() - asked, lasted)
        if played:
            log.info("voice: waited %.2f s in line, heard after %.2f s, made %.1f s of speech in %.1f s, plays %.1f s, stopped for %.2f s",
                     asked - since, played.start - asked, lasted, time.monotonic() - asked, played.end - played.start, late)

    def stop(self) -> None:
        self.task.cancel()
