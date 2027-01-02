"""Translation by the Claude API (docs/design.md §7.5)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

import anthropic

from .base import BUSY, KEY_REFUSED, QUOTA, REFUSED, UNAVAILABLE, Job, TranslateError, system_prompt, user_prompt

log = logging.getLogger(__name__)

MAX_TOKENS = 1000


def _kind(error: anthropic.APIError) -> str:
    if isinstance(error, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return KEY_REFUSED
    status = getattr(error, "status_code", None)
    if status == 402 or (status == 400 and "credit balance" in str(error).lower()):
        return QUOTA
    return BUSY if status in (429, 529) else UNAVAILABLE


class Claude:
    label = "Claude"

    def __init__(self, key: str, model: str, client: anthropic.AsyncAnthropic | None = None) -> None:
        # Our own scheduler decides about trying again: for unfinished text, a newer text is better.
        self._client = client or anthropic.AsyncAnthropic(api_key=key, max_retries=0, timeout=12)
        self._model = model
        # Captions need no reasoning. Only Haiku is sure to accept this; other models keep their own default.
        self._options = {"thinking": {"type": "disabled"}} if "haiku" in model else {}

    async def translate(self, job: Job) -> AsyncIterator[str]:
        try:
            async with self._client.messages.stream(
                model=self._model, max_tokens=MAX_TOKENS, system=system_prompt(job.target),
                messages=[{"role": "user", "content": user_prompt(job)}], output_config={"effort": "low"}, **self._options,
            ) as stream:
                async for piece in stream.text_stream:
                    yield piece
                stopped = (await stream.get_final_message()).stop_reason
        except anthropic.APIError as error:
            log.warning("claude: %s", type(error).__name__)
            raise TranslateError(_kind(error)) from None
        if stopped != "end_turn":
            raise TranslateError(REFUSED)

    async def close(self) -> None:
        await self._client.close()
