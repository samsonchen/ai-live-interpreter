"""Lines for programs that start this one (docs/for-ai-agents.md): `NAME_JSON {...}`, one per line, on standard output."""

from __future__ import annotations

import json

NAMES = ("PROGRESS_JSON", "TUNNEL_JSON", "READY_JSON", "PROBLEM_JSON", "CHECK_JSON")


class SetupProblem(Exception):
    """Something that the host can correct. The message says what to do; `code` never changes; `facts` may help a launcher."""

    def __init__(self, code: str, text: str, **facts) -> None:
        super().__init__(text)
        self.code, self.facts = code, facts


def tell(name: str, **fields) -> None:
    """Only ASCII, so that the code page of a Windows terminal doesn't matter."""
    assert name in NAMES
    print(name, json.dumps(fields), flush=True)
