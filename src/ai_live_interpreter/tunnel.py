"""A Cloudflare Quick Tunnel: a temporary public https:// address for this computer (docs/design.md §10).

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

log = logging.getLogger(__name__)

STARTING, READY, DOWN, FAILED = "starting", "ready", "down", "failed"
TRIES = 5  # tunnels at startup
ADDRESS_WITHIN = 40.0
TEST_WITHIN = 90.0  # a new address can take half a minute to work
WAITS = (2, 4, 8, 16, 30)
ECHOES = 5
AUDIO_SIZE = 3212  # one frame: 100 ms of sound and its header
EDGE = "api.trycloudflare.com"
ADDRESS = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com")
# Ctrl-C in the terminal must not reach cloudflared: the goodbyes to the phones still go through it.
OWN_GROUP = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {"start_new_session": True}
INSTALL = {"darwin": "brew install cloudflared", "win32": "winget install --id Cloudflare.cloudflared (then open a new terminal)"}


class TunnelProblem(Exception):
    """The tunnel can't be used; the message says what to do."""


def find_cloudflared(home: Path | None = None) -> str:
    program = shutil.which("cloudflared")
    if not program:
        how = INSTALL.get(sys.platform, "see https://developers.cloudflare.com/tunnel/downloads/")
        raise TunnelProblem(f"cloudflared is not installed: {how}")
    for name in ("config.yaml", "config.yml"):
        file = (home or Path.home()) / ".cloudflared" / name
        if file.exists():
            raise TunnelProblem(f"Cloudflare's Quick Tunnels don't start while {file} exists. Rename it during the session.")
    return program


async def echo(url: str) -> bool:
    """Do audio-sized WebSocket messages come back through `url`?

    Never look up the new name itself: asked too early, resolvers remember "not found" for a while, for phones too. Any address
    of Cloudflare's will do, because it finds the tunnel by the name in the request."""
    name = url.removeprefix("https://")
    try:
        async with asyncio.timeout(10):
            found = await asyncio.get_running_loop().getaddrinfo(EDGE, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
            async with websockets.connect(f"wss://{name}/api/ws-echo", host=found[0][4][0], port=443,
                                          ssl=ssl.create_default_context(cafile=certifi.where()), close_timeout=1) as ws:
                for _ in range(ECHOES):
                    sent = secrets.token_bytes(AUDIO_SIZE)
                    await ws.send(sent)
                    if await ws.recv() != sent:
                        return False
        return True
    except (OSError, TimeoutError, websockets.WebSocketException):
        return False


class QuickTunnel:
    """Keeps cloudflared running. `tell(state, url)`: starting, ready, down (trying again), failed (gave up at startup)."""

    def __init__(self, program: str, port: int, tell: Callable[[str, str], None], test: Callable[[str], Awaitable[bool]] = echo) -> None:
        self._command = [program, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]
        self._tell, self._test = tell, test
        self._process: asyncio.subprocess.Process | None = None
        self.last_error = ""

    async def run(self) -> None:
        """Until cancelled, or until it gives up. Leaves no cloudflared behind."""
        worked, failures = False, 0
        try:
            while True:
                self._tell(STARTING, "")
                since = time.monotonic()
                worked = await self._once() or worked
                failures = 1 if time.monotonic() - since > 60 and worked else failures + 1
                if not worked and failures >= TRIES:
                    log.error("no public address after %s tries. %s", failures, self.last_error)
                    self._tell(FAILED, "")
                    return
                log.warning("no tunnel; starting a new one. %s", self.last_error)
                self._tell(DOWN, "")
                await asyncio.sleep(WAITS[min(failures, len(WAITS)) - 1])
        finally:
            await self._stop()

    async def _once(self) -> bool:
        """One cloudflared, until it ends. Did its address work?"""
        self._process = process = await asyncio.create_subprocess_exec(
            *self._command, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            **OWN_GROUP)
        address = asyncio.get_running_loop().create_future()
        reading = asyncio.create_task(self._read(process, address))
        try:
            async with asyncio.timeout(ADDRESS_WITHIN):
                await asyncio.wait({address, reading}, return_when=asyncio.FIRST_COMPLETED)
            if not address.done():
                return False  # it ended without one
            url, until = address.result(), time.monotonic() + TEST_WITHIN
            while not await self._test(url):
                if reading.done() or time.monotonic() > until:
                    self.last_error = self.last_error or "Its address did not pass the test."
                    return False
                await asyncio.sleep(1)
            if reading.done():
                return False
            self._tell(READY, url)
            await reading
            return True
        except TimeoutError:
            self.last_error = self.last_error or "cloudflared got no address."
            return False
        finally:
            await self._stop()
            reading.cancel()
            await asyncio.gather(reading, return_exceptions=True)

    async def _read(self, process: asyncio.subprocess.Process, address: asyncio.Future[str]) -> None:
        self.last_error = ""
        while line := (await process.stderr.readline()).decode(errors="replace"):
            if found := ADDRESS.search(line):
                if not address.done():
                    address.set_result(found[0])
            elif " ERR " in line or line.startswith("failed"):
                self.last_error = "cloudflared: " + line.strip()[-300:]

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
