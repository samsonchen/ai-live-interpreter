"""A recognizer that plays a script, to try and test everything else without a microphone or a key."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import AsyncIterator

from ..languages import LANGUAGES
from .base import Heard

# Each line is a list of what is "heard" while the person speaks. The last one is the final text.
SCRIPT = {
    "zh-TW": [["我們", "我們明天三點", "我們明天三點開會。"], ["好", "好的，會議室在五樓。"]],
    "ja": [["それで", "それで大丈夫です", "それで大丈夫ですが、部屋は"], ["How", "How are you", "How are you?"], ["それで大丈夫ですが、部屋はどこですか。"]],
    "en": [["Lets", "Let's meet", "Let's meet at tree", "Let's meet at three tomorrow."], ["I'll", "I'll bring the slides."]],
    "ko": [["내일", "내일 세 시에", "내일 세 시에 만나요."]],
    "id": [["Besok", "Besok jam tiga", "Besok jam tiga kita bertemu."]],
    "vi": [["Ngày mai", "Ngày mai ba giờ", "Ngày mai ba giờ chúng ta gặp nhau."]],
    "es": [["Mañana", "Mañana a las", "Mañana nos vemos a las tres."]],
    "de": [["Morgen", "Morgen um drei", "Morgen um drei treffen wir uns."]],
}
assert SCRIPT.keys() == LANGUAGES.keys()


class FakeStream:
    def __init__(self, lines: list[list[str]], step: float, pause: float) -> None:
        self.lines, self.step, self.pause = lines, step, pause

    async def feed(self, pcm: bytes) -> None: ...

    async def commit(self) -> None: ...

    async def close(self) -> None: ...

    async def events(self) -> AsyncIterator[Heard]:
        for line in itertools.cycle(self.lines):
            await asyncio.sleep(self.pause)
            for text in line[:-1]:
                yield Heard(text, False)
                await asyncio.sleep(self.step)
            yield Heard(line[-1], True)


class FakeRecognizer:
    label = "Script"
    needs_audio = False

    def __init__(self, step: float = 0.6, pause: float = 2.5) -> None:
        self.step, self.pause = step, pause

    async def open(self, lang: str) -> FakeStream:
        return FakeStream(SCRIPT[lang], self.step, self.pause)

    async def check(self) -> None: ...
