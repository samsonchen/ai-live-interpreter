"""HTTP routes and the two WebSockets: phones at /ws, the host page at /ws/host (docs/design.md §9)."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import time
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

import segno
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.requests import HTTPConnection

from . import __version__, protocol, tunnel
from .config import Config
from .languages import LANGUAGES
from .pipeline import Pipeline
from .room import Person, Room, RoomFull, Segment, clean_name
from .speak import VOICES, Reader, Voice
from .stt.base import Recognizer
from .translate.base import Translator

log = logging.getLogger(__name__)

STATIC = Path(str(files(__package__) / "static"))
HELLO_TIMEOUT = 5.0
SILENT_TIMEOUT = 50.0  # phones ping every 20 s
WAITING_MESSAGES = 400  # for one phone; a phone that is further behind has to reconnect
RATE, BURST = 30.0, 120.0  # messages per second from one phone; audio alone is 10
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self'; "
    "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'",
    "Permissions-Policy": "microphone=(self), screen-wake-lock=(self), camera=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-cache",
}


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


class Connection:
    """One WebSocket with its own queue, so that a slow phone never holds up the others."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.queue: asyncio.Queue[dict | bytes | None] = asyncio.Queue(WAITING_MESSAGES)
        self.person: Person | None = None
        self.reader: Reader | None = None
        self.clock = PhoneClock()
        self._credit, self._at = BURST, time.monotonic()

    def send(self, message: dict | bytes) -> None:
        try:
            self.queue.put_nowait(message)
        except asyncio.QueueFull:
            self.end()

    def end(self) -> None:
        """Send what is waiting, then close. If too much is waiting, drop it."""
        if self.queue.full():
            while not self.queue.empty():
                self.queue.get_nowait()
        self.queue.put_nowait(None)

    def allowed(self) -> bool:
        now = time.monotonic()
        self._credit = min(BURST, self._credit + (now - self._at) * RATE) - 1
        self._at = now
        return self._credit >= 0

    async def write(self) -> None:
        with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
            while (message := await self.queue.get()) is not None:
                if isinstance(message, bytes):
                    await self.ws.send_bytes(message)
                else:
                    await self.ws.send_text(json.dumps(message, ensure_ascii=False))
            await self.ws.close()


class PhoneClock:
    """Turns a phone's time stamps into our time. The quickest message so far shows the difference best: sound that was held
    up on the way still gets the time at which it was recorded."""

    def __init__(self) -> None:
        self._difference: float | None = None

    def ours(self, t_ms: int, now: float) -> float:
        difference = now - t_ms / 1000
        if self._difference is None or difference < self._difference or difference > self._difference + 30:
            self._difference = difference
        self._difference += 0.00001  # clocks drift: 10 messages a second allow for 0.1 ms a second
        return t_ms / 1000 + self._difference


