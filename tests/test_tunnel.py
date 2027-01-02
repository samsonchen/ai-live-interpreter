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


async def watch(code, test, until, make=lambda tell, test: tunnel.QuickTunnel("cloudflared", 8000, tell, test)):
    """Run until `until(seen)`; returns what was told, the tunnel, and the process that was running."""
    seen, enough = [], asyncio.Event()

    def tell(state, url):
        seen.append((state, url))
        if until(seen):
            enough.set()

    quick = make(tell, test)
    quick._command = [sys.executable, "-c", code]
    running = asyncio.create_task(quick.run())
    async with asyncio.timeout(20):
        await enough.wait()
        process = quick._process
        if seen[-1][0] == tunnel.FAILED and quick.GIVES_UP:
            await running
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)
    return seen, quick, process


async def yes(url):
    return ""


def test_address_is_told_only_after_the_test():
    answers = iter(["No answer.", ""])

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
    assert [x for x, _ in seen].count(tunnel.STARTING) == tunnel.QuickTunnel.TRIES and "429" in quick.last_error


@pytest.mark.parametrize("line, code", [("quick tunnel provisioning failed with status 429", "too_many_requests"),
                                        ("x ERR error code: 1015", "too_many_requests"), ("x INF 429 things", "cloudflared_ended")])
def test_why_there_is_no_address(line, code):
    _, quick, _ = asyncio.run(watch(f"import sys; print({line!r}, file=sys.stderr)", yes, lambda s: s[-1][0] == tunnel.FAILED))
    assert quick.last_code == code and (code != "too_many_requests" or line in quick.last_error)


def test_progress_until_it_works_for_the_first_time(monkeypatch):
    stages = []

    def make(tell, test):
        quick = tunnel.QuickTunnel("cloudflared", 8000, tell, test)
        quick.progress = lambda *stage: stages.append(stage)
        return quick

    seen, quick, _ = asyncio.run(watch(GOOD.format(0.3), yes, lambda s: [x for x, _ in s].count(tunnel.READY) == 2, make))
    assert stages == [("tunnel_starting", 1), ("tunnel_testing", 1)]
    stages.clear()
    seen, quick, _ = asyncio.run(watch(NO_ADDRESS, yes, lambda s: s[-1][0] == tunnel.FAILED, make))
    assert stages == [("tunnel_starting", n) for n in range(1, 6)] and quick.last_code == "too_many_requests"


def test_an_address_that_never_works(monkeypatch):
    monkeypatch.setattr(tunnel.QuickTunnel, "TEST_WITHIN", 0)

    async def no(url):
        return "No answer."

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
    assert tunnel.find_cloudflared(tmp_path, quick=False)


OWN = "https://talk.example.com"
CONFIG = """tunnel: 1234
credentials-file: {}
ingress:
  - hostname: other.example.com
    service: http://127.0.0.1:9000
  - hostname: Talk.example.com
    service: http://localhost:8000/
  - service: http_status:404
"""


def named(tell, test):
    return tunnel.NamedTunnel("cloudflared", "x.yml", OWN, tell, test)


def test_config_of_a_named_tunnel(tmp_path):
    file = tmp_path / "my.yml"
    with pytest.raises(tunnel.TunnelProblem, match="Can't read"):
        tunnel.read_config(str(file), 8000)
    for text, problem in (("a: [", "not valid YAML"), ("- x", "no `tunnel:`"), ("tunnel: x", "no address"), ("tunnel: x\ningress: 3", "no address"),
                          ("tunnel: x\ningress: [{hostname: '*.example.com', service: 'http://127.0.0.1:8000'}]", "no address"),
                          (CONFIG.format(tmp_path / "no.json"), "no.json doesn't exist")):
        file.write_text(text)
        with pytest.raises(tunnel.TunnelProblem, match=problem):
            tunnel.read_config(str(file), 8000)
    file.write_text(CONFIG.format(file))
    assert tunnel.read_config(str(file), 8000) == OWN
    with pytest.raises(tunnel.TunnelProblem, match="other.example.com leads to http://127.0.0.1:9000, .*:8001"):
        tunnel.read_config(str(file), 8001)


def test_named_tunnel_comes_back_at_the_same_address():
    code = "import sys,time; print('INF Registered tunnel connection connIndex=0', file=sys.stderr, flush=True); time.sleep(0.3)"
    seen, _, process = asyncio.run(watch(code, yes, lambda s: [x for x, _ in s].count(tunnel.READY) == 2, named))
    assert [u for x, u in seen if x == tunnel.READY] == [OWN] * 2 and process.returncode is not None


def test_named_tunnel_shows_the_problem_and_keeps_trying(tmp_path):
    """The third start works."""
    code = (f"import sys,time,pathlib; p=pathlib.Path({str(tmp_path / 'n')!r}); n=len(p.read_text()) if p.exists() else 0; p.write_text('x'*(n+1))\n"
            "if n < 2: sys.exit('x ERR Unauthorized: Invalid tunnel secret')\n"
            "print('INF Registered tunnel connection', file=sys.stderr, flush=True); time.sleep(60)")
    seen, _, _ = asyncio.run(watch(code, yes, lambda s: s[-1][0] == tunnel.READY, named))
    assert seen == [(tunnel.STARTING, ""), (tunnel.DOWN, ""), (tunnel.STARTING, ""), (tunnel.FAILED, ""), (tunnel.READY, OWN)]


def test_options(capsys):
    from ai_live_interpreter.__main__ import main, parse_args

    assert parse_args(["--cloudflare-tunnel-config", "x.yml"]).cloudflare_tunnel_config == "x.yml"
    with pytest.raises(SystemExit):
        parse_args(["--tunnel", "quick", "--cloudflare-tunnel-config", "x.yml"])
    with pytest.raises(SystemExit) as end:
        main(["--stt", "fake", "--translator", "fake", "--cloudflare-tunnel-config", "no-such-file.yml"])
    assert end.value.code == 2 and "Can't read no-such-file.yml" in capsys.readouterr().err


def test_fixed_address_stays_allowed_while_the_tunnel_is_down():
    hub = Hub(Config(stt="fake", translator="fake", address="192.168.7.5", fixed_url=OWN), FakeRecognizer(0.02, 0.05), FakeTranslator(0.005))
    assert OWN in hub.origins()
    hub.tunnel_changed(tunnel.READY, OWN)
    assert hub.host_welcome()["reach"] == "fixed" and hub.join_url.startswith(OWN + "/j/")
    hub.tunnel_changed(tunnel.DOWN, "")
    assert hub.host_welcome()["reach"] == "starting" and OWN in hub.origins()
    hub.tunnel_changed(tunnel.FAILED, "")
    assert hub.host_welcome()["reach"] == "network" and hub.host_welcome()["tunnel_failed"]
    hub.tunnel_changed(tunnel.READY, OWN)
    assert hub.host_welcome()["reach"] == "fixed"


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
