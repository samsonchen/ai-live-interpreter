"""From a phone's sound to everyone's captions: connects the voices, the room and the translations."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Protocol

from .chinese import taiwan
from .dedupe import Crosstalk
from .echo import Echo
from .languages import language_of, other_language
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

TELL_AGAIN = 30.0  # seconds
TELL_AFTER = 3  # sentences in a row


class Pipeline:
    def __init__(self, room: Room, recognizer: Recognizer, translator: Translator, screens: Screens, *, max_open_mics: int = 6,
                 timing: Callable[..., None] = lambda **event: None) -> None:
        self.room, self.recognizer, self.translator, self.screens = room, recognizer, translator, screens
        self.max_open_mics, self.timing = max_open_mics, timing
        self.voices: dict[str, Voice] = {}
        self.lines: dict[str, dict[str, LineTranslator]] = {}  # segment -> language -> its translator
        self.load = Load()
        self.crosstalk = Crosstalk()
        self.echo = Echo()
        self._held: dict[str, tuple[Segment, str, bool]] = {}  # final texts that are probably copies of an unfinished sentence
        self._foreign: dict[str, int] = {}  # person -> sentences in another language, in a row
        self._told: dict[str, float] = {}  # person -> when they last heard that they speak another language
        self._at: dict[str, float] = {}  # person -> when the last piece of their sound was recorded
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
        self._at.pop(person_id, None)
        self._told.pop(person_id, None)
        self._foreign.pop(person_id, None)
        self.crosstalk.gone(person_id)
        if voice := self.voices.pop(person_id, None):
            task = asyncio.create_task(voice.finish())
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    def audio(self, person: Person, pcm: bytes, at: float) -> None:
        """`at`: when the sound was recorded, on our own clock.

        The phone isn't trusted about mute: sound from a muted person goes no further than here."""
        if not person.muted and (voice := self.voices.get(person.id)):
            if self.recognizer.needs_audio:  # a script's sentences have nothing to do with the sound
                self._at[person.id] = at
            voice.audio(pcm)
            self.crosstalk.hear(person.id, at, voice.levels)

    def _open(self, person: Person) -> None:
        if person.id not in self.voices and self.problems["stt"] not in PERMANENT:
            self.voices[person.id] = Voice(
                self.recognizer, person.lang, lambda: self._start(person), self._heard, lambda kind: self._report("stt", kind),
                self._ended,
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
        if person.id in self._at:
            self.crosstalk.start(segment.id, person.id, self._at[person.id] - 0.2)
        return segment

    def _ended(self, segment: Segment, quiet: float) -> None:
        self.timing(what="ended", segment=segment.id, quiet=quiet, level=segment.level and round(segment.level))
        self.crosstalk.end(segment.id, self._at.get(segment.phone["id"], 0) - quiet)

    def _off_the_screens(self, segment: Segment) -> None:
        self.screens.segment(segment, None)
        for line in self.lines.pop(segment.id, {}).values():
            line.stop()

    def _heard(self, segment: Segment, text: str, final: bool) -> None:
        wrong = other_language(text, segment.phone_lang)  # before the conversion, which removes some of the signs
        text = taiwan(text.strip(), (language_of(text) or "zh-TW") if wrong else segment.phone_lang)
        if text and (kept := self._without_our_voice(segment, text, final)) != text:
            if kept is None or not final:  # unfinished: wait for the rest
                if self.room.hide(segment):
                    self._off_the_screens(segment)
                return
            text, wrong = kept, other_language(kept, segment.phone_lang) if kept else False
        if text and wrong and self.echo.voice_on:
            if not final:
                if self.room.hide(segment):
                    self._off_the_screens(segment)
                return
            log.info("ignored another language while the voice is on: %d letters", len(text))
            text, wrong = "", False
        if final and not text:
            self.crosstalk.nothing(segment.id)
        elif text:
            self.crosstalk.note(segment.id, text, wrong, final)
        for held in list(self._held.values()):
            self._decide(*held)
        self._decide(segment, text, wrong, final)

    def _without_our_voice(self, segment: Segment, text: str, final: bool) -> str | None:
        talk = self.crosstalk.talks.get(segment.id)
        if not talk or talk.phone not in self.crosstalk.ears:
            return text
        end = talk.end if talk.end is not None else self.crosstalk.now
        kept = self.echo.rest(text, talk.start, end, self.crosstalk.ears[talk.phone].levels, final)
        if kept != text and final:
            self.timing(what="our_voice", segment=segment.id, left=len(kept), of=len(text))
            log.info("heard our own voice again: %d of %d letters left", len(kept), len(text))
        return kept

    def _decide(self, segment: Segment, text: str, wrong: bool, final: bool = True) -> None:
        now = time.monotonic()
        self._held.pop(segment.id, None)
        if segment.state == RETRACTED:
            return
        if final and text and self.crosstalk.settle(segment.id, wrong):
            if self.crosstalk.waits(segment.id):
                self._held[segment.id] = (segment, text, wrong)
                if self.room.hide(segment):
                    self._off_the_screens(segment)
                return
            self.timing(what="overheard", segment=segment.id)
            if self.room.retract(segment, now):
                self._off_the_screens(segment)
            return
        elif not final and text and self.crosstalk.hidden(segment.id, wrong):
            if self.room.hide(segment):
                self._off_the_screens(segment)
            return
        segment.hidden, before = False, segment.lang
        everybody = self.room.credit(segment, language_of(text) if wrong and text else None, now) or segment.foreign
        if segment.lang != before:
            for line in self.lines.pop(segment.id, {}).values():
                line.stop()
        changed = self.room.commit(segment, text, now) if final else self.room.revise(segment, text)
        if not changed:
            return
        self.timing(what=segment.state if final else "text", segment=segment.id, rev=segment.rev, length=len(text), wrong=wrong, lang=segment.lang)
        self.screens.segment(segment, None if segment.state == RETRACTED or everybody else segment.lang)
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
            if text:
                self._copies_before(segment, now)
                speaker = segment.phone["id"]
                self._foreign[speaker] = self._foreign.get(speaker, 0) + 1 if segment.foreign else 0
                # Now and then a sentence in another language is normal. Several in a row: probably a wrong setting.
                if self._foreign[speaker] >= TELL_AFTER and now - self._told.get(speaker, -TELL_AGAIN) >= TELL_AGAIN:
                    self._told[speaker] = now
                    self.screens.notice(speaker, "wrong_language")

    def _copies_before(self, segment: Segment, now: float) -> None:
        """A fainter phone can be faster: its copy may already be on the screens."""
        late = self.crosstalk.overheard_after_all(segment.id)
        for copy in [s for s in self.room.segments if s.id in late]:
            self.timing(what="overheard", segment=copy.id)
            if self.room.retract(copy, now):
                self._off_the_screens(copy)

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


