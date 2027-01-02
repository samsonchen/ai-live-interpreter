"""What every recognizer offers. Nothing outside stt/ knows a provider's messages (docs/design.md §7.3)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

# Error kinds. Retrying doesn't help with the permanent ones.
KEY_REFUSED, QUOTA, BUSY, UNAVAILABLE = "key_refused", "quota", "busy", "unavailable"
PERMANENT = {KEY_REFUSED, QUOTA}


class SttError(Exception):
    def __init__(self, kind: str) -> None:
        super().__init__(kind)  # only our own code: a provider's text might contain anything
        self.kind = kind


@dataclass(frozen=True)
class Heard:
    """Text for the oldest sentence that has no final text yet."""

    text: str
    final: bool


class Stream(Protocol):
    async def feed(self, pcm: bytes) -> None: ...

    async def commit(self) -> None:
        """The sentence is over: give its final text. Every commit gets exactly one final `Heard`, in order."""

    def events(self) -> AsyncIterator[Heard]:
        """Ends when the provider closes the stream normally; raises SttError when something is wrong."""

    async def close(self) -> None: ...


class Recognizer(Protocol):
    label: str  # shown to people before they join
    needs_audio: bool  # False only for the scripted one

    async def open(self, lang: str) -> Stream: ...

    async def check(self) -> None:
        """Could a session use it? Raises SttError."""
