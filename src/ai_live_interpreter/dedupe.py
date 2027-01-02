"""Which phones only overheard somebody else? (docs/design.md §7.4). No network and no clock: time is passed in.

Phones on one table hear the same person. Then both record the same pattern of loud and soft, whatever language they are set
to, and the nearer phone is the louder one all the time. If a phone's own user is speaking, that phone leads at least for a
part of the time, and its sentence stays. When unsure, both stay.
"""

from __future__ import annotations

import difflib
import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field

BUCKET = 0.04  # seconds
KEPT = 1000  # buckets for each phone: 40 s
SHIFT = 18  # the phones' clocks may differ by this many buckets: 0.72 s
ALIKE = 0.5  # correlation of the two patterns
LOUD = 12.0  # dB: what counts as speech, below the loudest parts
DEPTH = 25.0  # dB: below this under the loudest parts, everything is just quiet
LEADS = 0.2  # the nearer phone leads, except in this share of the speech
SAME_TEXT = 0.7  # how similar the texts must be to be the same speech, if the sound is too short to tell
ENOUGH = 25  # buckets in common before anything can be said: 1 s
HOLD = 1.3  # seconds that a fainter sentence waits for an answer before it is shown
COVERED = 0.8  # share of the faint sentence's speech that the louder phone must have heard, too
NORMAL_AFTER = 3  # sentences of its own before a phone's normal level is known. Until then, one of these must be true, too:
CLEAR_LEAD = 3.0  # dB: the nearer phone leads by more than this
STEADY = 7.0  # dB: its lead hardly changes. When two people talk at once, the lead goes back and forth.
LATE = 3.0  # seconds after its end in which a sentence may still turn out to be overheard


def _part(ordered: Sequence[float], share: float) -> float:
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


@dataclass
class Ear:
    """What one phone heard."""

    levels: dict[int, float] = field(default_factory=dict)  # bucket -> dB
    own: deque[float] = field(default_factory=lambda: deque(maxlen=9))  # levels of its own user's sentences


@dataclass
class Talk:
    phone: str
    start: float
    end: float | None = None
    wrong_language: bool = False
    shown: bool = False
    settled: bool = False
    overheard: bool = False
    text: str = ""  # letters and digits only
    waits: bool = False  # overheard, unless the other phone's final text says otherwise


def compare(faint: dict[int, float], loud: dict[int, float], first: int, last: int, offset: float = 0.0) -> tuple[float, float, float]:
    """(how alike, by how many dB `loud` leads in all but LEADS of the faint phone's speech, how much its lead changes)."""
    a = [(i, faint[i]) for i in range(first, last + 1) if i in faint]
    if len(a) < ENOUGH:
        return 0.0, 0.0, 99.0
    peak = _part(sorted(v for _, v in a), 0.95)
    best = (0.0, 0.0, 99.0)
    for shift in range(-SHIFT, SHIFT + 1):
        pairs = [(v, loud[i + shift]) for i, v in a if i + shift in loud]
        if len(pairs) < ENOUGH:
            continue
        other_peak = _part(sorted(y for _, y in pairs), 0.95)
        xs, ys = [max(x, peak - DEPTH) for x, _ in pairs], [max(y, other_peak - DEPTH) for _, y in pairs]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        vx, vy = sum((x - mx) ** 2 for x in xs), sum((y - my) ** 2 for y in ys)
        if min(vx, vy) < len(pairs):
            continue
        alike = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / math.sqrt(vx * vy)
        if alike > best[0]:
            leads = sorted(y - x for x, y in pairs if x > peak - LOUD)
            if len(leads) < ENOUGH // 3:
                continue
            either = sorted(y - x for x, y in pairs if x > peak - LOUD or y > other_peak - LOUD)
            best = (alike, _part(leads, LEADS) + offset, _part(either, 0.85) - _part(either, 0.15))
    return best


def _alike(one: str, other: str) -> bool:
    return bool(one.strip("?") and other) and difflib.SequenceMatcher(None, one, other, autojunk=False).ratio() >= SAME_TEXT


