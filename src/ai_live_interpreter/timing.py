"""When each step happened, one JSON line for each: for tools/latency_report.py. Never text, names or sound."""

from __future__ import annotations

import json
import time
from pathlib import Path


class Timing:
    def __init__(self, data_dir: str | None) -> None:
        self._file = None
        if data_dir:
            folder = Path(data_dir) / "runs" / time.strftime("%Y-%m-%d-%H%M%S")
            folder.mkdir(parents=True, exist_ok=True)
            self._file = (folder / "events.jsonl").open("a", encoding="utf-8")

    def __call__(self, **event: object) -> None:
        if self._file:
            self._file.write(json.dumps({"t": round(time.monotonic(), 3), **event}) + "\n")
            self._file.flush()

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None  # sentences that are still ending may report once more
