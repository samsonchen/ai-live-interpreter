"""Finds where a person starts and stops speaking, from loudness alone (docs/design.md §7.3).

It compares the sound with the background noise, which it keeps measuring, because phones differ in sensitivity. No network
and no clock: time is the amount of audio.
"""

from __future__ import annotations

import array
import math
import sys
from collections import deque
from dataclasses import dataclass

RATE = 16000
STEP = RATE // 50  # 20 ms
START_WINDOW, START_LOUD = 10, 6  # speech starts when 6 of the last 10 steps are loud
BEFORE_START = 25  # steps kept from before that point: 0.5 s
SILENCE = 30  # steps without a loud one that end a sentence: 0.6 s
LONG, SHORT_PAUSE = 750, 8  # after 15 s, a pause of 0.16 s is enough
LONGEST = 1000  # 20 s
START_ABOVE, STAY_ABOVE = 8.0, 5.0  # dB over the noise
QUIETEST = -70.0  # dB of full scale: speech is never looked for below this. With automatic gain off, phones can be very quiet.
NOISE_MEMORY = 250  # steps: 5 s
NOTHING = -110.0  # dB: no microphone is this quiet


@dataclass
class Found:
    """`audio` belongs to the sentence. `ended` is true with its last piece."""

    audio: bytes
    started: bool = False
    ended: bool = False
    level: float | None = None  # with the end: how loud the speech was, in dB
    quiet: float = 0.0  # with the end: seconds since the last loud sound


def loudness(samples: array.array) -> float:
    power = sum(s * s for s in samples) / max(1, len(samples))
    return 10 * math.log10(max(power, 1e-3) / 32768**2)


class Endpointer:
    def __init__(self) -> None:
        self._rest = b""
        self._before: deque[bytes] = deque(maxlen=BEFORE_START)
        self._recent: deque[bool] = deque(maxlen=START_WINDOW)
        self._levels: deque[float] = deque(maxlen=NOISE_MEMORY)
        self._loud: list[float] = []
        self._steps = self._quiet = 0
        self.speaking = False
        self.heard: list[float] = []  # the loudness of each step of the last feed()

    def _noise(self) -> float:
        """The quiet part of the last seconds: speech always has small gaps, so it hardly counts."""
        ordered = sorted(self._levels)
        return ordered[len(ordered) // 10]

    def feed(self, pcm: bytes) -> list[Found]:
        found: list[Found] = []
        audio = bytearray()
        started, self.heard = False, []
        data = self._rest + pcm
        size = STEP * 2
        whole = len(data) // size * size
        self._rest = data[whole:]
        for at in range(0, whole, size):
            step = data[at : at + size]
            samples = array.array("h", step)
            if sys.byteorder == "big":
                samples.byteswap()
            level = loudness(samples)
            if level < NOTHING and self._levels:
                # Perfect silence: the microphone is closed while the phone speaks. Pretend to hear the quiet room from before.
                # Otherwise every noise would count as speech afterwards.
                level = sorted(self._levels)[len(self._levels) // 50]
            self._levels.append(level)
            self.heard.append(level)
            floor = max(self._noise(), QUIETEST - START_ABOVE)
            if not self.speaking:
                self._before.append(step)
                self._recent.append(level > floor + START_ABOVE)
                if sum(self._recent) < START_LOUD:
                    continue
                self.speaking = started = True
                self._steps = self._quiet = 0
                self._loud = []
                audio += b"".join(self._before)
                self._before.clear()
                self._recent.clear()
                continue
            audio += step
            self._steps += 1
            if level > floor + STAY_ABOVE:
                self._quiet = 0
                self._loud.append(level)
            else:
                self._quiet += 1
            if self._quiet >= (SHORT_PAUSE if self._steps >= LONG else SILENCE) or self._steps >= LONGEST:
                found.append(Found(bytes(audio), started, True, self._end(), self._quiet / 50))
                audio, started = bytearray(), False
        if audio:
            found.append(Found(bytes(audio), started))
        return found

    def _end(self) -> float | None:
        self.speaking = False
        return sum(self._loud) / len(self._loud) if self._loud else None

    def stop(self) -> Found | None:
        """Mute, or another language: what was being said ends here."""
        self._before.clear()
        self._recent.clear()
        self._rest = b""
        return Found(b"", ended=True, level=self._end(), quiet=self._quiet / 50) if self.speaking else None
