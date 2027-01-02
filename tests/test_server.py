import json
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ai_live_interpreter.config import Config
from ai_live_interpreter.protocol import make_frame
from ai_live_interpreter.server import Hub, create_app
from ai_live_interpreter.stt.fake import FakeRecognizer
from ai_live_interpreter.translate.fake import FakeTranslator

LOCAL = {"host": "localhost:8000", "origin": "http://localhost:8000"}


@pytest.fixture
def hub():
    return Hub(Config(stt="fake", translator="fake", max_open_mics=2), FakeRecognizer(0.02, 0.05), FakeTranslator(0.005))


@pytest.fixture
def client(hub):
    with TestClient(create_app(hub), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        yield client


class Phone:
    def __init__(self, client, hub, language, **more):
        self.context = client.websocket_connect("/ws", headers=LOCAL)
        self.ws = self.context.__enter__()
        self.ws.send_json({"type": "hello", "protocol": 1, "room_token": hub.config.room_token, "lang": language, "name": "Ann", **more})
        self.first = self.ws.receive_json()

    def send(self, **message):
        self.ws.send_json(message)

    def until(self, match, most=300):
        for _ in range(most):
            message = self.ws.receive_json()
            if match(message):
                return message
        raise AssertionError("it never came")

    def close(self):
        self.context.__exit__(None, None, None)


def final(m):
    return m["type"] == "segment" and m["state"] == "committed"


def test_two_people_read_each_other(client, hub):
    a, b = Phone(client, hub, "zh-TW", name="Mei"), Phone(client, hub, "en")
    assert a.first["type"] == "welcome" and a.first["you"]["muted"] and len(b.first["people"]) == 2
    a.send(type="set_mute", muted=True)  # already muted: only confirmed
    assert a.until(lambda m: m["type"] == "mute_changed")["muted"]
    a.send(type="set_mute", muted=False)
    own, theirs = a.until(final), b.until(final)
    assert own["id"] == theirs["id"] and own["text"] == "我們明天三點開會。"
    assert theirs["text"] == "[zh-TW→en] 我們明天三點開會。" and theirs["speaker"]["name"] == "Mei"
    b.send(type="set_lang", lang="zh-TW")
    assert b.until(lambda m: final(m) and not m["text"].startswith("["))["text"]
    a.send(type="set_mute", muted=True)
    a.until(lambda m: m["type"] == "mute_changed" and m["muted"])
    a.close(), b.close()


def test_reconnecting(client, hub):
    a = Phone(client, hub, "en", name="Ann")
    a.send(type="set_mute", muted=False)
    seen = a.until(final)["event"]
    a.send(type="set_mute", muted=True)
    a.until(lambda m: m["type"] == "mute_changed" and m["muted"])
    a.close()
    again = Phone(client, hub, "de", name="ignored", resume_token=a.first["resume_token"], last_event=seen)
    you = again.first["you"]
    assert (you["id"], you["name"], you["lang"], you["muted"]) == (a.first["you"]["id"], "Ann", "de", True)
    assert all(s["event"] > seen for s in again.first["segments"])
    twin = Phone(client, hub, "de", resume_token=a.first["resume_token"])
    assert again.until(lambda m: m["type"] == "error")["code"] == "replaced"
    assert twin.first["segments"] and hub.phones[you["id"]].person.away_since is None
    again.close()
    assert you["id"] in hub.phones
    twin.send(type="leave")
    with pytest.raises(WebSocketDisconnect):
        twin.until(lambda m: False)
    assert not hub.room.people
    twin.close()


def test_microphone_limit_and_host_mute(client, hub):
    phones = [Phone(client, hub, lang) for lang in ("en", "ja", "ko")]
    for phone in phones[:2]:
        phone.send(type="set_mute", muted=False)
        assert not phone.until(lambda m: m["type"] == "mute_changed")["muted"]
    phones[2].send(type="set_mute", muted=False)
    assert phones[2].until(lambda m: m["type"] == "notice")["code"] == "mic_limit"
    assert phones[2].until(lambda m: m["type"] == "mute_changed")["muted"]
    with client.websocket_connect("/ws/host", headers=LOCAL) as host:
        host.send_json({"type": "hello", "key": hub.config.host_key})
        welcome = host.receive_json()
        assert welcome["qr"].startswith("data:image/svg") and hub.config.room_token in welcome["join_url"] and len(welcome["people"]) == 3
        host.send_json({"type": "unmute", "id": phones[2].first["you"]["id"]})
        host.send_json({"type": "mute", "id": phones[0].first["you"]["id"]})
        assert phones[0].until(lambda m: m["type"] == "mute_changed")["by"] == "host"
        host.send_json({"type": "mute_all"})
        assert phones[1].until(lambda m: m["type"] == "mute_changed")["muted"]
        assert hub.room.open_mics() == 0
        host.send_json({"type": "end"})
        for _ in range(100):
            if hub.ended.is_set():
                break
            time.sleep(0.01)
        assert hub.ended.is_set()
    for phone in phones:
        phone.close()


def test_sound_from_a_muted_phone_is_dropped(client, hub):
    heard = []
    a = Phone(client, hub, "en")
    person = hub.room.people[a.first["you"]["id"]]
    hub.pipeline.voices[person.id] = type("V", (), {"audio": lambda self, pcm: heard.append(pcm), "pause": lambda self: None, "levels": []})()
    a.ws.send_bytes(make_frame(0, 0, b"\1\0"))
    a.send(type="ping", t=1)
    a.until(lambda m: m["type"] == "pong")
    assert heard == []
    person.muted = False
    a.ws.send_bytes(make_frame(1, 0, b"\1\0"))
    a.send(type="ping", t=2)
    a.until(lambda m: m["type"] == "pong")
    assert heard == [b"\1\0"]
    person.muted = True
    del hub.pipeline.voices[person.id]
    a.close()


@pytest.mark.parametrize("first, code", [
    ({"room_token": "wrong"}, "bad_room"), ({"protocol": 2}, "no_hello"), ({"lang": "xx"}, "bad_field"), ({"name": ""}, "name_missing"), ({"name": " \u200b "}, "name_missing"), ({"type": "ping", "t": 1}, "no_hello"),
])
def test_bad_hello(client, hub, first, code):
    phone = Phone(client, hub, "en", **first)
    assert phone.first == {"type": "error", "code": code} and not hub.room.people
    phone.close()


def test_who_may_connect(client, hub):
    for path in ("/ws", "/ws/host"):
        for headers in ({"origin": "https://evil.example"}, {"origin": "null"}, {"origin": "http://localhost:8000.evil.example"}, {}):
            with pytest.raises(WebSocketDisconnect), client.websocket_connect(path, headers={"host": "localhost:8000", **headers}):
                pass
    with client.websocket_connect("/ws/host", headers=LOCAL) as host:
        host.send_json({"type": "hello", "key": "wrong"})
        assert host.receive_json() == {"type": "error", "code": "bad_key"}
    assert client.get("/host").status_code == 200
    assert client.get("/host", headers={"host": "talk.example.com"}).status_code == 404
    assert client.get("/host", headers={"cf-ray": "1"}).status_code == 404
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/host", headers={**LOCAL, "cf-ray": "1"}):
        pass


def test_on_the_local_network(hub):
    hub.config.address = "192.168.7.5"
    there = {"host": "192.168.7.5:8000", "origin": "https://192.168.7.5:8000"}
    with TestClient(create_app(hub), base_url="https://192.168.7.5:8000", client=("192.168.7.9", 50000)) as client:
        assert client.get(f"/j/{hub.config.room_token}").status_code == 200
        with client.websocket_connect("/ws", headers=there) as ws:
            ws.send_json({"type": "hello", "protocol": 1, "room_token": hub.config.room_token, "lang": "en", "name": "Ann"})
            assert ws.receive_json()["type"] == "welcome"
        for headers in (there, LOCAL):  # the host page is not for others, even if they claim to be local
            assert client.get("/host", headers=headers).status_code == 404
            with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/host", headers=headers):
                pass
    welcome = hub.host_welcome()
    assert welcome["join_url"].startswith("https://192.168.7.5:8000/j/") and welcome["reach"] == "network"
    assert welcome["local_join_url"].startswith("http://localhost:8000/j/")
    assert "http://192.168.7.5:8000" not in hub.origins()
    hub.config.address = ""
    assert hub.host_welcome()["join_url"] == hub.local_join_url and hub.host_welcome()["reach"] == "computer"
    assert "https://:8000" not in hub.origins()


def test_pages_and_flood(client, hub):
    page = client.get(f"/j/{hub.config.room_token}")
    assert "default-src 'none'" in page.headers["content-security-policy"] and page.headers["referrer-policy"] == "no-referrer"
    info = client.get(f"/api/room/{hub.config.room_token}").json()
    assert info["stt"] == "Script" and len(info["languages"]) == 8 and client.get("/api/room/wrong").status_code == 404
    assert hub.config.host_key not in page.text + json.dumps(info)
    a = Phone(client, hub, "en")
    for _ in range(300):
        a.send(type="visibility", visible=True)
    assert a.until(lambda m: m["type"] == "error")["code"] == "too_many"
    a.close()
