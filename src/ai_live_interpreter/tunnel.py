"""Public https:// addresses for this computer through Cloudflare: a temporary one (Quick Tunnel), or the host's own (named
tunnel). See docs/design.md §10.

Adapted from simple-ars. An address is shown only after a WebSocket through it has brought audio-sized messages back.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import certifi
import websockets
import yaml

from .status import SetupProblem
from .winjob import end_with_us

log = logging.getLogger(__name__)

STARTING, READY, DOWN, FAILED = "starting", "ready", "down", "failed"
ADDRESS_WITHIN = 40.0
WAITS = (2, 4, 8, 16, 30)
ECHOES = 5
AUDIO_SIZE = 3212  # one frame: 100 ms of sound and its header
TOO_MANY = re.compile(r"status 429|429 Too Many|error code: 1015")  # Cloudflare limits temporary addresses for each network
EDGE = "api.trycloudflare.com"
ADDRESS = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com")
# Ctrl-C in the terminal, or closing its window, must not reach cloudflared: the goodbyes to the phones still go through it.
OWN_GROUP = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
INSTALL = {"darwin": "brew install cloudflared", "win32": "winget install --id Cloudflare.cloudflared (then open a new terminal)"}


class TunnelProblem(SetupProblem):
    """The tunnel can't be used."""


def find_cloudflared(home: Path | None = None, quick: bool = True) -> str:
    program = shutil.which("cloudflared")
    if not program:
        how = INSTALL.get(sys.platform, "see https://developers.cloudflare.com/tunnel/downloads/")
        raise TunnelProblem("cloudflared_missing", f"cloudflared is not installed: {how}")
    for name in ("config.yaml", "config.yml") if quick else ():
        file = (home or Path.home()) / ".cloudflared" / name
        if file.exists():
            raise TunnelProblem("quick_config_exists", f"Cloudflare's Quick Tunnels don't start while {file} exists. Rename it during "
                                "the session.", file=str(file))
    return program


