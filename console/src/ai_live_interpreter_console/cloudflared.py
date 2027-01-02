"""Finds cloudflared, or downloads Cloudflare's own release into Console's folder. Adapted from simple-ars."""

from __future__ import annotations

import contextlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

import httpx

RELEASES = "https://github.com/cloudflare/cloudflared/releases/latest/download/"
TIMEOUT = httpx.Timeout(30, connect=15)
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


class DownloadProblem(Exception):
    pass


def file_name(system: str = sys.platform) -> str:
    return "cloudflared.exe" if system == "win32" else "cloudflared"


def found(folder: Path) -> bool:
    return bool(shutil.which("cloudflared")) or (folder / "bin" / file_name()).is_file()


def release(system: str = sys.platform, machine: str | None = None) -> str:
    arm = (machine or platform.machine()).lower() in ("arm64", "aarch64")
    if system == "win32":
        return "cloudflared-windows-amd64.exe"  # Windows on ARM runs it, too
    if system == "darwin":
        return f"cloudflared-darwin-{'arm64' if arm else 'amd64'}.tgz"
    return f"cloudflared-linux-{'arm64' if arm else 'amd64'}"


def unpack(archive: Path, target: Path) -> None:
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        if len(members) != 1 or not members[0].isfile() or members[0].name.removeprefix("./") != "cloudflared":
            raise DownloadProblem("The archive has an unexpected layout.")
        with open(target, "wb") as out:
            shutil.copyfileobj(tar.extractfile(members[0]), out)


def runs(program: Path) -> bool:
    answer = subprocess.run([str(program), "--version"], capture_output=True, text=True, timeout=30, **QUIET)
    return answer.returncode == 0 and "version" in (answer.stdout + answer.stderr).lower()


def download(folder: Path, progress: Callable[[int, int], None], client: httpx.Client) -> None:
    """Nothing is at the final place until it has been downloaded completely and has run once."""
    name, bin_dir = release(), folder / "bin"
    with tempfile.TemporaryDirectory(dir=bin_dir, prefix=".new-") as temporary:
        raw = Path(temporary) / name
        with client.stream("GET", RELEASES + name, follow_redirects=True, headers={"Accept-Encoding": "identity"}) as answer, open(raw, "wb") as file:
            answer.raise_for_status()
            total, done = int(answer.headers.get("content-length", 0)), 0
            for piece in answer.iter_bytes(65536):
                file.write(piece)
                done += len(piece)
                progress(done, total)
        if total and done != total:
            raise DownloadProblem("The download ended early.")
        ready = raw
        if name.endswith(".tgz"):
            ready = Path(temporary) / file_name()
            unpack(raw, ready)
        if os.name != "nt":
            ready.chmod(0o755)
        if not runs(ready):
            raise DownloadProblem("The downloaded file doesn't run.")
        os.replace(ready, bin_dir / file_name())


class Downloader:
    def __init__(self, folder: Path, client: Callable[[], httpx.Client] = lambda: httpx.Client(timeout=TIMEOUT)) -> None:
        self._folder, self._client = folder, client
        self._lock = threading.Lock()
        self._state: dict = {"state": "idle"}

    def state(self) -> dict:
        with self._lock:
            return {**self._state, "found": found(self._folder)}

    def start(self) -> None:
        with self._lock:
            if self._state["state"] == "busy":
                return
            self._state = {"state": "busy", "done": 0, "total": 0}
        threading.Thread(target=self._work, daemon=True).start()

    def _progress(self, done: int, total: int) -> None:
        with self._lock:
            self._state.update(done=done, total=total)

    def _work(self) -> None:
        end = {"state": "idle"}
        try:
            with contextlib.closing(self._client()) as client:
                download(self._folder, self._progress, client)
        except Exception as error:  # whatever it was, the page must not wait for ever
            end = {"state": "failed", "error": str(error) or type(error).__name__}
        with self._lock:
            self._state = end
