import io
import os
import tarfile

import httpx
import pytest

from ai_live_interpreter_console import cloudflared
from conftest import until


def archive(name="cloudflared", content=b"#!/bin/sh\necho cloudflared version 1\n"):
    file = io.BytesIO()
    with tarfile.open(fileobj=file, mode="w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.size = len(content)
        tar.addfile(info, io.BytesIO(content))
    return file.getvalue()


def get(folder, answer, monkeypatch, runs=True, system="darwin"):
    monkeypatch.setattr(cloudflared, "release", lambda: {"darwin": "x.tgz", "win32": "x.exe"}[system])
    monkeypatch.setattr(cloudflared, "runs", lambda path: runs)
    downloader = cloudflared.Downloader(folder, lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    downloader.start()
    until(lambda: downloader.state()["state"] != "busy", 3)
    return downloader.state()


@pytest.mark.parametrize("system, data, content", [("darwin", archive(), b"#!/bin/sh\necho cloudflared version 1\n"), ("win32", b"MZ", b"MZ")])
def test_download(folder, monkeypatch, system, data, content):
    assert get(folder, lambda request: httpx.Response(200, content=data), monkeypatch, system=system) == {"state": "idle", "found": True}
    program = folder / "bin" / cloudflared.file_name()
    assert program.read_bytes() == content and (os.name == "nt" or os.access(program, os.X_OK))
    assert [p.name for p in (folder / "bin").iterdir()] == [program.name]


@pytest.mark.parametrize("answer, runs", [
    (httpx.Response(404), True), (httpx.Response(200, content=b"not an archive"), True), (httpx.Response(200, content=archive("../evil")), True),
    (httpx.Response(200, content=archive()), False), (httpx.Response(200, content=archive()[:50], headers={"content-length": "999"}), True)])
def test_nothing_is_kept_after_a_problem(folder, monkeypatch, answer, runs):
    state = get(folder, lambda request: answer, monkeypatch, runs)
    assert state["state"] == "failed" and state["error"] and not list((folder / "bin").iterdir())


def test_release_for_each_computer():
    assert cloudflared.release("win32", "ARM64") == "cloudflared-windows-amd64.exe"
    assert cloudflared.release("darwin", "arm64") == "cloudflared-darwin-arm64.tgz"
    assert cloudflared.release("darwin", "x86_64") == "cloudflared-darwin-amd64.tgz"
