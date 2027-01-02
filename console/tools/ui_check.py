"""Tries the page in a real Chrome, with a program that plays Core's part: no keys, nothing started for real.

  uv run --with playwright tools/ui_check.py [--shots DIR]
"""
import argparse, json, os, pathlib, sys, tempfile, threading, time

import uvicorn
from playwright.sync_api import expect, sync_playwright

os.environ["AI_LIVE_INTERPRETER_CONSOLE_LANG"] = "zh-TW"
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "tests"))
from ai_live_interpreter_console import desktop
from ai_live_interpreter_console.app import create_app
from ai_live_interpreter_console.cloudflared import Downloader
from ai_live_interpreter_console.files import Store, data_dir
from ai_live_interpreter_console.session import Session
from conftest import FAKE, READY, started
from test_tunnelzip import good

parser = argparse.ArgumentParser()
parser.add_argument("--shots", type=pathlib.Path)
parser.add_argument("--port", type=int, default=8499)
args = parser.parse_args()
TUNNEL = 'TUNNEL_JSON {"tunnel": "quick", "state": "ready", "join_url": "https://four-small-test-words.trycloudflare.com/j/abcdef"}'
STAGE = 'PROGRESS_JSON {"stage": "tunnel_testing", "tunnel": "quick", "attempt": 1, "attempts": 5}'
FILE = r"C:\Users\王小明\.cloudflared\my-tunnel.yml"


