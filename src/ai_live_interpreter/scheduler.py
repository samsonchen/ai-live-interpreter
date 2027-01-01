"""When to ask for a translation (docs/design.md §7.5).

One `LineTranslator` turns the changing text of one segment into one language:
- Unfinished text: one call at a time, and at most one start every `interval`. A newer text waits, and the newest wins.
- Final text: always translated. It cancels an unfinished call, and is tried again if it fails.
- While many calls are running for the whole room, unfinished text waits; final text never does.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from .chinese import taiwan
from .languages import LANGUAGES
from .translate.base import PERMANENT, UNAVAILABLE, Job, TranslateError, Translator

log = logging.getLogger(__name__)

INTERVAL = 0.6
MAX_UNFINISHED_CALLS = 12
FINAL_TRIES = 3
RETRY_WAIT = 0.4
CALL_TIMEOUT = 12.0


@dataclass
class Load:
    """Calls for unfinished text that are running now, in the whole room."""

    unfinished: int = 0


def long_enough(text: str, lang: str) -> bool:
    """Is there enough to translate? Recognizers often start with one wrong syllable."""
    return len(text.split()) >= 2 if LANGUAGES[lang].spaced else sum(c.isalnum() for c in text) >= 3


class LineTranslator:
    """`show(source_rev, text, final, failed)` is called for everything that should reach the screen."""

    def __init__(self, translator: Translator, source: str, target: str, context: list[tuple[str, str]],
                 show: Callable[[int, str, bool, bool], None], load: Load, report: Callable[[str | None], None],
                 interval: float = INTERVAL) -> None:
        self.translator, self.source, self.target, self.context = translator, source, target, context
        self.show, self.load, self.report, self.interval = show, load, report, interval
        self._newest: tuple[int, str, bool] | None = None  # (revision, text, final), not yet taken
        self._changed = asyncio.Event()
        self._call: asyncio.Task | None = None
        self._calling_final = False
        self._shown = False  # is anything on the screen yet?
        self.task = asyncio.create_task(self._run())

    def update(self, rev: int, text: str, final: bool) -> None:
        if not final and not long_enough(text, self.source):
            return
        self._newest = (rev, text, final)
        self._changed.set()
        if final and self._call and not self._calling_final:
            self._call.cancel()

    def stop(self) -> None:
        self.task.cancel()

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await self._changed.wait()
            self._changed.clear()
            rev, text, final = self._newest
            if not final and self.load.unfinished >= MAX_UNFINISHED_CALLS:
                await self._wait_for_change(self.interval)
                self._changed.set()
                continue
            started = loop.time()
            if final:
                await self._final(rev, text)
                return
            self.load.unfinished += 1
            self._call = asyncio.create_task(self._ask(rev, text, False))
            try:
                await self._call
                self.report(None)
            except TranslateError as error:
                self.report(error.kind)  # the next text tries again
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    self._call.cancel()
                    raise
            finally:
                self.load.unfinished -= 1
                self._call = None
            while (left := started + self.interval - loop.time()) > 0 and not (self._newest[2]):
                await self._wait_for_change(left)
            if self._newest[0] > rev:
                self._changed.set()

    async def _wait_for_change(self, timeout: float) -> None:
        """Until something newer arrives or the time is over."""
        self._changed.clear()
        try:
            await asyncio.wait_for(self._changed.wait(), timeout)
        except TimeoutError:
            pass

    async def _final(self, rev: int, text: str) -> None:
        self._calling_final = True
        for attempt in range(FINAL_TRIES):
            try:
                await self._ask(rev, text, True)
                self.report(None)
                return
            except TranslateError as error:
                self.report(error.kind)
                if error.kind in PERMANENT:
                    break
                if attempt < FINAL_TRIES - 1:
                    await asyncio.sleep(RETRY_WAIT * 2**attempt)
        self.show(rev, "", True, True)

    async def _ask(self, rev: int, text: str, final: bool) -> None:
        """One call. The first translation of a line appears word by word; later ones replace it when complete."""
        said, word_by_word, job = "", not self._shown, Job(text, self.source, self.target, final, self.context)
        try:
            async with asyncio.timeout(CALL_TIMEOUT):
                async for piece in self.translator.translate(job):
                    said += piece
                    if word_by_word and said.strip():
                        self._shown = True
                        self.show(rev, taiwan(said.strip(), self.target), False, False)
        except TranslateError:
            raise
        except Exception as error:  # a timeout, or something the adapter didn't expect
            log.warning("translation: %s", type(error).__name__)
            raise TranslateError(UNAVAILABLE) from None
        if not said.strip():
            raise TranslateError(UNAVAILABLE)
        if final or not word_by_word:  # otherwise the last piece has already shown all of it
            self._shown = True
            self.show(rev, taiwan(said.strip(), self.target), final, False)
