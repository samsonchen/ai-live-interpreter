import asyncio
import os
import sys

import pytest
from fastapi.testclient import TestClient

from ai_live_interpreter import tunnel
from ai_live_interpreter.config import Config
from ai_live_interpreter.server import Hub, create_app
from ai_live_interpreter.stt.fake import FakeRecognizer
from ai_live_interpreter.translate.fake import FakeTranslator

GOOD = "import sys,time; print('INF |  https://four-small-test-words.trycloudflare.com  |', file=sys.stderr, flush=True); time.sleep({})"
NO_ADDRESS = "import sys; print('x ERR 429 Too Many Requests https://api.trycloudflare.com', file=sys.stderr)"
URL = "https://four-small-test-words.trycloudflare.com"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(tunnel, "WAITS", (0.01,))


async def watch(code, test, until):
    """Run until `until(seen)`; returns what was told, the tunnel, and the process that was running."""
    seen, enough = [], asyncio.Event()

    def tell(state, url):
        seen.append((state, url))
        if until(seen):
            enough.set()

    quick = tunnel.QuickTunnel("cloudflared", 8000, tell, test)
    quick._command = [sys.executable, "-c", code]
    running = asyncio.create_task(quick.run())
    async with asyncio.timeout(20):
        await enough.wait()
        process = quick._process
        if seen[-1][0] == tunnel.FAILED:
            await running
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)
    return seen, quick, process


async def yes(url):
    return True


def test_address_is_told_only_after_the_test():
    answers = iter([False, True])

    async def second_time(url):
        assert url == URL
        return next(answers)

    seen, _, process = asyncio.run(watch(GOOD.format(60), second_time, lambda s: s[-1][0] == tunnel.READY))
    assert seen == [(tunnel.STARTING, ""), (tunnel.READY, URL)] and next(answers, None) is None
    assert process.returncode is not None  # nothing is left behind


def test_starts_again_when_it_stops():
    seen, _, _ = asyncio.run(watch(GOOD.format(0.3), yes, lambda s: [x for x, _ in s].count(tunnel.READY) == 2))
    assert [x for x, _ in seen] == [tunnel.STARTING, tunnel.READY, tunnel.DOWN, tunnel.STARTING, tunnel.READY]


def test_gives_up_at_startup():
    seen, quick, _ = asyncio.run(watch(NO_ADDRESS, yes, lambda s: s[-1][0] == tunnel.FAILED))
    assert [x for x, _ in seen].count(tunnel.STARTING) == tunnel.TRIES and "429" in quick.last_error


def test_an_address_that_never_works(monkeypatch):
    monkeypatch.setattr(tunnel, "TEST_WITHIN", 0)

    async def no(url):
        return False

    seen, _, _ = asyncio.run(watch(GOOD.format(60), no, lambda s: s[-1][0] == tunnel.FAILED))
    assert tunnel.READY not in [x for x, _ in seen]


def test_what_cloudflared_needs(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(tunnel.TunnelProblem, match="not installed"):
        tunnel.find_cloudflared(tmp_path)
    program = tmp_path / ("cloudflared.exe" if os.name == "nt" else "cloudflared")
    program.touch(0o755)
    assert tunnel.find_cloudflared(tmp_path).lower().startswith(str(tmp_path).lower())
    (tmp_path / ".cloudflared").mkdir()
    (tmp_path / ".cloudflared/config.yml").touch()
    with pytest.raises(tunnel.TunnelProblem, match="Rename it"):
        tunnel.find_cloudflared(tmp_path)


def test_host_page_and_phones():
    hub = Hub(Config(stt="fake", translator="fake", address="192.168.7.5"), FakeRecognizer(0.02, 0.05), FakeTranslator(0.005))
    there = {"host": URL[8:], "origin": URL, "x-forwarded-for": "203.0.113.9"}
    with TestClient(create_app(hub), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        hub.tunnel_changed(tunnel.STARTING, "")
        assert hub.host_welcome()["reach"] == "starting" and not hub.host_welcome()["qr"]
        hub.tunnel_changed(tunnel.READY, URL)
        assert hub.host_welcome()["reach"] == "public" and hub.host_welcome()["join_url"].startswith(URL + "/j/")
        with client.websocket_connect("/ws", headers=there) as ws:
            ws.send_json({"type": "hello", "protocol": 1, "room_token": hub.config.room_token, "lang": "en", "name": "Ann"})
            assert ws.receive_json()["type"] == "welcome"
        assert client.get("/host", headers=there).status_code == 404
        with client.websocket_connect("/api/ws-echo", headers=there) as ws:
            ws.send_bytes(b"x" * tunnel.AUDIO_SIZE)
            assert ws.receive_bytes() == b"x" * tunnel.AUDIO_SIZE
        hub.tunnel_changed(tunnel.DOWN, "")
        assert hub.host_welcome()["reach"] == "starting" and URL not in hub.origins()
        hub.tunnel_changed(tunnel.READY, "https://other-words.trycloudflare.com")
        assert hub.host_welcome()["reach"] == "moved"
        hub.tunnel_changed(tunnel.FAILED, "")
        assert hub.host_welcome()["reach"] == "network" and hub.host_welcome()["tunnel_failed"]
