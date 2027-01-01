# /// script
# requires-python = ">=3.10"
# dependencies = ["websockets>=14"]
# ///
"""M0 throwaway: measure ElevenLabs live recognition on the recordings stt_bench.py fetched. Never merge this.

  uv run spike/eleven_bench.py --data DIR --n 5 --streams 3 --commit vad --out FILE

Costs money: every second streamed is billed. The key comes from ELEVENLABS_API_KEY, or from
AI_INTERPRETER_STT_API_KEY in .env; it is never printed.
Each recording is trimmed to its speech like in stt_bench.py live, played in real time, and followed by silence.
"""
import argparse, asyncio, base64, json, os, pathlib, sys, time, urllib.parse
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import stt_bench as b
import websockets

URL = "wss://api.elevenlabs.io/v1/speech-to-text/realtime?"


def key():
    if os.environ.get("ELEVENLABS_API_KEY"):
        return os.environ["ELEVENLABS_API_KEY"]
    env = pathlib.Path(__file__).parent.parent / ".env"
    for line in env.read_text(encoding="utf-8").splitlines() if env.exists() else []:
        if line.startswith("AI_INTERPRETER_STT_API_KEY=") and line.split("=", 1)[1].split("#")[0].strip():
            return line.split("=", 1)[1].split("#")[0].strip().strip("\"'")
    sys.exit("No key. Put AI_INTERPRETER_STT_API_KEY=... in .env")


async def one(a, secret, item):
    begin, end = b.onset(item["pcm"])
    pcm = item["pcm"][begin:end]
    length, step = len(pcm) / b.RATE, b.RATE // 10
    query = {"model_id": a.model, "audio_format": "pcm_16000", "commit_strategy": a.commit}
    if a.silence:
        query["vad_silence_threshold_secs"] = a.silence
    if a.language == "fixed":
        query["language_code"] = item["lang"]
    else:
        query["include_language_detection"] = "true"
    connect = time.perf_counter()
    async with websockets.connect(a.url + urllib.parse.urlencode(query), additional_headers={"xi-api-key": secret}) as ws:
        hello = json.loads(await asyncio.wait_for(ws.recv(), 15))
        if hello["message_type"] != "session_started":
            raise RuntimeError(hello["message_type"])
        connect = time.perf_counter() - connect
        t0, first, parts, last, langs, updates = time.perf_counter(), None, [], None, [], 0

        async def send():
            chunks = [pcm[i:i + step] for i in range(0, len(pcm), step)]
            silence = b.array.array("h", bytes(step * 2))
            total = len(chunks) + (0 if a.commit == "manual" else int(a.tail * 10))
            for i in range(total):
                await asyncio.sleep(max(0, t0 + (i + 1) * 0.1 - time.perf_counter()))  # a chunk exists only once it was spoken
                chunk = chunks[i] if i < len(chunks) else silence
                await ws.send(json.dumps({"message_type": "input_audio_chunk", "audio_base_64": base64.b64encode(chunk.tobytes()).decode(),
                                          "commit": a.commit == "manual" and i == total - 1, "sample_rate": b.RATE}))

        sender = asyncio.create_task(send())
        try:
            while True:
                left = t0 + length + a.tail + 1 - time.perf_counter()
                event = json.loads(await asyncio.wait_for(ws.recv(), max(0.01, left)))
                kind, now = event["message_type"], time.perf_counter() - t0
                if kind == "partial_transcript" and event["text"].strip():
                    updates += 1
                    first = first or now
                elif kind == "committed_transcript":
                    if event["text"].strip():
                        parts.append(event["text"])
                        first, last = first or now, now
                    if a.commit == "manual":
                        break
                elif kind == "committed_transcript_with_timestamps":
                    langs.append(event.get("language_code"))
                elif "error" in event:
                    raise RuntimeError(kind)
        except asyncio.TimeoutError:
            pass
        await sender
    text = " ".join(parts)
    ref = b.units(item["text"], item["lang"])
    return {"lang": item["lang"], "file": item["file"], "seconds": round(length, 2), "connect": connect, "first": first, "updates": updates,
            "final": last - length if last else None, "segments": len(parts), "detected": langs,
            "errors": b.edits(ref, b.units(text, item["lang"])), "length": len(ref), "expected": item["text"], "got": text}


async def main(a):
    secret, rows, failed = key(), [], []
    todo = [i for group in zip(*(b.load(a.data, l)[:a.n] for l in a.langs.split(","))) for i in group]

    async def worker():
        while todo:
            item = todo.pop(0)
            try:
                rows.append(await one(a, secret, item))
            except Exception as error:
                failed.append(type(error).__name__ + ": " + str(error).replace(secret, "***")[:150])

    await asyncio.gather(*(worker() for _ in range(a.streams)))
    result = {"mode": "elevenlabs", "model": a.model, "commit": a.commit, "silence": a.silence, "language": a.language, "streams": a.streams, "failed": failed,
              "audio_minutes": round(sum(r["seconds"] for r in rows) / 60, 1), "connect": b.spread([r["connect"] for r in rows]),
              "first_text_after_speech_starts": b.spread([r["first"] for r in rows if r["first"]]),
              "final_text_after_speech_ends": b.spread([r["final"] for r in rows if r["final"] is not None]),
              "no_text": sum(not r["got"] for r in rows), "error_rate_percent": {}, "items": rows}
    for lang in a.langs.split(","):
        mine = [r for r in rows if r["lang"] == lang]
        if mine:
            result["error_rate_percent"][lang] = round(100 * sum(r["errors"] for r in mine) / sum(r["length"] for r in mine), 1)
    b.save(a, result)


p = argparse.ArgumentParser()
p.add_argument("--data", required=True)
p.add_argument("--langs", default="zh,ja,en")
p.add_argument("--n", type=int, default=5)
p.add_argument("--streams", type=int, default=3)
p.add_argument("--commit", choices=["vad", "manual"], default="vad")
p.add_argument("--language", choices=["fixed", "auto"], default="fixed")
p.add_argument("--silence", type=float, help="vad only: seconds of silence that end a sentence")
p.add_argument("--tail", type=float, default=3, help="seconds of silence after the speech")
p.add_argument("--model", default="scribe_v3_live")
p.add_argument("--url", default=URL)
p.add_argument("--out", required=True)
asyncio.run(main(p.parse_args()))
