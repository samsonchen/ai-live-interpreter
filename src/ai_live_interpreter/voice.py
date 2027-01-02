"""One phone's microphone: sends each sentence to the recognizer and puts the answers into the room.

A sentence keeps its audio until its final text has arrived. So nothing is lost when the connection to the recognizer opens
late or breaks: it is opened again and the audio is sent once more.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from .room import Segment
from .stt.base import PERMANENT, UNAVAILABLE, Heard, Recognizer, SttError, Stream
from .stt.endpoint import Endpointer, Found

log = logging.getLogger(__name__)

CLOSE_IDLE_AFTER = 12.0  # seconds without speech; ElevenLabs itself closes after 15
OPEN_TIMEOUT = 10.0
FINAL_TIMEOUT = 6.0  # from the end of a sentence to its final text
WAITS = (0.3, 1, 2, 4, 8)
NO_NEW_WORDS = 3.5  # seconds without new words that end a sentence, if noise keeps it open. In real sessions, up to 2.9 s
# passed between words of the same sentence.
PIECE = 32000  # at most 1 s of audio in one message
MAX_WAITING = 4  # sentences without a final text; more means that the recognizer is not keeping up


@dataclass(eq=False)
class Sentence:
    segment: Segment
    lang: str
    audio: bytearray = field(default_factory=bytearray)
    sent: int = 0
    ended: bool = False
    committed: bool = False
    deadline: float | None = None
    words: str = ""  # letters and digits recognized so far
    words_at: float = 0.0


class Voice:
    """Calls `start()` for a new sentence, which returns its segment, and `heard(segment, text, final)` for its text.
    `ended(segment, quiet)` tells when the sentence was over, `quiet` seconds after its last sound."""

    def __init__(self, recognizer: Recognizer, lang: str, start: Callable[[], Segment],
                 heard: Callable[[Segment, str, bool], None], report: Callable[[str | None], None],
                 ended: Callable[[Segment, float], None] = lambda segment, quiet: None) -> None:
        self.recognizer, self.lang = recognizer, lang
        self._start, self._heard, self._report, self._ended = start, heard, report, ended
        self._endpoint = Endpointer()
        self._waiting: deque[Sentence] = deque()
        self._wake = asyncio.Event()
        self._stream: Stream | None = None
        self._stream_lang = ""
        self._listener: asyncio.Task | None = None
        self._failures = 0
        self._task = asyncio.create_task(self._run() if recognizer.needs_audio else self._play())

    # From the phone

    def audio(self, pcm: bytes) -> None:
        pieces = self._endpoint.feed(pcm)
        if not self.recognizer.needs_audio:
            return  # only `levels` is wanted: the script's sentences don't come from the sound
        for found in pieces:
            if found.started:
                while len(self._waiting) >= MAX_WAITING:
                    self._give_up(self._waiting[0])
                self._waiting.append(Sentence(self._start(), self.lang))
            self._add(found)
        last = self._waiting[-1] if self._waiting else None
        if last and last.words and not last.ended and asyncio.get_running_loop().time() - last.words_at > NO_NEW_WORDS:
            self.pause()

    @property
    def levels(self) -> list[float]:
        """How loud each 20 ms of the last `audio()` were, in dB."""
        return self._endpoint.heard

    def pause(self) -> None:
        """Mute, or the phone is gone: finish the current sentence."""
        if found := self._endpoint.stop():
            self._add(found)

    def set_lang(self, lang: str) -> None:
        """Call this before the room learns about it, so that the current sentence ends under the old language."""
        self.pause()
        self.lang = lang
        if not self.recognizer.needs_audio:
            self._task.cancel()
            self._task = asyncio.create_task(self._play())

    def _add(self, found: Found) -> None:
        sentence = self._waiting[-1] if self._waiting else None
        if sentence is None or sentence.ended:
            return  # it was given up while the person was still speaking
        sentence.audio += found.audio
        if found.ended:
            sentence.ended = True
            sentence.segment.level = found.level
            self._ended(sentence.segment, found.quiet)
            sentence.deadline = asyncio.get_running_loop().time() + FINAL_TIMEOUT
        self._wake.set()

    async def finish(self) -> None:
        """Stop, after giving the last sentence a moment to arrive."""
        self.pause()
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(FINAL_TIMEOUT):
                while self._waiting and not self._task.done():
                    await asyncio.sleep(0.05)
        await self.close()

    async def close(self) -> None:
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)
        await self._drop_stream()
        while self._waiting:
            self._give_up(self._waiting[0])

    # To and from the recognizer

    def _give_up(self, sentence: Sentence) -> None:
        """No final text will come: keep what was heard so far."""
        self._waiting.remove(sentence)
        self._heard(sentence.segment, sentence.segment.text, True)

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            if not self._waiting:
                try:
                    await asyncio.wait_for(self._wake.wait(), CLOSE_IDLE_AFTER if self._stream else None)
                except TimeoutError:
                    await self._drop_stream()
                    continue
            self._wake.clear()
            try:
                await self._send()
            except SttError as error:
                await self._failed(error.kind)
                if error.kind in PERMANENT:
                    return
                continue
            if not self._waiting:
                continue
            deadline = self._waiting[0].deadline  # None while the person is still speaking
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), deadline and max(0, deadline - loop.time()))
            if self._waiting and self._waiting[0].deadline and loop.time() >= self._waiting[0].deadline:
                # An answer that comes later would be taken for the next sentence's. Start afresh.
                self._give_up(self._waiting[0])
                await self._drop_stream()

    async def _failed(self, kind: str) -> None:
        if kind in PERMANENT or self._failures:  # one hiccup, repaired at once, is nobody's business
            log.warning("recognition: %s", kind)
            self._report(kind)
        await self._drop_stream()
        if kind in PERMANENT:
            while self._waiting:
                self._give_up(self._waiting[0])
            return
        wait = WAITS[min(self._failures, len(WAITS) - 1)]
        self._failures += 1
        await asyncio.sleep(wait)
        now = asyncio.get_running_loop().time()
        while self._waiting and self._waiting[0].deadline and now >= self._waiting[0].deadline:
            self._give_up(self._waiting[0])
        self._wake.set()

    async def _send(self) -> None:
        if not self._waiting:
            return
        if self._listener and self._listener.done():
            error, unanswered = self._listener.exception(), self._waiting[0].sent > 0
            await self._drop_stream()
            if error or unanswered:
                raise error if isinstance(error, SttError) else SttError(UNAVAILABLE)
        if self._stream and self._stream_lang != self._waiting[0].lang:
            await self._drop_stream()
        if not self._stream:
            try:
                async with asyncio.timeout(OPEN_TIMEOUT):
                    lang = self._waiting[0].lang
                    self._stream, self._stream_lang = await self.recognizer.open(lang), lang
            except TimeoutError:
                raise SttError(UNAVAILABLE) from None
            self._listener = asyncio.create_task(self._listen(self._stream))
        for sentence in list(self._waiting):
            if sentence.lang != self._stream_lang:
                return  # its turn comes when the earlier ones are finished
            while sentence.sent < len(sentence.audio):
                piece = bytes(sentence.audio[sentence.sent : sentence.sent + PIECE])
                sentence.sent += len(piece)
                await self._stream.feed(piece)
            if sentence.ended and not sentence.committed:
                sentence.committed = True
                await self._stream.commit()

    async def _listen(self, stream: Stream) -> None:
        try:
            async for event in stream.events():
                self._failures = 0
                self._report(None)
                self._take(event)
        finally:
            self._wake.set()

    def _take(self, event: Heard) -> None:
        if not self._waiting:
            return
        sentence = self._waiting[0]
        if event.final:
            self._waiting.popleft()
            self._wake.set()
        words = "".join(c for c in event.text.casefold() if c.isalnum())
        if words != sentence.words:
            sentence.words, sentence.words_at = words, asyncio.get_running_loop().time()
        self._heard(sentence.segment, event.text, event.final)

    async def _drop_stream(self) -> None:
        stream, listener = self._stream, self._listener
        self._stream = self._listener = None
        if listener:
            listener.cancel()
            await asyncio.gather(listener, return_exceptions=True)
        if stream:
            with contextlib.suppress(Exception):
                await stream.close()
        for sentence in self._waiting:  # the next stream gets everything again
            sentence.sent, sentence.committed = 0, False

    async def _play(self) -> None:
        """A recognizer without audio decides by itself when somebody speaks."""
        segment = None
        stream = await self.recognizer.open(self.lang)
        try:
            async for event in stream.events():
                segment = segment or self._start()
                self._heard(segment, event.text, event.final)
                if event.final:
                    segment = None
        finally:
            if segment:
                self._heard(segment, segment.text, True)