class Crosstalk:
    def __init__(self) -> None:
        self.ears: dict[str, Ear] = {}
        self.talks: dict[str, Talk] = {}
        self.now = 0.0

    # What happens

    def hear(self, phone: str, at: float, levels: Sequence[float], step: float = 0.02) -> None:
        """`levels` in dB, one for each `step` seconds; the last one ended at `at`."""
        ear = self.ears.setdefault(phone, Ear())
        for i, level in enumerate(levels):
            bucket = int((at - (len(levels) - i - 0.5) * step) / BUCKET)
            ear.levels[bucket] = max(level, ear.levels.get(bucket, -200.0))
        while len(ear.levels) > KEPT:
            del ear.levels[next(iter(ear.levels))]
        self.now = max(self.now, at)

    def start(self, id_: str, phone: str, at: float) -> None:
        for old in [k for k, t in self.talks.items() if t.end is not None and at - t.end > 30]:
            del self.talks[old]
        self.talks[id_] = Talk(phone, at)

    def end(self, id_: str, at: float) -> None:
        if talk := self.talks.get(id_):
            talk.end = max(at, talk.start)

    def nothing(self, id_: str) -> None:
        """It was no speech after all."""
        self.talks.pop(id_, None)

    def other_microphone(self, phone: str) -> None:
        """Its normal level has to be learned again."""
        if ear := self.ears.get(phone):
            ear.own.clear()

    def gone(self, phone: str) -> None:
        self.ears.pop(phone, None)

    # Questions

    def note(self, id_: str, text: str, wrong_language: bool, final: bool) -> None:
        """There is text. Others may be waiting to know in which language it is."""
        if talk := self.talks.get(id_):
            talk.wrong_language, talk.settled = wrong_language, final
            talk.text = "".join(c for c in text.casefold() if c.isalnum()) or text

    def hidden(self, id_: str, wrong_language: bool = False) -> bool:
        """For unfinished text: don't show it now? The answer may change until the sentence is settled."""
        talk = self.talks.get(id_)
        if not talk:
            return False
        talk.wrong_language, talk.text = wrong_language, talk.text or "?"
        rivals = self._rivals(talk)
        if self._better(talk, rivals):
            return True
        waiting = not talk.shown and self.now - talk.start < HOLD and any(self._fainter(talk, r) for r in rivals)
        talk.shown = talk.shown or not waiting
        return waiting

    def settle(self, id_: str, wrong_language: bool = False) -> bool:
        """For the final text: was it only overheard?"""
        talk = self.talks.get(id_)
        if not talk:
            return False
        talk.wrong_language, talk.settled, talk.text = wrong_language, True, talk.text or "?"
        # If the recognizer understood nothing on the nearer phone, this copy is all there is.
        better = self._better(talk, [r for r in self._rivals(talk) if r.text])
        talk.overheard, talk.waits = bool(better), any(not r.settled for r in better)
        if not talk.overheard and not wrong_language and (level := self._level(talk)) is not None:
            self.ears[talk.phone].own.append(level)
        return talk.overheard

    def waits(self, id_: str) -> bool:
        """Overheard, but not for sure: ask `settle` again when there is more text from the others."""
        return id_ in self.talks and self.talks[id_].waits

    def overheard_after_all(self, id_: str) -> list[str]:
        """Sentences that ended just before this one and turn out to be copies of it."""
        talk, found = self.talks.get(id_), []
        if talk and not talk.overheard:
            for other_id, other in self.talks.items():
                if (other.settled and not other.overheard and other.phone != talk.phone and self.now - other.end < LATE
                        and talk in (rivals := self._rivals(other)) and self._better(other, rivals)):
                    other.overheard = True
                    found.append(other_id)
        return found

    def alone(self, id_: str) -> bool:
        talk = self.talks.get(id_)
        return bool(talk) and not self._rivals(talk)

    # How

    def _until(self, talk: Talk) -> float:
        return self.now if talk.end is None else talk.end

    def _rivals(self, talk: Talk) -> list[Talk]:
        return [t for t in self.talks.values() if t.phone != talk.phone and not t.overheard
                and t.phone in self.ears and talk.phone in self.ears
                and t.start < self._until(talk) + BUCKET * SHIFT and self._until(t) > talk.start - BUCKET * SHIFT]

    def _level(self, talk: Talk) -> float | None:
        return self._loudness(talk.phone, talk.start, self._until(talk))

    def _loudness(self, phone: str, start: float, end: float) -> float | None:
        levels = self.ears[phone].levels if phone in self.ears else {}
        said = sorted(levels[i] for i in range(int(start / BUCKET), int(end / BUCKET) + 1) if i in levels)
        return _part(said, 0.8) if said else None

    def _together(self, talk: Talk, rival: Talk) -> bool:
        """Did they speak at the same time for at least half of the shorter sentence?"""
        ends = self._until(talk), self._until(rival)
        both = min(ends) - max(talk.start, rival.start) + BUCKET * SHIFT
        return both >= min(ends[0] - talk.start, ends[1] - rival.start) / 2

    def _offset(self, faint: str, loud: str) -> float | None:
        """Microphones differ: how much louder `faint` records its own user than `loud` does. None: not known yet."""
        a, b = self.ears[faint].own, self.ears[loud].own
        if min(len(a), len(b)) < NORMAL_AFTER:
            return None
        return _part(sorted(a), 0.5) - _part(sorted(b), 0.5)

    def _fainter(self, talk: Talk, rival: Talk) -> bool:
        """Only where they overlap: background noise can make one of them much longer."""
        start, end = max(talk.start, rival.start), min(self._until(talk), self._until(rival))
        mine, other = self._loudness(talk.phone, start, end), self._loudness(rival.phone, start, end)
        return mine is not None and other is not None and mine <= other + (self._offset(talk.phone, rival.phone) or 0.0)

    def _better(self, talk: Talk, rivals: list[Talk]) -> list[Talk]:
        """The sentences of a phone that heard the same speech better. Empty: this one stays."""
        levels, first, last = self.ears[talk.phone].levels if rivals else {}, int(talk.start / BUCKET), int(self._until(talk) / BUCKET)
        said = [(i, levels[i]) for i in range(first, last + 1) if i in levels]
        if not said:
            return []
        peak = _part(sorted(v for _, v in said), 0.95)
        speech = [i for i, v in said if v > peak - LOUD]
        for phone in {r.phone for r in rivals}:  # the other phone may have cut the same speech into several sentences
            # However loud: a phone that is set to another language than the one spoken is not the speaker's own.
            theirs = [r for r in rivals if r.phone == phone and (talk.wrong_language or not r.wrong_language)]
            together = [r for r in theirs if self._together(talk, r)]
            texts = [[r] for r in together] + [sorted(together, key=lambda r: r.start)]
            for same in texts:
                if _alike(talk.text, "".join(r.text for r in same)) and any(self._fainter(talk, r) for r in same):
                    return theirs
            covered = sum(any(r.start / BUCKET - SHIFT <= i <= self._until(r) / BUCKET + SHIFT for r in theirs) for i in speech)
            if covered < COVERED * len(speech):
                continue
            if talk.wrong_language and not any(r.wrong_language for r in theirs):
                return theirs
            offset = self._offset(talk.phone, phone)
            alike, leads, change = compare(levels, self.ears[phone].levels, first, last, offset or 0.0)
            if alike >= ALIKE and leads > 0 and (offset is not None or leads > CLEAR_LEAD or change < STEADY):
                return theirs
        return []
