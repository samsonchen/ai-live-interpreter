"""Local servers, played by a small web server of our own."""

import array
import asyncio
import io
import logging
import math
import random
import wave
from contextlib import asynccontextmanager

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ai_live_interpreter.config import Config
from ai_live_interpreter.local_server import LocalProblem, find_model
from ai_live_interpreter.stt import base as stt
from ai_live_interpreter.stt.local import LocalRecognizer
from ai_live_interpreter.stt.voicing import Voicing
from ai_live_interpreter.translate import base as mt
from ai_live_interpreter.translate.local import LocalTranslator

KEY = "secret-key"
SECOND = array.array("h", [int(4000 * math.sin(i * 0.05)) for i in range(16000)]).tobytes()  # 127 repetitions a second, like a voice
JOB = mt.Job("你好", "zh-TW", "en", True, [("p1", "早安")])


@asynccontextmanager
async def server(status=200, hear=None, chat=(), key="", models=("one",)):
    """`hear(seconds, language)` returns the text; `chat` are the lines of an answer. Yields the address and what was asked."""
    app, asked = FastAPI(), []

    @app.middleware("http")
    async def check(request: Request, call_next):
        asked.append({"path": request.url.path, "auth": request.headers.get("authorization")})
        if status != 200 or (key and request.headers.get("authorization") != f"Bearer {key}"):
            return JSONResponse({"error": "something with " + KEY}, 401 if status == 200 else status)
        return await call_next(request)

    @app.get("/v1/models")
    async def _():
        return {"data": [{"id": m} for m in models]}

    @app.post("/v1/audio/transcriptions")
    async def _(request: Request):
        from email.parser import BytesParser

        raw = await request.body()
        parts = BytesParser().parsebytes(b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n" + raw).get_payload()
        fields = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in parts}
        sound = wave.open(io.BytesIO(fields.pop("file")))
        assert (sound.getframerate(), sound.getnchannels(), sound.getsampwidth()) == (16000, 1, 2)
        asked[-1].update({k: v.decode() for k, v in fields.items()}, seconds=sound.getnframes() / 16000)
        text = await hear(asked[-1]["seconds"], asked[-1].get("language"))
        return {"text": text} if isinstance(text, str) else JSONResponse({}, text)

    @app.post("/v1/chat/completions")
    async def _(request: Request):
        body = await request.json()
        asked[-1]["body"] = body
        if chat == "strict" and "chat_template_kwargs" in body:
            return JSONResponse({"error": "unknown field"}, 400)
        lines = ['{"choices":[{"delta":{"content":"Hi"},"finish_reason":"stop"}]}'] if chat == "strict" else chat
        return StreamingResponse(iter(f"data: {line}\n\n" for line in lines), media_type="text/event-stream")

    web = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error", lifespan="off"))
    web.install_signal_handlers = lambda: None
    running = asyncio.create_task(web.serve())
    while not web.started:
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{web.servers[0].sockets[0].getsockname()[1]}", asked
    finally:
        web.should_exit = web.force_exit = True  # some answers are still being waited for
        await running


async def until_final(stream, finals=1):
    heard = []
    async with asyncio.timeout(5):
        async for event in stream.events():
            heard.append(event)
            if event.final and sum(e.final for e in heard) == finals:
                return heard


def test_sentence_so_far_and_then_all_of_it():
    told = []

    async def hear(seconds, language):
        told.append((seconds, language))
        return " 你好 " if seconds < 2 else "你好嗎" if seconds < 3 else "你好嗎？"

    async def go():
        async with server(hear=hear) as (url, asked):
            stream = await LocalRecognizer(url, "", "one").open("zh-TW")

            async def speak():
                for _ in range(4):
                    await stream.feed(SECOND[:8000])
                    await asyncio.sleep(0.03)
                await stream.feed(SECOND)
                await asyncio.sleep(0.1)
                await stream.feed(SECOND)
                await asyncio.sleep(0.1)
                await stream.commit()

            speaking = asyncio.create_task(speak())
            heard = await until_final(stream)
            await speaking, await stream.close()
            assert heard == [stt.Heard("你好", False), stt.Heard("你好嗎", False), stt.Heard("你好嗎？", False), stt.Heard("你好嗎？", True)]
            calls = [a["seconds"] for a in asked]
            assert calls == [0.5, 1, 2, 3, 3] and {a["auth"] for a in asked} == {None}
            assert told == [(0.5, "zh"), (1, "zh"), (2, "zh"), (3, None), (3, None)]  # all of it: without the language
            assert asked[0]["model"] == "one" and asked[0]["temperature"] == "0"

    asyncio.run(go())


