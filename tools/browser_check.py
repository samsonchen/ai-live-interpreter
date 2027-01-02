# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright"]
# ///
"""Tries the pages in a real Chrome against a program that plays a script: no keys, no phones.

  uv run tools/browser_check.py [--shots DIR]
"""
import argparse, pathlib, re, subprocess, sys

from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--shots", type=pathlib.Path)
parser.add_argument("--port", default="8765")
args = parser.parse_args()
root = pathlib.Path(__file__).parent.parent
core = subprocess.Popen(["uv", "run", "ai-live-interpreter", "--stt", "fake", "--translator", "fake", "--no-browser", "--port", args.port,
                         "--stop-when-stdin-closes"], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
try:
    lines = [core.stdout.readline() for _ in range(3)]
    host_url, network_url = (re.search(r"http\S+", line)[0] for line in lines[1:])
    join_url = re.sub(r"https?://[^:/]+", "http://localhost", network_url)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--autoplay-policy=no-user-gesture-required"])
        problems = []

        def page(locale, width=390, height=780, **more):
            context = browser.new_context(viewport={"width": width, "height": height}, locale=locale, **more)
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
        for phone, name in ((mei, "Mei"), (ann, "Ann")):
            phone.goto(join_url)
            phone.click("#join")
            expect(phone.locator("#name-missing")).to_be_visible()  # nobody joins without a name
            shot(phone, f"no-name-{name}")
            phone.fill("#name", name)
            expect(phone.locator("#name-missing")).to_be_hidden()
            shot(phone, f"join-{name}")
            site = phone.locator("#enter .credit a").get_attribute("href")
            assert site == "https://samsonchen.github.io/ai-live-interpreter/" + ("zh-tw/" if name == "Mei" else ""), site
            phone.click("#join")
        expect(ann.locator("article.committed:not(.mine) p").first).to_contain_text("[zh-TW→en]", timeout=10000)
        expect(ann.locator("article:not(.mine) h3").first).to_have_text("Mei")
        expect(mei.locator("#own")).to_contain_text("我們明天三點開會。")
        mine = mei.locator("article.mine p").first
        expect(mine).to_have_text("我們明天三點開會。")
        box, theirs = mine.bounding_box(), mei.locator("article:not(.mine) p").first.bounding_box()
        assert box["x"] + box["width"] > 360 and theirs["x"] < 30, (box, theirs)  # a conversation: own words on the right
        expect(mei.locator("article:not(.mine) h3").first).to_contain_text("Ann")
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
        quiet.fill("#name", "quiet")
        quiet.click("#join")
        expect(quiet.locator("#mute-state")).to_have_text("マイクはオフです")
        expect(quiet.locator("article p").first).to_be_visible()
        shot(quiet, "no-microphone")
        print("ok  reading without a microphone")
        ann.context.set_offline(False)

        storage = page("ko")
        storage.add_init_script("for (const s of ['localStorage', 'sessionStorage']) Object.defineProperty(window, s, { get() { throw new Error('blocked'); } });")
        storage.goto(join_url)
        storage.fill("#name", "storage")
        storage.click("#join")
        expect(storage.locator("#mute-state")).to_contain_text("마이크 켜짐")
        print("ok  works with storage blocked")

        small = page("vi", 320, 568)
        small.goto(join_url)
        small.fill("#name", "small")
        small.click("#join")
        expect(small.locator("#mute-state")).to_contain_text("Micrô")
        assert small.evaluate("document.documentElement.scrollWidth <= innerWidth")
        line, mute = small.locator("#session .credit").bounding_box(), small.locator("#mute").bounding_box()
        assert line["height"] < 24 and mute["y"] + mute["height"] + 8 <= line["y"] and line["y"] + line["height"] <= 568, (line, mute)
        shot(small, "small")
        wrong = page("es")
        wrong.goto(join_url[:-3] + "xyz")
        expect(wrong.locator("#over-text")).to_contain_text("enlace")

        expect(host.locator("#url")).to_have_text(network_url)
        assert host.locator("#open").get_attribute("href") == join_url
        shot(host, "host-network")
        if network_url != join_url:
            wary = browser.new_page()
            try:
                wary.goto(network_url)
                raise AssertionError("no warning about the certificate")
            except PlaywrightError as error:
                assert "ERR_CERT_AUTHORITY_INVALID" in str(error), error
            other = page("ja", ignore_https_errors=True)  # like choosing to continue
            other.goto(network_url)
            other.fill("#name", "other")
            other.click("#join")
            expect(other.locator("#mute-state")).to_contain_text("マイクはオンです")
            expect(other.locator("#own")).to_contain_text("あなた：", timeout=10000)
            shot(other, "network")
            for phone, meaning in ((other, "[ja→ja] How are you?"), (mei, "[ja→zh-TW] How are you?")):  # a sentence in a third language
                line = phone.locator("article.foreign.committed").first
                expect(line.locator("span").nth(1)).to_have_text(meaning, timeout=15000)
                expect(line.locator("span").first).to_have_text("How are you?")
                expect(line.locator("h3")).to_be_hidden()
            expect(other.locator("article.mine p", has_text="How are you?")).to_have_count(0)
            shot(other, "foreign-ja"), shot(mei, "foreign-zh")
            print("ok  a sentence in another language belongs to nobody, and everybody can read it")
            assert other.request.get(re.sub("/j/.*", "/host", network_url), ignore_https_errors=True).status == 404
            print("ok  HTTPS over the local network: a warning, then reads and speaks; no host page there")

        host.click("#end")
        host.click("#no")
        host.click("#end")
        host.click("#yes")
        expect(host.locator("#message")).to_contain_text("ended")
        expect(mei.locator("#over-text")).to_have_text("活動已結束。")
        expect(mei.locator("#over .credit")).to_be_visible()
        core.wait(8)
        print("ok  ended for everyone; exit code", core.returncode)
        problems = [x for x in problems if "404" not in x]
        print("ok  nothing in the browser's console" if not problems else "\n".join(["PROBLEMS", *problems]))
        sys.exit(bool(problems or core.returncode))
finally:
    if core.poll() is None:
        core.stdin.close()  # on Windows, terminate() would end only uv and leave the program running
        core.wait(8)
