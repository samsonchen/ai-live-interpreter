"""Is somebody speaking, or is it only noise? Voices have a pitch: the sound repeats itself 75 to 400 times a second. Hiss and
clicks don't. A humming machine does, so this can't tell it from a voice. No network and no clock.
"""

from __future__ import annotations

import array
import math
import sys
from collections import deque

from .endpoint import RATE

DOWN = 4  # 4 kHz is enough for a pitch
STEP, WINDOW = RATE // DOWN // 50, RATE // DOWN // 25  # 20 and 40 ms
SHORTEST, LONGEST = RATE // DOWN // 400, RATE // DOWN // 75  # the time of one repetition
REPEATS = 0.7  # how alike two repetitions are
WITHIN, ENOUGH = 50, 5  # 5 such steps in one second. The shortest of our test words, はい, has 9; noise had 2 at most.


def _pitched(x: list[float]) -> bool:
    mean = sum(x) / len(x)
    x = [v - mean for v in x]
    first = x[:WINDOW]
    power = sum(v * v for v in first)
    if power < 9 * WINDOW:
        return False
    for lag in range(SHORTEST, LONGEST + 1):
        later = x[lag : lag + WINDOW]
        other = sum(v * v for v in later)
        if other and sum(map(float.__mul__, first, later)) > REPEATS * math.sqrt(power * other):
            return True
    return False


class Voicing:
    """Feed it the sound of one sentence. `found` turns true when there is a voice, and stays true."""

    def __init__(self) -> None:
        self.found = False
        self._rest = b""
        self._samples: list[float] = []
        self._steps: deque[bool] = deque(maxlen=WITHIN)

    def feed(self, pcm: bytes) -> bool:
        if self.found:
            return True
        data = self._rest + pcm
        whole = len(data) // (2 * DOWN) * (2 * DOWN)
        self._rest, samples = data[whole:], array.array("h", data[:whole])
        if sys.byteorder == "big":
            samples.byteswap()
        self._samples += [sum(samples[i : i + DOWN]) / DOWN for i in range(0, len(samples), DOWN)]
        at, need = 0, WINDOW + LONGEST
        while len(self._samples) - at >= need and not self.found:
            self._steps.append(_pitched(self._samples[at : at + need]))
            self.found = sum(self._steps) >= ENOUGH
            at += STEP
        del self._samples[:at]
        return self.found
