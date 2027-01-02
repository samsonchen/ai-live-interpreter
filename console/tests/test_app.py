import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import ai_live_interpreter
from ai_live_interpreter_console import app as module
from ai_live_interpreter_console.app import create_app
from ai_live_interpreter_console.cloudflared import Downloader
from conftest import READY, started, until

STATIC = Path(module.__file__).parent / "static"
CONSOLE = Path(__file__).parent.parent
ORIGIN = "http://127.0.0.1:8400"


class NoDownload(Downloader):
    there = True

    def state(self):
        return {"state": "idle", "found": self.there}


@pytest.fixture
def client(folder, session):
    with TestClient(create_app(folder, 8400, session, NoDownload(folder)), base_url=ORIGIN, headers={"origin": ORIGIN}) as client:
        yield client


def save(client, settings=None, **values):
    answer = client.post("/api/settings", json={"settings": settings or {}, "values": values})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_keys_are_never_returned(client, plan, folder):
    plan(check={"stt": {"ok": True, "label": "ElevenLabs"}})
    answers = [client.post("/api/settings", json={"values": {"elevenlabs_key": "SECRET1", "anthropic_key": "SECRET2", "stt_key": "SECRET3", "llm_key": "SECRET4"}})]
    answers += [client.get("/api/state"), client.post("/api/check/stt", json={}), client.post("/api/settings", json={"values": {"stt_key": "SECRET5 x"}})]
    assert all("SECRET" not in a.text for a in answers) and answers[1].json()["values"]["anthropic_key"] is True
    assert "SECRET" not in (folder / "settings.json").read_text() if (folder / "settings.json").exists() else True
    assert "SECRET" not in json.dumps(started(folder))


def test_what_is_missing(client):
    assert client.get("/api/state").json()["missing"] == ["elevenlabs_key", "anthropic_key"]
    assert save(client, {"stt": "local", "translator": "local", "tunnel": "named"})["missing"] == ["stt_url", "llm_url", "tunnel_config"]
    NoDownload.there = False
    try:
        assert save(client, {"tunnel": "quick"}, stt_url="http://a:1/v1", llm_url="http://a:2/v1")["missing"] == ["cloudflared"]
        assert save(client, {"tunnel": "none"})["missing"] == []
    finally:
        NoDownload.there = True


def test_only_this_page_may_change_anything(client):
    body = {"json": {"settings": {"port": 9000}}}
    for headers in ({"origin": "https://evil.example.com"}, {"origin": "null"}, {"host": "evil.example.com:8400", "origin": "http://evil.example.com:8400"}):
        assert client.post("/api/settings", **body, headers=headers).status_code == 403
    assert client.post("/api/settings", content='{"settings": {"port": 9000}}', headers={"content-type": "text/plain"}).status_code == 403
    assert client.get("/api/state", headers={"host": "evil.example.com"}).status_code == 403
    assert client.get("/api/state").json()["settings"]["port"] == 8000


def test_start_and_stop(client, plan):
    plan([READY])
    client.post("/api/start", json={})
    until(lambda: client.get("/api/state").json()["session"]["state"] == "running")
    assert client.post("/api/stop", json={}).json()["session"] == {"state": "idle"}


def test_tunnel_file_brings_its_port(client, plan, folder):
    wrong = {"ok": False, "code": "config_port", "text": "t", "service": "http://127.0.0.1:8123", "port": 8000}
    plan(check={"tunnel:8000": wrong, "tunnel:8123": {"ok": True, "label": "https://talk.example.com"}})
    save(client, {"tunnel": "named", "tunnel_config": "/x/my.yml"})
    assert client.post("/api/check/tunnel", json={}).json()["ok"]
    settings = client.get("/api/state").json()["settings"]
    assert (settings["tunnel_port"], settings["port"], settings["tunnel_address"]) == (8123, 8000, "https://talk.example.com")
    plan(check={"tunnel": {**wrong, "service": "http://192.168.1.9:80"}})
    assert client.post("/api/check/tunnel", json={}).json()["code"] == "config_port"
    assert client.get("/api/state").json()["settings"]["tunnel_address"] == ""


def test_import_of_a_tunnel(client, tmp_path, monkeypatch):
    from test_tunnelzip import ID, good
    home = tmp_path / "home"
    monkeypatch.setattr(module.Path, "home", lambda: home)
    chosen = [""]
    monkeypatch.setattr(module.desktop, "choose_file", lambda *a: chosen[0])
    ask = lambda end="": client.post(f"/api/import-tunnel{end}", json={})  # noqa: E731
    assert ask().json() == {"path": ""} and ask("/replace").json() == {"path": ""}
    chosen[0] = str(good(tmp_path))
    config = home / ".cloudflared/talk.yml"
    answer = ask()
    assert answer.json() == {"path": str(config)} and "s3cret" not in answer.text
    settings = client.get("/api/state").json()["settings"]
    assert (settings["tunnel"], settings["tunnel_config"]) == ("named", str(config))
    config.write_text("mine", encoding="utf-8")
    assert ask().json() == {"replace": ["talk.yml"]} and config.read_text(encoding="utf-8") == "mine"
    assert ask("/replace").json() == {"path": str(config)} and ID in config.read_text(encoding="utf-8")
    chosen[0] = __file__
    assert ask().json() == {"error": "not_zip"}


def test_page_and_its_texts(client):
    assert "/static/js/main.js" in client.get("/").text and client.get("/static/js/main.js").status_code == 200
    en, zh = (json.loads((STATIC / f"i18n/{lang}.json").read_text(encoding="utf-8")) for lang in ("en", "zh-TW"))
    assert en.keys() == zh.keys()
    assert all(set(re.findall(r"\{\w+\}", en[k])) == set(re.findall(r"\{\w+\}", zh[k])) for k in en)
    source = "".join(p.read_text(encoding="utf-8") for p in (STATIC / "js").glob("*.js"))
    used = set(re.findall(r'\bt\("([\w.]+)"', source))
    assert used <= en.keys(), used - en.keys()
    agents = (CONSOLE.parent / "docs/for-ai-agents.md").read_text(encoding="utf-8")
    codes = set(re.findall(r"^\| `(\w+)` \| [^`]", agents, re.MULTILINE)) - {n for n in re.findall(r"`(\w+_JSON)`", agents)}
    assert len(codes) > 15 and {f"problem.{c}" for c in codes} <= en.keys()
    zips = (Path(module.__file__).parent / "tunnelzip.py").read_text(encoding="utf-8")
    assert {f"zip.{r}" for r in re.findall(r'BadZip\("(\w+)"', zips)} == {k for k in en if k.startswith("zip.") and "replace" not in k}
    assert "innerHTML" not in source and "confirm(" not in source


def test_core_does_not_know_console():
    root = CONSOLE.parent
    allowed = {"CLAUDE.md", "README.md"}
    for path in [*(root / "src").rglob("*"), *(root / "tests").rglob("*.py"), *(root / "tools").rglob("*.py"), root / "pyproject.toml", root / "uv.lock"]:
        if path.is_file() and path.suffix in (".py", ".js", ".html", ".json", ".toml", ".lock") and path.name not in allowed:
            assert "interpreter_console" not in (text := path.read_text(encoding="utf-8")) and "interpreter-console" not in text, path
    assert Path(ai_live_interpreter.__file__).parent == root / "src/ai_live_interpreter"
