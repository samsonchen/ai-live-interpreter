"""Runs Core as a child process and reads its lines (docs/for-ai-agents.md in Core). No interpreting logic is in here."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .desktop import system_language
from .files import PREFIX, Store

LINES = ("PROGRESS_JSON", "TUNNEL_JSON", "READY_JSON", "PROBLEM_JSON", "CHECK_JSON")
STOP_WITHIN = 15.0
CHECK_WITHIN = 60.0
CORE = [sys.executable, "-P", "-m", "ai_live_interpreter"]
# Core gets its own hidden window on Windows, so that closing ours doesn't end it at once: it can still say goodbye to the phones.
ALONE = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32"
         else {"start_new_session": True})
IDLE, STARTING, RUNNING, STOPPING = "idle", "starting", "running", "stopping"


def options(settings: dict) -> list[str]:
    named = settings["tunnel"] == "named"
    return ["--stt", settings["stt"], "--translator", settings["translator"], "--port", str(settings["tunnel_port" if named else "port"]),
            *(["--cloudflare-tunnel-config", settings["tunnel_config"]] if named else ["--tunnel", settings["tunnel"]])]


def parse(line: str) -> tuple[str, dict]:
    name, _, rest = line.partition(" ")
    if name in LINES:
        with contextlib.suppress(ValueError):
            fields = json.loads(rest)
            if isinstance(fields, dict):
                return name, fields
    return "", {}


class Session:
    def __init__(self, store: Store, core: list[str] | None = None) -> None:
        self.store, self._core = store, core or CORE
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None
        self._state: dict = {"state": IDLE}

    def state(self) -> dict:
        with self._lock:
            state = dict(self._state)
        if since := state.pop("since", None):
            state["seconds"] = int(time.monotonic() - since)
        return state

    def _environment(self) -> dict[str, str]:
        """What the page shows must be what Core uses, so settings from elsewhere are left out."""
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(PREFIX) and k.upper() not in ("ELEVENLABS_API_KEY", "ANTHROPIC_API_KEY")}
        env["PATH"] = env.get("PATH", "") + os.pathsep + str(self.store.folder / "bin")
        return {**env, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}

    def _log(self) -> Path:
        return self.store.folder / "logs" / "core.log"

    def start(self) -> bool:
        with self._lock:
            if self._process:
                return False
            settings = self.store.settings
            ui = ["--ui-language", settings["language"] or system_language()]
            log = self._log()
            with contextlib.suppress(OSError):
                if log.exists() and log.stat().st_size > 2_000_000:
                    os.replace(log, log.with_suffix(".log.1"))
            with open(log, "ab") as errors:
                self._process = process = subprocess.Popen(
                    [*self._core, *options(settings), *ui, "--no-browser", "--stop-when-stdin-closes", "--data-dir", str(self.store.folder)],
                    cwd=self.store.folder, env=self._environment(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                    encoding="utf-8", errors="replace", **ALONE)
            self._state = {"state": STARTING, "tunnel": settings["tunnel"]}
            self._reader = threading.Thread(target=self._read, args=(process,), daemon=True)
            self._reader.start()
            return True

    def _read(self, process: subprocess.Popen) -> None:
        problem = None
        for line in process.stdout:
            name, fields = parse(line)
            with self._lock:
                state = self._state
                if name == "READY_JSON":
                    state.update(since=time.monotonic(), host_url=fields.get("host_url"), join_url=fields.get("join_url"),
                                 tunnel_state="none" if state["tunnel"] == "none" else "starting")
                    if state["state"] == STARTING:
                        state["state"] = RUNNING
                elif name == "PROGRESS_JSON":
                    state["progress"] = {k: fields.get(k) for k in ("stage", "attempt", "attempts")}
                elif name == "TUNNEL_JSON":
                    state.update(tunnel_state=fields.get("state"), join_url=fields.get("join_url"), tunnel_problem=fields.get("code"))
                elif name == "PROBLEM_JSON":
                    problem = fields
        code = process.wait()
        process.stdout.close()
        with self._lock:
            stopped = self._state["state"] == STOPPING
            if not stopped and code:
                problem = problem or {"code": "stopped"}
            self._process = None
            self._state = {"state": IDLE, **({"problem": problem} if problem and not stopped else {})}

    def stop(self) -> None:
        """Returns when Core has ended."""
        with self._lock:
            process, reader = self._process, self._reader
            if not process:
                return
            self._state["state"] = STOPPING
        with contextlib.suppress(OSError):
            process.stdin.close()
        try:
            process.wait(STOP_WITHIN)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
        reader.join(5)

    def check(self, part: str) -> dict:
        """One CHECK_JSON of Core: {"ok": True, "label"} or {"ok": False, "code", …}."""
        try:
            done = subprocess.run([*self._core, *options(self.store.settings), "--check", part], cwd=self.store.folder,
                                  env=self._environment(), stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                                  errors="replace", timeout=CHECK_WITHIN, **ALONE)
        except subprocess.TimeoutExpired:
            return {"ok": False, "code": "no_answer"}
        for line in done.stdout.splitlines():
            name, fields = parse(line)
            if name == "CHECK_JSON" and fields.get("part") == part:
                return fields
        with contextlib.suppress(OSError), open(self._log(), "a", encoding="utf-8") as log:
            log.write(done.stderr)
        return {"ok": False, "code": "stopped"}
