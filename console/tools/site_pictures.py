"""Takes the website's pictures from the real pages: Core with a written conversation, and the console with a stand-in for Core. No keys.

  uv run --directory console --with playwright --with pillow tools/site_pictures.py [FOLDER]

FOLDER is normally site/img. Names, addresses and keys in the pictures are invented.
"""
import asyncio, io, json, os, pathlib, sys, tempfile, threading, time

import uvicorn
from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "console/tests"))
from ai_live_interpreter.__main__ import make_server
from ai_live_interpreter.config import Config
from ai_live_interpreter.server import Hub, create_app as create_core
from ai_live_interpreter.stt.base import Heard
from ai_live_interpreter.timing import Timing
from ai_live_interpreter_console.app import create_app
from ai_live_interpreter_console.cloudflared import Downloader
from ai_live_interpreter_console.files import Store, data_dir
from ai_live_interpreter_console.session import Session
from conftest import FAKE

OUT = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "site/img"
ADDRESS = "https://talk.example.com"
PEOPLE = {"zh-TW": "美玲", "ja": "健太", "en": "Emma"}
TALK = [  # who speaks, and the same in the three languages; the last one is still being said
    {"zh-TW": "早安！我們先確認展覽的時間。", "en": "Good morning! Let's first confirm the exhibition times.", "ja": "おはようございます！まず展示の時間を確認しましょう。"},
    {"ja": "会場は朝九時に開きます。", "zh-TW": "會場早上九點開門。", "en": "The venue opens at nine in the morning."},
    {"en": "I can bring the posters at half past eight.", "zh-TW": "我可以在八點半把海報帶過去。", "ja": "八時半にポスターを持っていけます。"},
    {"zh-TW": "太好了，那我們八點半在門口見。", "en": "Great, then let's meet at the entrance at half past eight.", "ja": "よかった、では八時半に入口で会いましょう。"},
    {"ja": "駐車場は建物の裏に", "zh-TW": "停車場在建築物的後面", "en": "The parking lot is behind the building"},
]
WORDS = {next(iter(said.values())): said for said in TALK}
begun = threading.Event()


class Stream:
    def __init__(self, lang): self.lang = lang
    async def feed(self, pcm): ...
    async def commit(self): ...
    async def close(self): ...

    async def events(self):
        while not begun.is_set():
            await asyncio.sleep(0.05)
        for turn, said in enumerate(TALK):
            await asyncio.sleep(0.9)
            if next(iter(said)) == self.lang:
                yield Heard(said[self.lang], turn < len(TALK) - 1)
        await asyncio.sleep(3600)


class Recognizer:
    label, needs_audio = "ElevenLabs", False
    async def open(self, lang): return Stream(lang)
    async def check(self): ...


class Translator:
    label = "Claude"
    async def close(self): ...

    async def translate(self, job):
        yield WORDS[job.text][job.target]


class Found(Downloader):
    def state(self): return {"state": "idle", "found": True}


def serve(server):
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)


config = Config(port=8766, fixed_url=ADDRESS, room_token="k7Qm2xVbT9")
hub = Hub(config, Recognizer(), Translator(), Timing(None))
hub.tunnel_changed("ready", ADDRESS)
core = make_server(create_core(hub))
core.config.port = config.port
serve(core)

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary, sync_playwright() as p:
    folder = data_dir(temporary)
    ready = {"version": "1", "port": 8000, "host_url": "http://localhost:8000/host?key=s", "join_url": f"{ADDRESS}/j/{config.room_token}"}
    (folder / "fake.json").write_text(json.dumps({"lines": [
        [0, f"READY_JSON {json.dumps(ready)}"], [0, f'TUNNEL_JSON {json.dumps({"tunnel": "named", "state": "ready", "join_url": ready["join_url"]})}']], "check": {}}))
    session = Session(Store(folder), FAKE)
    session.store.set_values({"elevenlabs_key": "invented", "anthropic_key": "invented"})
    session.store.change({"tunnel": "named", "tunnel_config": "/Users/emma/.cloudflared/my-tunnel.yml", "tunnel_address": ADDRESS})
    serve(uvicorn.Server(uvicorn.Config(create_app(folder, 8498, session, Found(folder)), port=8498, log_level="warning", lifespan="off")))
    browser = p.chromium.launch(channel="chrome", args=["--autoplay-policy=no-user-gesture-required"])

    def page(locale, width, height):
        context = browser.new_context(viewport={"width": width, "height": height}, locale=locale, device_scale_factor=2)
        context.add_init_script(path=ROOT / "tools/fake_microphones.js")
        return context.new_page()

    def shot(what, language, name):
        path = OUT / language / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.open(io.BytesIO(what.screenshot())).convert("RGB").quantize(128).save(path, optimize=True)
        print(path, path.stat().st_size // 1024, "KB")

    phones = {}
    for code, name in PEOPLE.items():
        phones[code] = phone = page(code, 390, 700)
        phone.goto(f"http://localhost:8766/j/{config.room_token}")
        phone.fill("#name", name)
        phone.evaluate("document.activeElement.blur()")
        if code != "ja":
            shot(phone, code, "phone-join")
        phone.click("#join")
        expect(phone.locator("#mute-state")).to_be_visible()
    host = page("en", 1200, 800)
    host.goto(f"http://localhost:8766/host?key={config.host_key}")
    expect(host.locator("#people li")).to_have_count(3)
    begun.set()
    for code, phone in phones.items():
        phone.get_by_text(TALK[-1][code]).first.wait_for(timeout=15000)
    for code, phone in phones.items():
        shot(phone, ".", f"phone-{code}")
    for language in ("en", "zh-TW"):
        if host.locator("html").get_attribute("lang") != language:
            host.click("#other")
            expect(host.locator("html")).to_have_attribute("lang", language)
        shot(host, language, "host")

    console = page("en", 1040, 560)
    console.goto("http://127.0.0.1:8498/")
    console.add_style_tag(content=".version { visibility: hidden }")  # would soon be out of date
    for language in ("en", "zh-TW"):
        console.locator(".lang select").select_option(language)
        expect(console.locator("html")).to_have_attribute("lang", language)
        console.click("[data-area=session]")
        shot(console, language, "console-start")
        console.click("#start")
        expect(console.locator("#open-host")).to_be_visible()
        expect(console.locator("#join-url")).to_have_value(ready["join_url"])
        shot(console, language, "console-running")
        console.click("#stop")
        expect(console.locator("#start")).to_be_visible(timeout=10000)
        console.click("[data-area=settings]")
        console.set_viewport_size({"width": 1040, "height": 740})
        console.evaluate("window.scrollTo(0, 0)")
        shot(console, language, "console-settings")
        console.locator("#tunnel").scroll_into_view_if_needed()
        console.evaluate("document.querySelector('#tunnel').scrollIntoView()")
        shot(console, language, "console-tunnel")
        console.set_viewport_size({"width": 1040, "height": 560})
