import asyncio
import base64
import json
import logging
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

import anthropic
import pytest
import websockets

from ai_live_interpreter.stt import base as stt
from ai_live_interpreter.stt.elevenlabs import ElevenLabs
from ai_live_interpreter.translate import base as mt
from ai_live_interpreter.translate.anthropic import Claude

KEY = "secret-key"


@asynccontextmanager
async def elevenlabs(script, refuse=None):
    """`script(ws, message)` answers each message. Remembers what was asked."""
    asked = {}

    def check(connection, request):
        asked.update(key=request.headers.get("xi-api-key"), query=parse_qs(urlsplit(request.path).query))
        if refuse:
            return connection.respond(refuse, "no")

    async def serve(ws):
        await ws.send(json.dumps({"message_type": "session_started", "session_id": "x", "config": {}}))
        async for raw in ws:
            await script(ws, json.loads(raw))

    async with websockets.serve(serve, "127.0.0.1", 0, process_request=check) as server:
        yield ElevenLabs(KEY, f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/rt"), asked


def test_elevenlabs_sentence():
    async def script(ws, message):
        assert message["message_type"] == "input_audio_chunk" and message["sample_rate"] == 16000
        if message["commit"]:
            await ws.send(json.dumps({"message_type": "committed_transcript", "text": "你好。"}))
        else:
            assert base64.b64decode(message["audio_base_64"]) == b"\1\0" * 8
            for text in ("", "你"):
                await ws.send(json.dumps({"message_type": "partial_transcript", "text": text}))
            await ws.send(json.dumps({"message_type": "something_new"}))

    async def go():
        async with elevenlabs(script) as (recognizer, asked):
            stream = await recognizer.open("zh-TW")
            await stream.feed(b"\1\0" * 8)
            await stream.commit()
            heard = []
            async for event in stream.events():
                heard.append(event)
                if event.final:
                    break
            await stream.close()
            assert heard == [stt.Heard("你", False), stt.Heard("你好。", True)]
            assert asked["key"] == KEY
            assert asked["query"] == {"model_id": ["scribe_v3_live"], "audio_format": ["pcm_16000"], "commit_strategy": ["manual"], "language_code": ["zh"]}

    asyncio.run(go())


@pytest.mark.parametrize("sent, kind", [
    ("auth_error", stt.KEY_REFUSED), ("quota_exceeded", stt.QUOTA), ("rate_limited", stt.BUSY), ("queue_overflow", stt.BUSY),
    ("transcriber_error", stt.UNAVAILABLE), ("error", stt.UNAVAILABLE), ("insufficient_audio_activity", None), ("session_time_limit_exceeded", None),
])
def test_elevenlabs_errors(sent, kind, caplog):
    async def script(ws, message):
        await ws.send(json.dumps({"message_type": sent, "error": "something with " + KEY}))

    async def go():
        async with elevenlabs(script) as (recognizer, _):
            stream = await recognizer.open("en")
            await stream.feed(b"\0\0")
            got = None
            try:
                assert [e async for e in stream.events()] == []
            except stt.SttError as error:
                got = error.kind
            await stream.close()
            assert got == kind

    asyncio.run(go())
    assert KEY not in caplog.text


@pytest.mark.parametrize("status, kind", [(401, stt.KEY_REFUSED), (403, stt.KEY_REFUSED), (402, stt.QUOTA), (429, stt.BUSY), (500, stt.UNAVAILABLE)])
def test_elevenlabs_refuses(status, kind):
    async def go():
        async with elevenlabs(None, refuse=status) as (recognizer, _):
            with pytest.raises(stt.SttError) as caught:
                await recognizer.open("en")
            assert caught.value.kind == kind

    asyncio.run(go())


def test_elevenlabs_cannot_be_reached():
    async def go():
        with pytest.raises(stt.SttError) as caught:
            await ElevenLabs(KEY, "ws://127.0.0.1:9").open("en")
        assert caught.value.kind == stt.UNAVAILABLE

    asyncio.run(go())


@asynccontextmanager
async def claude_api(status=200, pieces=(), stop="end_turn", body=None):
    asked = {}

    async def serve(reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        length = next(int(line.split(":")[1]) for line in head.splitlines() if line.lower().startswith("content-length:"))
        asked.update(head=head.lower(), body=json.loads(await reader.readexactly(length)))
        if status != 200:
            answer = json.dumps(body or {"type": "error", "error": {"type": "x", "message": "no"}}).encode()
            kind = "application/json"
        else:
            usage = {"input_tokens": 1, "output_tokens": 1}
            events = [{"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "x", "content": [],
                                                            "stop_reason": None, "stop_sequence": None, "usage": usage}},
                      {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                      *({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": p}} for p in pieces),
                      {"type": "content_block_stop", "index": 0},
                      {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": usage}, {"type": "message_stop"}]
            answer, kind = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode(), "text/event-stream"
        writer.write(f"HTTP/1.1 {status} x\r\ncontent-type: {kind}\r\ncontent-length: {len(answer)}\r\nconnection: close\r\n\r\n".encode() + answer)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    async with server:
        client = anthropic.AsyncAnthropic(api_key=KEY, max_retries=0, base_url=f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
        translator = Claude(KEY, "claude-haiku-5-5", client)
        try:
            yield translator, asked
        finally:
            await translator.close()


JOB = mt.Job("你好", "zh-TW", "en", True, [("p1", "早安")])


def test_claude_streams():
    async def go():
        async with claude_api(pieces=["Hel", "lo"]) as (claude, asked):
            assert [p async for p in claude.translate(JOB)] == ["Hel", "lo"]
            body = asked["body"]
            assert body["model"] == "claude-haiku-5-5" and body["thinking"] == {"type": "disabled"} and body["output_config"] == {"effort": "low"}
            assert not {"temperature", "top_p", "top_k", "tools"} & body.keys() and body["stream"] is True
            assert "<speech>你好</speech>" in body["messages"][0]["content"] and "English" in body["system"]

    asyncio.run(go())


@pytest.mark.parametrize("answer, kind", [
    ({"status": 401}, mt.KEY_REFUSED), ({"status": 403}, mt.KEY_REFUSED), ({"status": 429}, mt.BUSY), ({"status": 529}, mt.BUSY), ({"status": 500}, mt.UNAVAILABLE),
    ({"status": 400, "body": {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low"}}}, mt.QUOTA),
    ({"pieces": ["x"], "stop": "refusal"}, mt.REFUSED), ({"pieces": ["x"], "stop": "max_tokens"}, mt.REFUSED),
])
def test_claude_errors(answer, kind, caplog):
    caplog.set_level(logging.DEBUG, "ai_live_interpreter")

    async def go():
        async with claude_api(**answer) as (claude, _):
            with pytest.raises(mt.TranslateError) as caught:
                async for _ in claude.translate(JOB):
                    pass
            assert caught.value.kind == kind

    asyncio.run(go())
    assert KEY not in caplog.text and "你好" not in caplog.text
