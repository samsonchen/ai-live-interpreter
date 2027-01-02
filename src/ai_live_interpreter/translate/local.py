"""Translation by a local server with /v1/chat/completions, such as Gemma 4 on vLLM (docs/design.md §7.5)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator

import httpx

from ..local_server import client, label
from .base import BUSY, KEY_REFUSED, REFUSED, UNAVAILABLE, Job, TranslateError, system_prompt, user_prompt

log = logging.getLogger(__name__)

MAX_TOKENS = 1000
TIMEOUT = 12.0
STATUS = {401: KEY_REFUSED, 403: KEY_REFUSED, 429: BUSY, 503: BUSY}
NO_THINKING = {"chat_template_kwargs": {"enable_thinking": False}}  # captions need no reasoning, and it takes seconds


class LocalTranslator:
    def __init__(self, url: str, key: str, model: str) -> None:
        self._http, self._model = client(url, key, TIMEOUT), model
        self.label = label(model)
        self._options = NO_THINKING

    async def translate(self, job: Job) -> AsyncIterator[str]:
        messages = [{"role": "system", "content": system_prompt(job.target)}, {"role": "user", "content": user_prompt(job)}]
        ended = None
        try:
            while True:
                options = self._options
                body = {"model": self._model, "messages": messages, "stream": True, "temperature": 0, "max_tokens": MAX_TOKENS, **options}
                async with self._http.stream("POST", "chat/completions", json=body) as answer:
                    if answer.status_code in (400, 422) and options:
                        self._options = {}  # a server that doesn't know this option
                        continue
                    if answer.status_code != 200:
                        log.warning("local translation: HTTP %s", answer.status_code)
                        raise TranslateError(STATUS.get(answer.status_code, UNAVAILABLE))
                    async for line in answer.aiter_lines():
                        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                            continue
                        for choice in json.loads(line[5:]).get("choices") or ():
                            if piece := (choice.get("delta") or {}).get("content"):
                                yield piece
                            ended = choice.get("finish_reason") or ended
                break
        except (httpx.HTTPError, ValueError, AttributeError) as error:
            log.warning("local translation: %s", type(error).__name__)
            raise TranslateError(UNAVAILABLE) from None
        if ended != "stop":
            raise TranslateError(REFUSED if ended else UNAVAILABLE)

    async def close(self) -> None:
        await self._http.aclose()
