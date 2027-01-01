# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""M0 throwaway: measure a /v1/audio/transcriptions server. Never merge this.

  python3 stt_bench.py fetch    --data DIR [--n 50]
  python3 stt_bench.py accuracy --data DIR --url http://127.0.0.1:8001/v1 --model M --out FILE
  python3 stt_bench.py live     --data DIR --url ... --model M --mics 1 --seconds 60 --out FILE

The key, if the server needs one, comes from the environment variable STT_KEY.
fetch takes public recordings with known text (google/fleurs, test split).
live plays recordings in real time and sends the sentence so far again and again, as docs/design.md 7.3 describes.
"""
import argparse, array, csv, io, json, os, pathlib, re, struct, sys, tarfile, threading, time, unicodedata
import urllib.request, uuid

RATE = 16000
LANGS = {"zh": "cmn_hans_cn", "ja": "ja_jp", "en": "en_us"}
FLEURS = "https://huggingface.co/datasets/google/fleurs/resolve/main/data"


def read_wav(raw):
    """Return 16-bit mono samples. Handles 16-bit and 32-bit float files."""
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(raw):
        tag, size = raw[pos:pos + 4], struct.unpack("<I", raw[pos + 4:pos + 8])[0]
        if tag == b"fmt ":
            fmt = struct.unpack("<HHIIHH", raw[pos + 8:pos + 24])
        elif tag == b"data":
            data = raw[pos + 8:pos + 8 + size]
        pos += 8 + size + size % 2
    kind, channels, rate, _, _, bits = fmt
    assert channels == 1 and rate == RATE, fmt
    if bits == 16:
        return array.array("h", data[:len(data) // 2 * 2])
    assert bits == 32 and kind in (3, 65534), fmt
    floats = array.array("f", data[:len(data) // 4 * 4])
    return array.array("h", (max(-32768, min(32767, int(x * 32767))) for x in floats))


def make_wav(pcm):
    body = pcm.tobytes()
    return (b"RIFF" + struct.pack("<I", 36 + len(body)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16) + b"data" + struct.pack("<I", len(body)) + body)


def fetch(a):
    for lang, name in LANGS.items():
        out = pathlib.Path(a.data) / lang
        out.mkdir(parents=True, exist_ok=True)
        rows = urllib.request.urlopen(f"{FLEURS}/{name}/test.tsv", timeout=60).read().decode()
        text = {r[1]: (r[0], r[2]) for r in csv.reader(io.StringIO(rows), delimiter="\t", quoting=csv.QUOTE_NONE)}
        seen, items = set(), []
        with tarfile.open(fileobj=urllib.request.urlopen(f"{FLEURS}/{name}/audio/test.tar.gz", timeout=60), mode="r|gz") as tar:
            for member in tar:
                base = pathlib.PurePosixPath(member.name).name
                if not member.isfile() or base not in text or text[base][0] in seen:
                    continue
                pcm = read_wav(tar.extractfile(member).read())
                seen.add(text[base][0])
                fname = f"{len(items):03}.wav"
                (out / fname).write_bytes(make_wav(pcm))
                items.append({"file": fname, "text": text[base][1], "seconds": round(len(pcm) / RATE, 2)})
                if len(items) >= a.n:
                    break
        (out / "items.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        print(lang, len(items), "recordings", flush=True)


def load(data, lang):
    folder = pathlib.Path(data) / lang
    return [dict(i, lang=lang, pcm=read_wav((folder / i["file"]).read_bytes()))
            for i in json.loads((folder / "items.json").read_text(encoding="utf-8"))]


def transcribe(a, pcm, lang):
    edge = uuid.uuid4().hex
    fields = {"model": a.model, "language": lang, "temperature": "0", "response_format": "json"}
    body = b"".join(f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
    body += (f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
             f"Content-Type: audio/wav\r\n\r\n").encode() + make_wav(pcm) + f"\r\n--{edge}--\r\n".encode()
    headers = {"Content-Type": f"multipart/form-data; boundary={edge}"}
    if os.environ.get("STT_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["STT_KEY"]
    request = urllib.request.Request(a.url.rstrip("/") + "/audio/transcriptions", body, headers)
    return json.load(urllib.request.urlopen(request, timeout=60))["text"]


def units(text, lang):
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(" " if unicodedata.category(c)[0] in "PSZC" and c != "'" else c for c in text)
    return text.split() if lang == "en" else list(re.sub(r"\s", "", text))


def edits(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def pct(values, p):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(len(values) * p))], 3) if values else None


def spread(values):
    return {"n": len(values), "median": pct(values, .5), "p95": pct(values, .95), "max": pct(values, 1)}


def save(a, result):
    pathlib.Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "items"}, ensure_ascii=False, indent=1))


def accuracy(a):
    """One sentence at a time: error rate (words for en, characters for zh and ja) and time for a whole sentence."""
    result = {"mode": "accuracy", "model": a.model, "languages": {}, "items": []}
    transcribe(a, load(a.data, "en")[0]["pcm"], "en")  # the first call is slower; don't count it
    for lang in a.langs.split(","):
        wrong = total = 0
        times = []
        for item in load(a.data, lang):
            start = time.perf_counter()
            text = transcribe(a, item["pcm"], lang)
            times.append(time.perf_counter() - start)
            ref = units(item["text"], lang)
            e = edits(ref, units(text, lang))
            wrong, total = wrong + e, total + len(ref)
            result["items"].append({"lang": lang, "file": item["file"], "errors": e, "length": len(ref), "expected": item["text"], "got": text})
        result["languages"][lang] = {"error_rate_percent": round(100 * wrong / total, 1), "call_seconds": spread(times)}
    save(a, result)


def onset(pcm):
    """First 20 ms block that is clearly louder than the quietest part. Rough, but the same for every provider."""
    size = RATE // 50
    loud = [sum(abs(x) for x in pcm[i:i + size]) / size for i in range(0, len(pcm) - size, size)]
    limit = max(loud) * 0.1
    first = next(i for i, x in enumerate(loud) if x > limit)
    last = len(loud) - next(i for i, x in enumerate(reversed(loud)) if x > limit)
    return first * size, last * size


def live(a):
    queue = [i for group in zip(*(load(a.data, l) for l in a.langs.split(","))) for i in group]
    transcribe(a, queue[0]["pcm"], queue[0]["lang"])
    lock, stop = threading.Lock(), time.perf_counter() + a.seconds
    first, lag, calls, final, rows, failed = [], [], [], [], [], []

    def mic():
        while time.perf_counter() < stop:
            with lock:
                if not queue:
                    return
                item = queue.pop(0)
            begin, end = onset(item["pcm"])
            pcm = item["pcm"][begin:end]
            length, t0 = len(pcm) / RATE, time.perf_counter()
            got_first, next_at, previous = None, a.interval, 0
            try:
                while True:
                    now = time.perf_counter() - t0
                    if now >= length:
                        break
                    if now < next_at:
                        time.sleep(min(next_at, length) - now)
                        continue
                    sent = time.perf_counter() - t0
                    text = transcribe(a, pcm[:int(sent * RATE)], item["lang"])
                    done = time.perf_counter() - t0
                    with lock:
                        calls.append(done - sent)
                        # the oldest sound in this update had waited since the previous update was sent
                        lag.append(done - previous)
                    if text.strip() and got_first is None:
                        got_first = done
                    previous, next_at = sent, max(sent + a.interval, done)
                done_speaking = time.perf_counter() - t0
                text = transcribe(a, pcm, item["lang"])
                with lock:
                    final.append(time.perf_counter() - t0 - length)
                    if got_first is not None:
                        first.append(got_first)
                    rows.append({"lang": item["lang"], "file": item["file"], "seconds": round(length, 2),
                                 "first": got_first, "late_start_of_final": done_speaking - length, "got": text})
            except Exception as error:
                with lock:
                    failed.append(repr(error)[:200])

    threads = [threading.Thread(target=mic) for _ in range(a.mics)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    save(a, {"mode": "live", "model": a.model, "mics": a.mics, "interval": a.interval, "sentences": len(rows), "failed": failed,
             "first_text_after_speech_starts": spread(first), "interim_call": spread(calls), "worst_sound_to_text": spread(lag),
             "final_text_after_speech_ends_without_endpoint_wait": spread(final), "items": rows})


p = argparse.ArgumentParser()
p.add_argument("mode", choices=["fetch", "accuracy", "live"])
p.add_argument("--data", required=True)
p.add_argument("--n", type=int, default=50)
p.add_argument("--url", default="http://127.0.0.1:8001/v1")
p.add_argument("--model")
p.add_argument("--langs", default="zh,ja,en")
p.add_argument("--mics", type=int, default=1)
p.add_argument("--interval", type=float, default=0.5)
p.add_argument("--seconds", type=float, default=60)
p.add_argument("--out", default="result.json")
if __name__ == "__main__":
    args = p.parse_args()
    sys.exit({"fetch": fetch, "accuracy": accuracy, "live": live}[args.mode](args))