def test_noise_is_never_sent():
    async def go():
        async with server(hear=None) as (url, asked):
            stream = await LocalRecognizer(url, "", "one").open("en")
            noise = random.Random(1)
            await stream.feed(array.array("h", [int(noise.gauss(0, 900)) for _ in range(48000)]).tobytes()), await stream.feed(bytes(32000))
            await stream.commit()
            assert await until_final(stream) == [stt.Heard("", True)] and asked == []

    asyncio.run(go())


@pytest.mark.parametrize("text, kept", [("嗯。", False), ("嗯，嗯。", False), ("Um.", False), ("Mm.", False), ("Hmm...", False), ("Uh, um", False),
                                        ("嗯，好的。", True), ("はい。", True), ("Okay.", True), ("Oh.", True), ("對。", True), ("Umm, yes", True)])
def test_sounds_that_say_nothing(text, kept):
    async def hear(seconds, language):
        return text

    async def go():
        async with server(hear=hear) as (url, _):
            stream = await LocalRecognizer(url, "", "one").open("en")
            await stream.feed(SECOND), await stream.commit()
            assert await until_final(stream) == [stt.Heard(text if kept else "", True)]

    asyncio.run(go())


def test_voice_in_small_pieces_and_with_noise():
    noise = random.Random(1)
    sound = array.array("h", [int(v + noise.gauss(0, 800)) for v in array.array("h", SECOND)]).tobytes()
    voice = Voicing()
    found = [voice.feed(sound[i : i + 333]) for i in range(0, len(sound), 333)]
    assert not found[5] and found[-1] and voice.feed(b"")


def test_final_does_not_wait_for_the_sentence_so_far():
    """The next sentence may already be running; the answers stay in order."""
    async def hear(seconds, language):
        await asyncio.sleep({1: 30, 1.5: 0.3, 0.5: 0}[seconds])
        return f"{seconds}"

    async def go():
        async with server(hear=hear) as (url, asked):
            stream = await LocalRecognizer(url, "", "one").open("en")
            await stream.feed(SECOND)
            listening = asyncio.create_task(until_final(stream, 2))
            await asyncio.sleep(0.1)
            await stream.feed(SECOND[:16000]), await stream.commit()
            await stream.feed(SECOND[:16000]), await stream.commit()
            assert await listening == [stt.Heard("1.5", True), stt.Heard("0.5", True)]

    asyncio.run(go())


def test_sound_that_the_server_cannot_use_keeps_the_text_so_far():
    async def hear(seconds, language):
        return "so far" if seconds == 1 else 400

    async def go():
        async with server(hear=hear) as (url, _):
            stream = await LocalRecognizer(url, "", "one").open("en")
            await stream.feed(SECOND)
            listening = asyncio.create_task(until_final(stream))
            await asyncio.sleep(0.1)
            await stream.feed(b"\0\0"), await stream.commit()
            assert await listening == [stt.Heard("so far", False), stt.Heard("so far", True)]

    asyncio.run(go())


@pytest.mark.parametrize("status, kind", [(401, stt.KEY_REFUSED), (429, stt.BUSY), (404, stt.UNAVAILABLE), (500, stt.UNAVAILABLE)])
@pytest.mark.parametrize("over", [True, False])
def test_recognition_errors(status, kind, over, caplog):
    async def go():
        async with server(status) as (url, _):
            stream = await LocalRecognizer(url, KEY, "one").open("en")
            await stream.feed(SECOND)
            if over:
                await stream.commit()
            with pytest.raises(stt.SttError) as caught:
                await until_final(stream)
            await stream.close()
            assert caught.value.kind == kind

    asyncio.run(go())
    assert KEY not in caplog.text


