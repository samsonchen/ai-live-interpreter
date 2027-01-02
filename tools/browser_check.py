# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright"]
# ///
"""Tries the pages in a real Chrome against a program that plays a script: no keys, no phones.

  uv run tools/browser_check.py [--shots DIR]
"""
import argparse, pathlib, re, subprocess, sys

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--shots", type=pathlib.Path)
parser.add_argument("--port", default="8765")
args = parser.parse_args()
root = pathlib.Path(__file__).parent.parent
core = subprocess.Popen(["uv", "run", "ai-live-interpreter", "--stt", "fake", "--translator", "fake", "--no-browser", "--port", args.port],
                        cwd=root, stdout=subprocess.PIPE, text=True)
try:
    lines = [core.stdout.readline() for _ in range(3)]
    host_url, network_url = (re.search(r"http\S+", line)[0] for line in lines[1:])
    join_url = re.sub(r"//[^:/]+", "//localhost", network_url)  # microphones work only there
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--autoplay-policy=no-user-gesture-required"])
        problems = []

        def page(locale, width=390, height=780):
            context = browser.new_context(viewport={"width": width, "height": height}, locale=locale)
            context.add_init_script(path=root / "tools" / "fake_microphones.js")
            made = context.new_page()
            made.on("console", lambda m: problems.append(m.text) if m.type in ("error", "warning") else None)
            made.on("pageerror", lambda e: problems.append(str(e)))
            return made

        def shot(what, name):
            if args.shots:
                what.screenshot(path=args.shots / f"{name}.png")

        host = page("en-US", 1200, 760)
        host.goto(host_url)
        expect(host.locator("#nobody")).to_be_visible()
        assert "key=" not in host.url

        mei, ann = page("zh-TW"), page("en-US")
        for phone, name in ((mei, "Mei"), (ann, "")):
            phone.goto(join_url)
            phone.fill("#name", name)
            shot(phone, f"join-{name or 'guest'}")
            phone.click("#join")
        expect(ann.locator("article.committed:not(.mine) p").first).to_contain_text("[zh-TW→en]", timeout=10000)
        expect(ann.locator("article:not(.mine) h3").first).to_contain_text("Mei (繁體中文)")
        expect(mei.locator("article.mine.committed p").first).to_contain_text("我們明天三點開會。")
        expect(mei.locator("article:not(.mine) h3").first).to_contain_text("訪客 2")
        print("ok  two people read each other")
        expect(host.locator("#people li")).to_have_count(2)
        shot(mei, "session-zh"), shot(ann, "session-en"), shot(host, "host")

        assert ann.evaluate("document.querySelector('#level').value") > 0
        ann.click("#mute")
        expect(ann.locator("#mute-state")).to_contain_text("Muted")
        expect(host.locator("#people .state").nth(1)).to_have_text("Muted")
        shot(ann, "muted")
        host.locator("#people li button").first.click()
        expect(mei.locator("#hint")).to_contain_text("主持人")
        expect(mei.locator("#session")).to_have_class("muted")
        print("ok  mute, also by the host")

        ann.click("#mic")
        expect(ann.locator("#picker-list button")).not_to_have_count(0)
        shot(ann, "microphones")
        other = ann.locator("#picker-list button[aria-pressed=false]").first
        name = other.text_content()
        other.click()
        expect(ann.locator("#mic-name")).to_have_text(name)
        ann.reload()
        expect(ann.locator("#join")).to_be_visible()
        ann.click("#join")
        expect(ann.locator("#mic-name")).to_have_text(name)
        expect(ann.locator("#mute-state")).to_contain_text("Muted")
        expect(host.locator("#people li")).to_have_count(2)
        print("ok  another microphone, remembered after a reload; same person, still muted")

        ann.click("#mute")
        expect(ann.locator("#mute-state")).to_contain_text("Microphone on")
        ann.evaluate("fakeMics.remove('usb')")
        expect(ann.locator("#hint")).to_contain_text("That microphone is gone")
        expect(ann.locator("#mic-name")).to_have_text("Built-in microphone")
        expect(ann.locator("#mute-state")).to_contain_text("Microphone on")
        expect(ann.locator("#mic")).to_have_class("quiet alone")
        ann.evaluate("fakeMics.add('ear', 'Earphones')")
        expect(ann.locator("#mic")).to_have_class("quiet")
        expect(ann.locator("#mic-name")).to_have_text("Built-in microphone")
        print("ok  microphone unplugged, another one plugged in")
        ann.click("#language")
        ann.locator("#picker-list button", has_text="Deutsch").click()
        expect(ann.locator("#mute-state")).to_contain_text("Mikrofon an")
        expect(mei.locator("article p", has_text="[de→zh-TW] Morgen um drei treffen wir uns.").first).to_be_visible(timeout=10000)
        print("ok  language switch")

        ann.context.set_offline(True)
        ann.evaluate("dispatchEvent(new Event('offline'))")
        quiet = page("ja")
        quiet.add_init_script("fakeMics.refuse = true")
        quiet.goto(join_url)
        quiet.click("#join")
        expect(quiet.locator("#mute-state")).to_have_text("マイクはオフです")
        expect(quiet.locator("article p").first).to_be_visible()
        shot(quiet, "no-microphone")
        print("ok  reading without a microphone")
        ann.context.set_offline(False)

        storage = page("ko")
        storage.add_init_script("for (const s of ['localStorage', 'sessionStorage']) Object.defineProperty(window, s, { get() { throw new Error('blocked'); } });")
        storage.goto(join_url)
        storage.click("#join")
        expect(storage.locator("#mute-state")).to_contain_text("마이크 켜짐")
        print("ok  works with storage blocked")

        small = page("vi", 320, 568)
        small.goto(join_url)
        small.click("#join")
        expect(small.locator("#mute-state")).to_contain_text("Micrô")
        assert small.evaluate("document.documentElement.scrollWidth <= innerWidth")
        shot(small, "small")
        wrong = page("es")
        wrong.goto(join_url[:-3] + "xyz")
        expect(wrong.locator("#over-text")).to_contain_text("enlace")

        expect(host.locator("#url")).to_have_text(network_url)
        assert host.locator("#open").get_attribute("href") == join_url
        shot(host, "host-network")
        if network_url != join_url:
            reader = browser.new_context(viewport={"width": 390, "height": 780}, locale="zh-TW").new_page()
            reader.on("pageerror", lambda e: problems.append(str(e)))
            reader.goto(network_url)
            reader.click("#join")
            expect(reader.locator("article p").first).to_be_visible()
            expect(reader.locator("#hint")).to_contain_text("HTTPS")
            expect(reader.locator("#mute")).to_be_disabled()
            shot(reader, "network-zh")
            assert reader.goto(re.sub("/j/.*", "/host", network_url)).status == 404
            print("ok  over the local network: reads, and is told why it can't speak; no host page there")

        host.click("#end")
        host.click("#no")
        host.click("#end")
        host.click("#yes")
        expect(host.locator("#message")).to_contain_text("ended")
        expect(mei.locator("#over-text")).to_have_text("活動已結束。")
        core.wait(8)
        print("ok  ended for everyone; exit code", core.returncode)
        problems = [x for x in problems if "404" not in x]
        print("ok  nothing in the browser's console" if not problems else "\n".join(["PROBLEMS", *problems]))
        sys.exit(bool(problems or core.returncode))
finally:
    if core.poll() is None:
        core.terminate()
        core.wait(8)