class Hub:
    """Everything one session needs, and what the pipeline sees as `Screens`."""

    def __init__(self, config: Config, recognizer: Recognizer, translator: Translator,
                 timing: Callable[..., None] = lambda **event: None) -> None:
        self.config = config
        self.room = Room()
        self.pipeline = Pipeline(self.room, recognizer, translator, self, max_open_mics=config.max_open_mics, timing=timing)
        self.phones: dict[str, Connection] = {}
        self.hosts: set[Connection] = set()
        self.ended = asyncio.Event()
        self.voice = Voice(config.local_tts, config.local_tts2) if config.local_tts.url else None
        self.tunnel = ""  # "", or a state of tunnel.py
        self.public_url = ""
        self.moved, self._last_url = False, ""

    @property
    def base_url(self) -> str:
        return f"http://localhost:{self.config.port}"

    @property
    def join_url(self) -> str:
        """For other devices, where "localhost" would mean the device itself."""
        if self.public_url:
            return f"{self.public_url}/j/{self.config.room_token}"
        if not self.config.address:
            return self.local_join_url
        return f"https://{self.config.address}:{self.config.port}/j/{self.config.room_token}"

    @property
    def local_join_url(self) -> str:
        """For this computer: browsers allow the microphone on localhost without HTTPS, so there is no warning."""
        return f"{self.base_url}/j/{self.config.room_token}"

    def origins(self) -> set[str]:
        local = {f"http://{host}:{self.config.port}" for host in LOCAL_HOSTS}
        network = {f"https://{self.config.address}:{self.config.port}"} if self.config.address else set()
        return local | network | ({self.public_url, self.config.fixed_url} - {""})

    def address(self) -> dict:
        """Where phones can join now, for the host page. Without a QR code while the tunnel is getting its address."""
        if self.public_url:
            reach = "fixed" if self.config.fixed_url else "moved" if self.moved else "public"
        elif self.tunnel in (tunnel.STARTING, tunnel.DOWN):
            return {"reach": "starting", "join_url": "", "qr": ""}
        else:
            reach = "network" if self.config.address else "computer"
        return {"reach": reach, "join_url": self.join_url, "tunnel_failed": self.tunnel == tunnel.FAILED,
                "qr": segno.make(self.join_url, error="m").svg_data_uri(scale=8, border=3)}

    def tunnel_changed(self, state: str, url: str) -> None:
        self.tunnel = state
        if url:
            self.moved, self._last_url = self._last_url not in ("", url), url
        self.public_url = url
        for host in self.hosts:
            host.send({"type": "address", **self.address()})

    def info(self) -> dict:
        return {"stt": self.pipeline.recognizer.label, "translator": self.pipeline.translator.label,
                "features": {"voice_output": bool(self.voice), "transcript": False}}

    # Screens

    def segment(self, segment: Segment, lang: str | None) -> None:
        for connection in self.phones.values():
            if lang is None or connection.person.reads(segment) == lang:
                if view := self.room.view(segment, connection.person):
                    if view["state"] == "retracted":
                        connection.send({"type": "segment_retracted", "event": view["event"], "id": view["id"]})
                    else:
                        connection.send({"type": "segment", **view})
                    self.speak(connection, segment, view)

    def speak(self, connection: Connection, segment: Segment, view: dict) -> None:
        """Only finished translations of what others said. The same language needs no voice: people hear it themselves."""
        reader, person = connection.reader, connection.person
        lang = person.reads(segment)
        if not reader:
            return
        if view["state"] == "retracted":
            reader.drop(segment.id)
        elif view["state"] == "committed" and view["text"] and not view.get("untranslated") and segment.lang != lang and view["speaker"] != person.id and lang in self.voice.languages:
            people = list(self.room.people)
            reader.add(segment.id, view["text"], lang, people.index(view["speaker"]) if view["speaker"] in people else 0)

    def listen(self, connection: Connection, on: bool, whole: bool = False) -> None:
        if connection.reader:
            connection.reader.stop()
        connection.reader = Reader(self.voice, connection.send, self.pipeline.echo, whole) if on and self.voice else None
        self.pipeline.echo.voice_on = any(c.reader for c in [connection, *self.phones.values()])

    def people(self) -> None:
        people = [p.public() for p in self.room.people.values()]
        for connection in [*self.phones.values(), *self.hosts]:
            connection.send({"type": "people", "people": people})

    def notice(self, person_id: str | None, code: str) -> None:
        for id_, connection in self.phones.items():
            if person_id in (None, id_):
                connection.send({"type": "notice", "code": code, "vars": {}})

    def status(self) -> None:
        for host in self.hosts:
            host.send({"type": "status", "problems": self.pipeline.problems})

    # People

    def set_mute(self, person: Person, muted: bool, by: str) -> None:
        refused = self.pipeline.set_mute(person, muted)
        if refused:
            self.notice(person.id, refused)
        if connection := self.phones.get(person.id):
            connection.send({"type": "mute_changed", "muted": person.muted, "by": by})
        self.people()

    def enter(self, connection: Connection, hello: dict) -> Person:
        person = self.room.resume(hello["resume_token"]) if "resume_token" in hello else None
        last_event = hello.get("last_event", 0) if person else 0
        if person:
            if old := self.phones.pop(person.id, None):
                old.send({"type": "error", "code": "replaced"})
                old.end()
            self.pipeline.set_lang(person, hello["lang"])
        else:
            if not clean_name(hello.get("name", "")):
                raise protocol.BadMessage("name_missing")
            before = set(self.room.people)
            person = self.room.join(hello.get("name", ""), hello["lang"], time.monotonic())
            for id_ in before - set(self.room.people):
                self.pipeline.gone(id_)
        connection.person = person
        self.pipeline.connected(person)
        connection.send({
            "type": "welcome", "protocol": protocol.VERSION, "you": person.public(), "resume_token": person.resume_token,
            "people": [p.public() for p in self.room.people.values()], "segments": self.room.missed(person, last_event),
            "event": self.room.event, "stt_down": bool(self.pipeline.problems["stt"]), **self.info(),
        })
        self.phones[person.id] = connection
        self.people()
        return person

    def lost(self, connection: Connection) -> None:
        person = connection.person
        if person and self.phones.get(person.id) is connection:
            del self.phones[person.id]
            self.room.away(person.id, time.monotonic())
            self.pipeline.disconnected(person)
            self.people()

    def left(self, connection: Connection) -> None:
        person = connection.person
        if self.phones.get(person.id) is connection:
            del self.phones[person.id]
            self.room.leave(person.id)
            self.pipeline.gone(person.id)
            self.people()

    def phone_message(self, connection: Connection, message: dict) -> None:
        person = connection.person
        match message["type"]:
            case "set_mute":
                self.set_mute(person, message["muted"], "you")
            case "set_lang":
                self.pipeline.set_lang(person, message["lang"])
                self.people()
            case "ping":
                connection.send({"type": "pong", "t": message["t"], "server_t": round(time.monotonic() * 1000)})
            case "mic_info":
                self.pipeline.crosstalk.other_microphone(person.id)
                log.info("microphone %s: %s", message.get("label_kind"), json.dumps(message.get("settings", {}))[:500])
            case "voice_info":  # the experiment with the iPhone's loudspeaker: technical values only
                known = {k: v if isinstance(v, (bool, int, float)) else str(v)[:20] for k, v in message["info"].items()
                         if k in ("mode", "session", "mic", "contexts", "ended", "seconds", "took", "volume", "muted", "safari", "error")}
                self.pipeline.timing(what="voice_info", person=person.id, **known)
                log.info("voice played: %s", json.dumps(known))
            case "listen":
                self.listen(connection, message["on"], message.get("whole", False))
            case "leave":
                self.left(connection)
                connection.end()

    # The host page

    def host_welcome(self) -> dict:
        return {"type": "welcome", "version": __version__, "ui_language": self.config.ui_language, "local_join_url": self.local_join_url, **self.address(),
                "languages": {c: lang.shown for c, lang in LANGUAGES.items()}, "people": [p.public() for p in self.room.people.values()],
                "problems": self.pipeline.problems, **self.info()}

    def host_message(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "mute" and (person := self.room.people.get(str(message.get("id")))):
            self.set_mute(person, True, "host")
        elif kind == "mute_all":
            for person in self.room.people.values():
                if not person.muted:
                    self.set_mute(person, True, "host")
        elif kind == "end":
            self.ended.set()

    async def close(self) -> None:
        for connection in [*self.phones.values(), *self.hosts]:
            connection.send({"type": "ended", "reason": "host"})
            connection.end()
        await self.pipeline.close()
        if self.voice:
            await self.voice.close()
        await asyncio.sleep(0.1)  # let the goodbyes out


def is_local(request: HTTPConnection) -> bool:
    """Asked on the host's own computer? Others on the network can claim any name, so look at where it comes from.
    Requests through a tunnel also come from this computer, so look at the name as well."""
    headers, host = request.headers, request.headers.get("host", "").rsplit(":", 1)[0]
    return request.client is not None and request.client.host == "127.0.0.1" and host in LOCAL_HOSTS and not any(h in headers for h in ("cf-ray", "cf-connecting-ip", "x-forwarded-for"))


def create_app(hub: Hub) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.hub = hub

    @app.middleware("http")
    async def headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.get("/j/{token}")
    async def join_page(token: str) -> Response:
        return FileResponse(STATIC / "join" / "index.html")

    @app.get("/api/room/{token}")
    async def room_info(token: str) -> Response:
        """What the join page tells people before they join."""
        if not same(token, hub.config.room_token):
            return JSONResponse({"code": "bad_room"}, 404)
        return JSONResponse({**hub.info(), "languages": {c: lang.shown for c, lang in LANGUAGES.items()}})

    @app.get("/host")
    async def host_page(request: Request) -> Response:
        if not is_local(request):
            return PlainTextResponse("Not found", 404)
        return FileResponse(STATIC / "host" / "index.html")

    @app.get("/api/healthz")
    async def healthz() -> dict:
        return {"ok": True, "version": __version__}

    @app.websocket("/api/ws-echo")
    async def ws_echo(ws: WebSocket) -> None:
        """For testing a tunnel before people use it. Knows nothing about the room, and stops soon."""
        await ws.accept()
        with contextlib.suppress(TimeoutError, WebSocketDisconnect, RuntimeError, KeyError):
            async with asyncio.timeout(10):
                for _ in range(20):
                    await ws.send_bytes(await ws.receive_bytes())
                await ws.close()

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    async def receive(connection: Connection, handle: Callable[[dict], None]) -> None:
        """Messages after the first, until the phone leaves or breaks a rule."""
        while True:
            raw = await asyncio.wait_for(connection.ws.receive(), SILENT_TIMEOUT)
            if raw["type"] == "websocket.disconnect":
                return
            if not connection.allowed():
                raise protocol.BadMessage("too_many")
            if (data := raw.get("bytes")) is not None:
                if frame := protocol.parse_frame(data):
                    hub.pipeline.audio(connection.person, frame.pcm, connection.clock.ours(frame.t_ms, time.monotonic()))
            elif message := protocol.parse(raw.get("text") or ""):
                handle(message)

    def origin_ok(ws: WebSocket) -> bool:
        origin = urlsplit(ws.headers.get("origin", ""))
        return f"{origin.scheme}://{origin.netloc}" in hub.origins()

    @app.websocket("/ws")
    async def phone(ws: WebSocket) -> None:
        if not origin_ok(ws):
            await ws.close(4403)
            return
        await ws.accept()
        connection = Connection(ws)
        writer = asyncio.create_task(connection.write())
        try:
            hello = protocol.parse(await asyncio.wait_for(ws.receive_text(), HELLO_TIMEOUT))
            if not hello or hello["type"] != "hello" or hello["protocol"] != protocol.VERSION:
                raise protocol.BadMessage("no_hello")
            if not same(hello["room_token"], hub.config.room_token):
                await asyncio.sleep(0.5)  # makes guessing slow
                raise protocol.BadMessage("bad_room")
            hub.enter(connection, hello)
            await receive(connection, lambda message: hub.phone_message(connection, message))
        except RoomFull:
            connection.send({"type": "error", "code": "room_full"})
        except protocol.BadMessage as error:
            connection.send({"type": "error", "code": str(error)})
        except (TimeoutError, WebSocketDisconnect, RuntimeError, KeyError):
            pass  # gone, or silent for too long
        finally:
            hub.listen(connection, False)
            hub.lost(connection)
            connection.end()
            await asyncio.wait({writer}, timeout=5)
            writer.cancel()

    @app.websocket("/ws/host")
    async def host(ws: WebSocket) -> None:
        if not origin_ok(ws) or not is_local(ws):
            await ws.close(4403)
            return
        await ws.accept()
        connection = Connection(ws)
        writer = asyncio.create_task(connection.write())
        try:
            first = json.loads(await asyncio.wait_for(ws.receive_text(), HELLO_TIMEOUT))
            if not isinstance(first, dict) or not same(str(first.get("key", "")), hub.config.host_key):
                await asyncio.sleep(0.5)
                connection.send({"type": "error", "code": "bad_key"})
                return
            connection.send(hub.host_welcome())
            hub.hosts.add(connection)
            while True:
                message = json.loads(await asyncio.wait_for(ws.receive_text(), SILENT_TIMEOUT))
                if isinstance(message, dict):
                    hub.host_message(message)
        except (TimeoutError, WebSocketDisconnect, RuntimeError, ValueError, KeyError):
            pass
        finally:
            hub.hosts.discard(connection)
            connection.end()
            await asyncio.wait({writer}, timeout=5)
            writer.cancel()

    return app
