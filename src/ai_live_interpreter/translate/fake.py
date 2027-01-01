"""A translator that marks the text instead of translating it."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from .base import Job


class FakeTranslator:
    label = "Script"

    def __init__(self, delay: float = 0.1) -> None:
        self.delay = delay

    async def translate(self, job: Job) -> AsyncIterator[str]:
        for piece in (f"[{job.source}→{job.target}] ", job.text):
            await asyncio.sleep(self.delay)
            yield piece

    async def close(self) -> None: ...
