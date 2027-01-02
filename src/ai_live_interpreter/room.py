"""Who is in the room and what was said (docs/design.md §7.1, §9). No network and no clock: time is passed in.

A segment is one stretch of speech by one person. Each person sees it as a line in one language. The language is fixed when
the segment starts, so lines already on a screen stay as they are when the person switches.
"""

from __future__ import annotations

import hmac
import secrets
import unicodedata
from dataclasses import dataclass, field

MAX_PEOPLE = 20
KEPT_SEGMENTS = 50
CONTEXT_SEGMENTS = 6
RETRACT_WITHIN = 3.0  # seconds after the end in which a committed segment may still disappear
AWAY_TARGET = 120.0  # keep translating for someone who has been away for less than this

OPEN, COMMITTED, RETRACTED = "open", "committed", "retracted"


class RoomFull(Exception):
    pass


@dataclass
class Person:
    id: str
    number: int
    name: str
    lang: str
    resume_token: str = field(repr=False)
    muted: bool = True  # until the phone says that its microphone is on
    away_since: float | None = None
    languages: list[tuple[int, str]] = field(default_factory=list)  # from segment number n on, reads this language

    def reads(self, segment: Segment) -> str:
        return next(lang for start, lang in reversed(self.languages) if segment.number >= start)

    def public(self) -> dict:
        return {"id": self.id, "number": self.number, "name": self.name, "lang": self.lang, "muted": self.muted,
                "away": self.away_since is not None}


@dataclass
class Line:
    """A segment's translation into one language."""

    rev: int = 0
    source_rev: int = 0  # the revision of the segment that it translates
    text: str = ""
    final: bool = False
    failed: bool = False


@dataclass
class Segment:
    id: str
    number: int
    speaker: dict  # as it was when the segment started; stays readable after the person leaves
    lang: str  # that the speaker uses
    started_at: float
    ended_at: float | None = None
    level: float | None = None
    rev: int = 0
    text: str = ""
    state: str = OPEN
    lines: dict[str, Line] = field(default_factory=dict)
    event: int = 0
    hidden: bool = False  # while it may be somebody else's speech, overheard
    foreign: bool = False  # in a language that isn't the phone's nor that of exactly one other person: nobody knows who said it
    phone: dict = field(init=False)  # the person whose phone heard it
    phone_lang: str = field(init=False)

    def __post_init__(self) -> None:
        self.phone, self.phone_lang = self.speaker, self.lang


def clean_name(name: str) -> str:
    visible = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in name)
    return " ".join(visible.split())[:30]


