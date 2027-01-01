"""From a phone's sound to everyone's captions: connects the voices, the room and the translations."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Protocol

from .chinese import taiwan
from .room import RETRACTED, Person, Room, Segment
from .scheduler import LineTranslator, Load
from .stt.base import PERMANENT, Recognizer
from .translate.base import Translator
from .voice import Voice

log = logging.getLogger(__name__)


class Screens(Protocol):
    """The connected phones and the host page."""

    def segment(self, segment: Segment, lang: str | None) -> None:
        """Show it to everyone who reads it in `lang`; None: to everyone."""

    def people(self) -> None: ...

    def notice(self, person_id: str | None, code: str) -> None:
        """To one person, or to all."""

    def status(self) -> None: ...


class Pipeline:
    def __init__(self, room: Room, recognizer: Recognizer, translator: Translator, screens: Screens, *, max_open_mics: int = 6,
                 timing: Callable[..., None] = lambda **event: None) -> None:
        self.room, self.recognizer, self.translator, self.screens = room, recognizer, translator, screens
        self.max_open_mics, self.timing = max_open_mics, timing
        self.voices: dict[str, Voice] = {}
        self.lines: dict[str, dict[str, LineTranslator]] = {}  # segment -> language -> its translator
        self.load = Load()
        self.problems: dict[str, str | None] = {"stt": None, "translator": None}
        self._closing: set[asyncio.Task] = set()

    # People

    def set_mute(self, person: Person, muted: bool) -> str | None:
        """Returns why it was refused, or None."""
        if not muted and person.muted:
            if self.room.open_mics() >= self.max_open_mics:
                return "mic_limit"
            person.muted = False
            self._open(person)
        elif muted and not person.muted:
            person.muted = True
            self._quiet(person)
        return None

    def set_lang(self, person: Person, lang: str) -> None:
        if lang == person.lang:
            return
        if voice := self.voices.get(person.id):
            voice.set_lang(lang)
        self.room.set_lang(person.id, lang)

    def connected(self, person: Person) -> None:
        if not person.muted:
            if self.room.open_mics() > self.max_open_mics:
                person.muted = True
                self.screens.notice(person.id, "mic_limit")
            else:
                self._open(person)

    def disconnected(self, person: Person) -> None:
        self._quiet(person)

    def gone(self, person_id: str) -> None:
        if voice := self.voices.pop(person_id, None):
            task = asyncio.create_task(voice.finish())
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    def audio(self, person: Person, pcm: bytes) -> None:
        """The phone isn't trusted about mute: sound from a muted person goes no further than here."""
        if not person.muted and (voice := self.voices.get(person.id)):
            voice.audio(pcm)

    def _open(self, person: Person) -> None:
        if person.id not in self.voices and self.problems["stt"] not in PERMANENT:
            self.voices[person.id] = Voice(
                self.recognizer, person.lang, lambda: self._start(person), self._heard, lambda kind: self._report("stt", kind),
                lambda segment, quiet: self.timing(what="ended", segment=segment.id, quiet=quiet),
            )

    def _quiet(self, person: Person) -> None:
        if voice := self.voices.get(person.id):
            voice.pause()
            if not self.recognizer.needs_audio:
                self.gone(person.id)

    # Segments

    def _start(self, person: Person) -> Segment:
        segment = self.room.start(person.id, time.monotonic())
        self.timing(what="start", segment=segment.id, lang=segment.lang)
        return segment

    def _heard(self, segment: Segment, text: str, final: bool) -> None:
        now, text = time.monotonic(), taiwan(text.strip(), segment.lang)
        changed = self.room.commit(segment, text, now) if final else self.room.revise(segment, text)
        if not changed:
            return
        self.timing(what=segment.state if final else "text", segment=segment.id, rev=segment.rev, length=len(text))
        self.screens.segment(segment, None if segment.state == RETRACTED else segment.lang)
        lines = self.lines.setdefault(segment.id, {})
        if segment.state == RETRACTED:
            for line in lines.values():
                line.stop()
        else:
            for lang in self.room.targets(segment, now):
                if lang not in lines:
                    lines[lang] = self._line(segment, lang)
                lines[lang].update(segment.rev, text, final)
        if final:  # from here on, the running translators only have to finish
            self.lines.pop(segment.id)
            for line in lines.values():
                self._closing.add(line.task)
                line.task.add_done_callback(self._closing.discard)
            for lang in lines.keys() - self.room.targets(segment, now):
                lines[lang].stop()

    def _line(self, segment: Segment, lang: str) -> LineTranslator:
        first = True

        def show(source_rev: int, text: str, final: bool, failed: bool) -> None:
            nonlocal first
            if self.room.translate(segment, lang, source_rev, text, final=final, failed=failed):
                if first or final:
                    self.timing(what="translated" if final else "first_word", segment=segment.id, lang=lang, failed=failed)
                first = False
                self.screens.segment(segment, lang)

        context = [(s.speaker["id"], s.text) for s in self.room.context(segment)]
        return LineTranslator(self.translator, segment.lang, lang, context, show, self.load,
                              lambda kind: self._report("translator", kind))

    def _report(self, part: str, kind: str | None) -> None:
        if self.problems[part] == kind:
            return
        self.problems[part] = kind
        self.screens.status()
        if part == "stt":
            self.screens.notice(None, "stt_down" if kind else "stt_up")

    async def close(self) -> None:
        for lines in self.lines.values():
            for line in lines.values():
                line.stop()
        for voice in list(self.voices.values()):
            await voice.close()
        self.voices.clear()
        for task in list(self._closing):
            task.cancel()
        await asyncio.gather(*self._closing, return_exceptions=True)
        await self.translator.close()