class Download(Downloader):
    now = {"state": "idle", "found": False}

    def state(self): return dict(self.now)

    def start(self): self.now = {"state": "busy", "done": 12e6, "total": 40e6, "found": False}


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary, sync_playwright() as p:
    folder = data_dir(temporary)

    def plan(lines=(), check=None, **more):
        (folder / "fake.json").write_text(json.dumps({"lines": [[0, x] if isinstance(x, str) else x for x in lines], "check": check or {}, **more}), encoding="utf-8")

    plan()
    session, download = Session(Store(folder), FAKE), Download(folder)
    home = pathlib.Path(temporary) / "home"
    cloudflared_folder = home / ".cloudflared"
    pathlib.Path.home = staticmethod(lambda: home)  # never the real .cloudflared
    desktop.choose_file = lambda title, kind=desktop.CONFIGS: str(good(pathlib.Path(temporary))) if kind is desktop.ZIPS else FILE
    server = uvicorn.Server(uvicorn.Config(create_app(folder, args.port, session, download), port=args.port, log_level="warning", lifespan="off"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    browser = p.chromium.launch(channel="chrome")
    problems = []
    page = browser.new_context(viewport={"width": 1280, "height": 860}, locale="en-US").new_page()
    page.set_default_timeout(8000)
    page.on("console", lambda m: problems.append(m.text) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    language = "zh-TW"

    def shot(name, full=False):
        if args.shots:
            args.shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=args.shots / f"{language}-{name}.png", full_page=full)

    def speak(code):
        global language
        page.locator(".lang select").select_option(code)
        expect(page.locator("html")).to_have_attribute("lang", code)
        language = code

    def both(name, full=False):
        for code in ("zh-TW", "en"):
            speak(code)
            shot(name, full)

    page.goto(f"http://127.0.0.1:{args.port}/")
    expect(page.locator("html")).to_have_attribute("lang", "zh-TW")  # the computer's language, not the browser's
    shot("1-first")
    expect(page.locator("#start")).to_be_disabled()
    both("2-first-start")
    print("ok  the language, and what is missing before the first start")

    page.click("#get-cloudflared")
    expect(page.locator("#cloudflared progress")).to_be_visible()
    shot("3-download")
    download.now = {"state": "idle", "found": True}
    expect(page.locator("#cloudflared")).to_have_count(0)
    print("ok  cloudflared")

    expect(page.locator("main .line button, main .line a")).to_have_count(0)  # changes are made in Settings only
    page.click("[data-area=settings]")
    plan(check={"stt": {"ok": False, "code": "key_refused", "text": "t"}, "translator": {"ok": True, "label": "Claude"}, "tunnel:8000":
                {"ok": False, "code": "config_port", "service": "http://localhost:8123", "text": "t"}, "tunnel:8123": {"ok": True, "label": "https://talk.example.com"}})
    page.fill("[name=elevenlabs_key]", "SECRET-ONE")
    page.click("#form-stt .test")
    expect(page.locator("#form-stt .notice.error")).to_contain_text("refused")
    shot("4-key-refused")
    page.fill("[name=anthropic_key]", "SECRET-TWO")
    page.click("#form-translator .test")
    expect(page.locator("#form-translator .notice.ok")).to_contain_text("Claude")
    assert "SECRET" not in page.content() and not any(i.input_value().startswith("SECRET") for i in page.locator("input").all())
    page.locator("#form-translator label.radio", has_text="My own server").click()
    page.fill("[name=llm_url]", "192.168.1.20:8001")
    page.click("#form-translator .primary")
    expect(page.locator("#page-message .toast.error")).to_contain_text("Address of the server")
    page.click(".toast-close")
    assert len(problems) == 1 and "400" in problems.pop()  # Chrome reports the refused address
    page.locator("#form-translator label.radio", has_text="Claude").click()  # what is wrong there doesn't matter any more
    page.click("#form-translator .primary")
    expect(page.locator("#form-translator .status-line.ok")).to_have_text("Saved")
    assert session.store.values()["llm_url"] == "" and session.store.settings["translator"] == "anthropic"
    assert session.store.values()["anthropic_key"] == "SECRET-TWO"  # an empty field doesn't remove the key
    page.locator("#form-tunnel label.radio", has_text="My own address").click()
    page.click("#choose-file")
    expect(page.locator("#form-tunnel .path")).to_have_text(FILE)
    expect(page.locator("#form-tunnel .status-line.ok")).to_contain_text("talk.example.com")
    both("5-settings", True)
    chosen, desktop.choose_file = desktop.choose_file, lambda *a: __file__
    page.click("#import-zip")
    expect(page.locator(".toast.error")).to_be_visible()
    desktop.choose_file = chosen
    page.click("#import-zip")
    expect(page.locator("#form-tunnel .path")).to_have_text(str(cloudflared_folder / "talk.yml"))
    expect(page.locator(".toast")).to_have_count(0)  # not the old error beside the success
    (cloudflared_folder / "talk.yml").write_text("mine")
    page.click("#import-zip")
    expect(page.locator("#replace")).to_contain_text("talk.yml")
    shot("5-replace")
    page.click("#replace-yes")
    expect(page.locator("#replace")).to_have_count(0)
    expect(page.locator("#form-tunnel .status-line.ok")).to_contain_text("talk.example.com")
    assert "credentials-file" in (cloudflared_folder / "talk.yml").read_text(encoding="utf-8")
    page.locator("#form-tunnel label.radio", has_text="Temporary address").click()
    page.click("#form-tunnel .primary")
    print("ok  settings: keys never come back, tests and their answers, the tunnel's file")

    page.click("[data-area=session]")
    plan(['PROBLEM_JSON {"code": "port_in_use", "text": "t", "port": 8000}'], exit=2)
    page.click("#start")
    expect(page.locator("#problem")).to_contain_text("8000")
    both("6-problem")
    plan([[1, READY], STAGE, [4, TUNNEL]])
    page.click("#start")
    expect(page.locator(".status-line.busy")).to_be_visible()
    expect(page.locator("#tunnel-state")).to_contain_text("Testing")
    both("7-tunnel")
    expect(page.locator("#join-url")).to_have_value("https://four-small-test-words.trycloudflare.com/j/abcdef")
    expect(page.locator("#elapsed")).to_have_text("0:07", timeout=9000)
    both("8-running")
    page.click("[data-area=settings]")
    expect(page.locator(".notice.info")).to_contain_text("next one")
    page.click("[data-area=session]")
    page.click("#stop")
    expect(page.locator("#start")).to_be_enabled()
    plan([READY, 'TUNNEL_JSON {"tunnel": "quick", "state": "failed", "code": "test_failed", "text": "t", "join_url": "https://192.168.1.20:8000/j/a"}'])
    page.click("#start")
    expect(page.locator(".notice.error")).to_contain_text("No public address")
    shot("9-failed")
    page.click("#stop")
    expect(page.locator("#start")).to_be_enabled()
    page.click("[data-area=about]")
    both("10-about")
    assert all(not how["env"] and "SECRET" not in str(how) for how in started(folder))
    print("ok  start, problems, progress, links, stop")
    page.set_viewport_size({"width": 700, "height": 900})
    page.click("[data-area=settings]")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    shot("11-narrow")
    browser.close()
    session.stop()
    server.should_exit = True
    print("browser problems:", problems or "none")
    sys.exit(bool(problems))
