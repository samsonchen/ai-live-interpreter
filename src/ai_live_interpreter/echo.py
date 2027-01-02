"""EXPERIMENT: is a phone hearing our own spoken translation from another phone's speaker? No network and no clock: time is passed in.

We know every word we play and when. Something that was heard while we were playing, and that has the same words or the same pattern
of loud and soft, is our own voice. Without this, it would be translated and spoken again, for ever.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence
from dataclasses import dataclass, field

from .dedupe import BUCKET, compare

LATE = 0.8  # seconds: the sound reaches the phone, the room and the other microphone later than we think
TOGETHER = 0.5  # share of what was heard that lies within our playing
SAME_WORDS = 0.6  # share of the heard letters that are ours, in the same order
SAME_SOUND = 0.7  # how alike the two patterns of loud and soft are
LONG_ENOUGH = 1.5  # seconds of sound before the pattern says anything
LEFT = 0.35  # a person who speaks at the same time adds at least this share of the letters
WAIT = 3.0  # seconds: unfinished text is often wrong before that, so don't show it while we are playing
KEPT = 30.0


@dataclass
class Played:
    text: str
    start: float
    end: float
    levels: dict[int, float] = field(default_factory=dict)


def _letters(text: str) -> tuple[str, list[int]]:
    found = [(c, i) for i, whole in enumerate(text) for c in whole.casefold() if c.isalnum()]
    return "".join(c for c, _ in found), [i for _, i in found]


class Echo:
    def __init__(self) -> None:
        self.played: list[Played] = []
        self.voice_on = False  # does anybody listen to the voice? Then a phone ignores every language but its own

    def plays(self, text: str, start: float) -> Played:
        self.played = [p for p in self.played if start - p.end < KEPT]
        self.played.append(Played(text, start, start))
        return self.played[-1]

    def sound(self, played: Played, levels: Sequence[float], step: float = 0.02) -> None:
        """The next piece of it, in dB for each `step` seconds."""
        for level in levels:
            bucket = int(played.end / BUCKET)
            played.levels[bucket] = max(level, played.levels.get(bucket, -200.0))
            played.end += step

    def _during(self, start: float, end: float) -> list[Played]:
        return [p for p in self.played if p.start < end and p.end + LATE > start]

    def _share(self, played: list[Played], start: float, end: float) -> float:
        steps = max(1, int((end - start) / BUCKET))
        at = [start + (i + 0.5) * BUCKET for i in range(steps)]
        return sum(any(p.start <= t <= p.end + LATE for p in played) for t in at) / steps

    def rest(self, text: str, start: float, end: float, heard: dict[int, float], final: bool) -> str | None:
        """What a person said of this text: all of it, a part, or "" if it is only our own voice. None: don't show it yet."""
        played = self._during(start, end)
        if not played:
            return text
        mine, at = _letters(text)
        ours = _letters("".join(p.text for p in played))[0]
        size = 2 if any(ord(c) > 0x2E80 for c in mine) else 4
        blocks = [b for b in difflib.SequenceMatcher(None, mine, ours, autojunk=False).get_matching_blocks() if b.size >= min(size, len(mine))]
        same = sum(b.size for b in blocks) / max(1, len(mine))
        together = self._share(played, start, end) >= TOGETHER
        if together and same >= SAME_WORDS:
            before, after = blocks[0].a, len(mine) - blocks[-1].a - blocks[-1].size
            if max(before, after) < LEFT * len(mine):
                return ""
            return text[:at[before]].strip() if before > after else text[at[len(mine) - after]:].strip()
        if together and end - start >= LONG_ENOUGH:
            sound: dict[int, float] = {}
            for p in played:
                sound.update(p.levels)
            # between our sentences we are silent
            first, last = int(start / BUCKET), int(end / BUCKET)
            quiet = {i: -90.0 for i in range(first - 30, last + 30)}
            if compare(heard, quiet | sound, first, last)[0] >= SAME_SOUND:
                return ""
        if together and not final and end - start < WAIT:
            return None
        return text