def read_config(path: str, port: int) -> str:
    """Check the cloudflared config file of a named tunnel. Returns the public address that leads to our `port`."""
    file = Path(path).expanduser()
    try:
        data = yaml.safe_load(file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as error:
        raise TunnelProblem("config_unreadable", f"Can't read {file}: {getattr(error, 'strerror', None) or 'it is not a text file'}",
                            file=str(file)) from error
    except yaml.YAMLError as error:  # without its details: they quote the file
        mark = getattr(error, "problem_mark", None)
        raise TunnelProblem("config_invalid", f"{file} is not valid YAML{f' (line {mark.line + 1})' if mark else ''}.", file=str(file)) from error
    if not isinstance(data, dict) or not data.get("tunnel"):
        raise TunnelProblem("config_invalid", f"{file} has no `tunnel:` line with the name or ID of the tunnel.", file=str(file))
    credentials = data.get("credentials-file")
    if credentials and not Path(str(credentials)).expanduser().exists():
        raise TunnelProblem("credentials_missing", f"{file}: the credentials-file {credentials} doesn't exist. Copy it there, or correct "
                            "the path.", file=str(file), credentials=str(credentials))
    rules = data.get("ingress")
    to = {str(r["hostname"]).strip().lower(): str(r.get("service", "")).rstrip("/") for r in (rules if isinstance(rules, list) else [])
          if isinstance(r, dict) and r.get("hostname") and "*" not in str(r["hostname"])}
    if not to:
        raise TunnelProblem("config_no_address", f"{file} has no address for phones. It needs, for example:\ningress:\n  - hostname: talk.example.com\n"
                            f"    service: http://127.0.0.1:{port}\n  - service: http_status:404", file=str(file), port=port)
    for name, service in to.items():
        if service in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return f"https://{name}"
    name, service = next(iter(to.items()))
    raise TunnelProblem("config_port", f"{file}: {name} leads to {service or 'nothing'}, but this program uses http://127.0.0.1:{port}. Correct its "
                        "`service:` line, or choose the port with --port.", file=str(file), service=service, port=port)


async def echo_by_name(url: str) -> str:
    """Like `echo`, for a fixed address. That one is looked up, because a missing DNS entry is a problem that the host can solve."""
    return await echo(url, url.removeprefix("https://"))


async def echo(url: str, at: str = EDGE) -> str:
    """Do audio-sized WebSocket messages come back through `url`? Returns what went wrong, or "".

    Never look up the new name itself: asked too early, resolvers remember "not found" for a while, for phones too. Any address
    of Cloudflare's will do, because it finds the tunnel by the name in the request."""
    name = url.removeprefix("https://")
    try:
        async with asyncio.timeout(10):
            found = await asyncio.get_running_loop().getaddrinfo(at, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
            async with websockets.connect(f"wss://{name}/api/ws-echo", host=found[0][4][0], port=443,
                                          ssl=ssl.create_default_context(cafile=certifi.where()), close_timeout=1) as ws:
                for _ in range(ECHOES):
                    sent = secrets.token_bytes(AUDIO_SIZE)
                    await ws.send(sent)
                    if await ws.recv() != sent:
                        return "Messages come back changed."
        return ""
    except socket.gaierror:
        return f"No DNS entry was found for {at}."
    except websockets.InvalidStatus as error:
        return f"It answers with HTTP error {error.response.status_code}."
    except (OSError, TimeoutError, websockets.WebSocketException) as error:
        return f"No answer ({type(error).__name__})."


class QuickTunnel:
    """Keeps cloudflared running. `tell(state, url)`: starting, ready, down (trying again), failed (gave up at startup)."""

    TRIES = 5  # tunnels at startup
    TEST_WITHIN = 90.0  # a new address can take half a minute to work
    GIVES_UP = True
    HINT = ""

    def __init__(self, program: str, port: int, tell: Callable[[str, str], None], test: Callable[[str], Awaitable[str]] = echo) -> None:
        self._command = [program, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]
        self._tell, self._test = tell, test
        self._process: asyncio.subprocess.Process | None = None
        self.last_error, self.last_code = "", ""
        self.progress: Callable[[str, int], None] = lambda stage, attempt: None  # only before it has worked for the first time
        self._starting, self._attempt = True, 0

    async def run(self) -> None:
        """Until cancelled, or until it gives up. Leaves no cloudflared behind."""
        worked, failures, failed = False, 0, False
        try:
            while True:
                if not failed:
                    self._tell(STARTING, "")
                since = time.monotonic()
                self._attempt = failures + 1
                works = await self._once()
                worked, failed = worked or works, failed and not works
                failures = 1 if works and time.monotonic() - since > 60 else failures + 1
                if failures >= self.TRIES and not failed and not (worked and self.GIVES_UP):
                    log.error("no public address after %s tries. %s %s", failures, self.last_error, self.HINT)
                    self._tell(FAILED, "")
                    if self.GIVES_UP:
                        return
                    failed = True
                if not failed:
                    log.warning("no tunnel; starting it again. %s", self.last_error)
                    self._tell(DOWN, "")
                await asyncio.sleep(WAITS[min(failures, len(WAITS)) - 1])
        finally:
            await self._stop()

    async def _once(self) -> bool:
        """One cloudflared, until it ends. Did its address work?"""
        self._process = process = await asyncio.create_subprocess_exec(
            *self._command, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            **OWN_GROUP)
        end_with_us(process.pid)
        self._stage("tunnel_starting")
        address = asyncio.get_running_loop().create_future()
        reading = asyncio.create_task(self._read(process, address))
        try:
            async with asyncio.timeout(ADDRESS_WITHIN):
                await asyncio.wait({address, reading}, return_when=asyncio.FIRST_COMPLETED)
            if not address.done():
                self.last_code = "cloudflared_ended"
                if TOO_MANY.search(self.last_error):
                    self.last_code = "too_many_requests"
                return False  # it ended without an address
            self._stage("tunnel_testing")
            url, until = address.result(), time.monotonic() + self.TEST_WITHIN
            while problem := await self._test(url):
                if reading.done() or time.monotonic() > until:
                    self.last_code = "test_failed"
                    self.last_error = f"{url} did not pass the test. {problem} {self.last_error}"
                    return False
                await asyncio.sleep(1)
            if reading.done():
                return False
            self._starting = False
            self._tell(READY, url)
            await reading
            return True
        except TimeoutError:
            self.last_code = "no_connection"
            self.last_error = self.last_error or "cloudflared could not connect to Cloudflare."
            return False
        finally:
            await self._stop()
            reading.cancel()
            await asyncio.gather(reading, return_exceptions=True)

    def _stage(self, stage: str) -> None:
        if self._starting:
            self.progress(stage, self._attempt)

    async def _read(self, process: asyncio.subprocess.Process, address: asyncio.Future[str]) -> None:
        self.last_error = ""
        while line := (await process.stderr.readline()).decode(errors="replace"):
            if found := self._address(line):
                if not address.done():
                    address.set_result(found)
            elif " ERR " in line or line.startswith("failed") or TOO_MANY.search(line):
                self.last_error = "cloudflared: " + line.strip()[-300:]

    def _address(self, line: str) -> str | None:
        """The public address, once cloudflared says it is there."""
        found = ADDRESS.search(line)
        return found and found[0]

    async def _stop(self) -> None:
        process, self._process = self._process, None
        if process is None or process.returncode is not None:
            return
        with contextlib.suppress(ProcessLookupError):
            process.terminate()
        try:
            async with asyncio.timeout(5):
                await process.wait()
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()


class NamedTunnel(QuickTunnel):
    """The host's own tunnel, from its config file. Its address never changes, so phones return by themselves, and it never
    gives up: `failed` means that the host should look, while it keeps trying."""

    TRIES = 2
    TEST_WITHIN = 30.0
    GIVES_UP = False
    HINT = "Trying again. Is the same tunnel running on another computer, and does its DNS entry lead to this tunnel?"

    def __init__(self, program: str, file: str, url: str, tell: Callable[[str, str], None],
                 test: Callable[[str], Awaitable[str]] = echo_by_name) -> None:
        super().__init__(program, 0, tell, test)
        self._command = [program, "tunnel", "--no-autoupdate", "--config", str(Path(file).expanduser()), "run"]
        self._url = url

    def _address(self, line: str) -> str | None:
        return self._url if "Registered tunnel connection" in line else None