def _letters(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


class Room:
    def __init__(self) -> None:
        self.people: dict[str, Person] = {}
        self.segments: list[Segment] = []
        self.event = 0
        self._joined = 0
        self._segment_number = 0

    # People

    def join(self, name: str, lang: str, now: float) -> Person:
        if len(self.people) >= MAX_PEOPLE:
            away = [p for p in self.people.values() if p.away_since is not None and now - p.away_since > AWAY_TARGET]
            if not away:
                raise RoomFull
            self.leave(min(away, key=lambda p: p.away_since).id)
        self._joined += 1
        person = Person(f"p{self._joined}", self._joined, clean_name(name), lang, secrets.token_urlsafe(16),
                        languages=[(0, lang)])
        self.people[person.id] = person
        return person

    def resume(self, token: str) -> Person | None:
        """The same person again, with the same name, language and mute state."""
        found = None
        for person in self.people.values():
            if hmac.compare_digest(person.resume_token.encode(), token.encode()):
                found = person
        if found:
            found.away_since = None
        return found

    def away(self, person_id: str, now: float) -> None:
        if person := self.people.get(person_id):
            person.away_since = now

    def leave(self, person_id: str) -> None:
        self.people.pop(person_id, None)

    def set_lang(self, person_id: str, lang: str) -> bool:
        person = self.people[person_id]
        if person.lang == lang:
            return False
        person.lang = lang
        person.languages = [p for p in person.languages if p[0] != self._segment_number + 1]
        person.languages.append((self._segment_number + 1, lang))
        return True

    def open_mics(self) -> int:
        return sum(not p.muted and p.away_since is None for p in self.people.values())

    # Segments

    def start(self, person_id: str, now: float) -> Segment:
        person = self.people[person_id]
        self._segment_number += 1
        speaker = {"id": person.id, "number": person.number, "name": person.name}
        segment = Segment(f"s{self._segment_number}", self._segment_number, speaker, person.lang, now)
        self.segments.append(segment)
        del self.segments[:-KEPT_SEGMENTS]
        return segment

    def credit(self, segment: Segment, lang: str | None, now: float) -> bool:
        """Who said it? `lang` is the language of the words if it isn't the phone's own, or None. Did the answer change?

        Phones on one table hear each other's people, so the language says more than the phone (decision D23)."""
        before = segment.speaker["id"], segment.lang, segment.foreign
        users = [p for p in self._present(now) if p.reads(segment) == lang] if lang else []
        segment.foreign = lang is not None and len(users) != 1
        if len(users) == 1:
            segment.speaker, segment.lang = {"id": users[0].id, "number": users[0].number, "name": users[0].name}, lang
        else:
            segment.speaker, segment.lang = segment.phone, segment.phone_lang
        if before[1] != segment.lang and segment.lines:  # those translations started from a wrong idea; `rev` must still go up
            segment.rev += max(line.rev for line in segment.lines.values())
            segment.lines.clear()
        return before != (segment.speaker["id"], segment.lang, segment.foreign)

    def _present(self, now: float) -> list[Person]:
        return [p for p in self.people.values() if p.away_since is None or now - p.away_since < AWAY_TARGET]

    def _changed(self, segment: Segment) -> None:
        self.event += 1
        segment.event = self.event

    def revise(self, segment: Segment, text: str) -> bool:
        if segment.state != OPEN or not text or text == segment.text:
            return False
        segment.text, segment.rev = text, segment.rev + 1
        self._changed(segment)
        return True

    def hide(self, segment: Segment) -> bool:
        """Take it off the screens for now; the next `revise` or `commit` after `hidden = False` brings it back."""
        if segment.hidden or segment.state != OPEN:
            return False
        segment.hidden = True
        self._changed(segment)
        return bool(segment.text)

    def commit(self, segment: Segment, text: str, now: float) -> bool:
        """The final text. Without any text, the segment disappears."""
        if segment.state != OPEN:
            return False
        if not text:
            return self.retract(segment, now)
        segment.text, segment.rev, segment.state, segment.ended_at = text, segment.rev + 1, COMMITTED, now
        self._changed(segment)
        return True

    def retract(self, segment: Segment, now: float) -> bool:
        if segment.state == RETRACTED or (segment.state == COMMITTED and now - segment.ended_at > RETRACT_WITHIN):
            return False
        segment.state, segment.rev = RETRACTED, segment.rev + 1
        self._changed(segment)
        return True

    def translate(self, segment: Segment, lang: str, source_rev: int, text: str, *, final: bool = False,
                  failed: bool = False) -> bool:
        """Store a translation of the segment's revision `source_rev`, unless something newer is already there."""
        line = segment.lines.setdefault(lang, Line())
        if segment.state == RETRACTED or segment.hidden or line.final or source_rev < line.source_rev:
            return False
        segment.lines[lang] = Line(line.rev + 1, source_rev, text, final, failed)
        self._changed(segment)
        return True

    def targets(self, segment: Segment, now: float) -> set[str]:
        """The languages that the segment must be translated into."""
        languages = {p.reads(segment) for p in self._present(now)}
        return languages if segment.foreign else languages - {segment.lang}

    def context(self, before: Segment) -> list[Segment]:
        done = [s for s in self.segments if s.state == COMMITTED and s.number < before.number]
        return done[-CONTEXT_SEGMENTS:]

    # What a person sees

    def view(self, segment: Segment, person: Person) -> dict | None:
        """The segment as a line for this person, or None while there is nothing to show."""
        lang = person.reads(segment)
        view = {"id": segment.id, "event": segment.event, "speaker": segment.speaker, "lang": segment.lang}
        if segment.state == RETRACTED or segment.hidden:
            return {**view, "rev": segment.rev, "text": "", "state": RETRACTED}
        line = segment.lines.get(lang)
        view["rev"] = segment.rev + (line.rev if line else 0)  # goes up with either, also when `foreign` changes
        if segment.foreign:
            text = line.text if line and not line.failed and _letters(line.text) != _letters(segment.text) else ""
            return {**view, "speaker": None, "source": segment.text, "text": text, "state": segment.state}
        if lang == segment.lang:
            return {**view, "text": segment.text, "state": segment.state} if segment.text else None
        if line and line.failed:
            return {**view, "text": segment.text, "state": COMMITTED, "untranslated": True}
        if not line or not line.text:
            return None
        return {**view, "text": line.text, "state": COMMITTED if line.final else OPEN}

    def missed(self, person: Person, last_event: int) -> list[dict]:
        """Every line that changed after `last_event`, in the order people spoke."""
        views = (self.view(s, person) for s in self.segments if s.event > last_event)
        return [v for v in views if v and (last_event or v["state"] != RETRACTED)]