@pytest.mark.parametrize("key", ["", KEY])
def test_translation(key):
    lines = ['{"choices":[{"delta":{"role":"assistant","content":""}}]}', '{"choices":[{"delta":{"reasoning_content":"hm"}}]}',
             '{"choices":[{"delta":{"content":"Hel"}}]}', '{"choices":[{"delta":{"content":"lo"}}]}',
             '{"choices":[{"delta":{},"finish_reason":"stop"}]}', '{"choices":[],"usage":{}}', "[DONE]"]

    async def go():
        async with server(chat=lines, key=key) as (url, asked):
            translator = LocalTranslator(url + "/v1/", key, "one")
            assert [p async for p in translator.translate(JOB)] == ["Hel", "lo"]
            await translator.close()
            body = asked[0]["body"]
            assert body["model"] == "one" and body["stream"] and body["chat_template_kwargs"] == {"enable_thinking": False}
            assert "English" in body["messages"][0]["content"] and "<speech>你好</speech>" in body["messages"][1]["content"]
            assert asked[0]["auth"] == (f"Bearer {key}" if key else None)

    asyncio.run(go())


def test_server_that_does_not_know_the_thinking_option():
    async def go():
        async with server(chat="strict") as (url, asked):
            translator = LocalTranslator(url, "", "one")
            for _ in range(2):
                assert [p async for p in translator.translate(JOB)] == ["Hi"]
            await translator.close()
            assert ["chat_template_kwargs" in a["body"] for a in asked] == [True, False, False]

    asyncio.run(go())


@pytest.mark.parametrize("answer, kind", [
    ({"status": 401}, mt.KEY_REFUSED), ({"status": 503}, mt.BUSY), ({"status": 400}, mt.UNAVAILABLE), ({"chat": ["{"]}, mt.UNAVAILABLE),
    ({"chat": ['{"choices":[{"delta":{"content":"x"},"finish_reason":"length"}]}']}, mt.REFUSED),
    ({"chat": ['{"choices":[{"delta":{"content":"x"}}]}']}, mt.UNAVAILABLE),
])
def test_translation_errors(answer, kind, caplog):
    caplog.set_level(logging.DEBUG, "ai_live_interpreter")

    async def go():
        async with server(**answer) as (url, _):
            translator = LocalTranslator(url, KEY, "one")
            with pytest.raises(mt.TranslateError) as caught:
                async for _ in translator.translate(JOB):
                    pass
            await translator.close()
            assert caught.value.kind == kind

    asyncio.run(go())
    assert KEY not in caplog.text and "你好" not in caplog.text


def test_check_before_the_start():
    async def go():
        async def problem(url, key="", model=""):
            with pytest.raises(LocalProblem) as caught:
                await find_model("translation", url, key, model, "X_LLM")
            return str(caught.value)

        async with server(key=KEY, models=("a", "b")) as (url, _):
            assert await find_model("translation", url, KEY, "b", "X_LLM") == "b"
            assert "several models" in await problem(url, KEY) and "a, b" in await problem(url, KEY, "c")
            assert "without a key" in await problem(url)
            wrong = await problem(url, "wrong-" + KEY)
            assert "refused the key" in wrong and KEY not in wrong
        async with server() as (url, _):
            assert await find_model("translation", url + "/v1", "", "", "X_LLM") == "one"
        async with server(404) as (url, _):
            assert "not an OpenAI-compatible server" in await problem(url)
        assert "doesn't answer" in await problem("http://127.0.0.1:9") and "must look like" in await problem("192.168.1.20:8001")

    asyncio.run(go())


def test_settings():
    names = {"AI_INTERPRETER_LOCAL_STT_BASE_URL": "http://a", "AI_INTERPRETER_LOCAL_LLM_BASE_URL": "http://b", "AI_INTERPRETER_LOCAL_LLM_API_KEY": KEY}
    config = Config(stt="local", translator="local").read_environment(names)
    assert LocalRecognizer("http://a", "", "Qwen/Qwen3-ASR-1.7B").label == "Qwen3-ASR-1.7B (local)"
    assert config.missing_keys() == [] and config.local_llm.key == KEY and KEY not in repr(config) and not config.local_stt.key
    assert Config(stt="local", translator="local").missing_keys() == ["AI_INTERPRETER_LOCAL_STT_BASE_URL", "AI_INTERPRETER_LOCAL_LLM_BASE_URL"]
