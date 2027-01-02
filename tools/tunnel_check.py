# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright", "psutil"]
# ///
"""Opens a real public address and uses it from Chrome, with scripted speech: no keys, no phones.

  uv run tools/tunnel_check.py [--shots DIR]                          a temporary address
  uv run tools/tunnel_check.py --config FILE --port 8000 [--shots DIR]  your named tunnel; the port is the one in FILE
"""
import argparse, pathlib, re, socket, subprocess, time

import psutil
from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--shots", type=pathlib.Path)
parser.add_argument("--port", default="8766")
parser.add_argument("--config")
args = parser.parse_args()
option = ["--cloudflare-tunnel-config", args.config] if args.config else ["--tunnel", "quick"]
root = pathlib.Path(__file__).parent.parent


def cloudflared():
    """Only the one for our port: other programs may have their own."""
    which = str(pathlib.Path(args.config).expanduser()) if args.config else f"http://127.0.0.1:{args.port}"
    return [p for p in psutil.process_iter(["name", "cmdline"])
            if (p.info["name"] or "").lower().startswith("cloudflared") and which in (p.info["cmdline"] or [])]


def line_with(start):
    for line in core.stdout:
        if line.startswith(start):
            return line
    raise SystemExit(f"the program ended without a line {start!r}")


if running := cloudflared():
    raise SystemExit(f"this tunnel is already running here (process {running[0].pid})")
core = subprocess.Popen(["uv", "run", "ai-live-interpreter", "--stt", "fake", "--translator", "fake", *option, "--no-browser", "--port", args.port,
                         "--stop-when-stdin-closes"], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
try:
    started = time.monotonic()
    host_url = re.search(r"http\S+", line_with("Host page:"))[0]
    edge = socket.getaddrinfo("api.trycloudflare.com", 443, socket.AF_INET)[0][4][0]
    with sync_playwright() as p:
        # Like tunnel.py: never look up the new name too early on this computer
        browser = p.chromium.launch(channel="chrome", args=["--autoplay-policy=no-user-gesture-required", f"--host-resolver-rules=MAP *.trycloudflare.com {edge}"])
        host = browser.new_page(viewport={"width": 1200, "height": 760}, locale="zh-TW")
        host.goto(host_url)
        expect(host.locator("#reach")).to_contain_text("public address")
        expect(host.locator("#qr")).to_be_hidden()
        if args.shots:
            host.screenshot(path=args.shots / "tunnel-starting.png")
        join_url = re.search(r"https://\S+", line_with("Public join page:"))[0]
        print(f"ok  public address after {time.monotonic() - started:.0f} s")
        expect(host.locator("#url")).to_have_text(join_url)
        expect(host.locator("#qr")).to_be_visible()
        phones = []
        for locale in ("zh-TW", "en-US"):
            context = browser.new_context(viewport={"width": 390, "height": 780}, locale=locale)
            context.add_init_script(path=root / "tools" / "fake_microphones.js")
            phone = context.new_page()
            phone.goto(join_url)
            assert phone.evaluate("isSecureContext")
            phone.fill("#name", "Test")
            phone.click("#join")
            phones.append(phone)
        expect(phones[1].locator("article.committed:not(.mine) p").first).to_contain_text("[zh-TW→en]", timeout=15000)
        expect(phones[0].locator("#mute-state")).to_contain_text("麥克風開啟")
        print("ok  two phones with microphones read each other through it")
        assert phones[0].goto(re.sub("/j/.*", "/host", join_url)).status == 404
        print("ok  no host page there")
        if args.shots:
            host.screenshot(path=args.shots / "tunnel-public.png")
        assert cloudflared()
        if args.config:
            count = phones[1].locator("article.committed").count()
            cloudflared()[0].kill()
            expect(phones[1].locator("#connection")).not_to_have_text("Connected", timeout=20000)
            expect(phones[1].locator("#connection")).to_have_text("Connected", timeout=60000)
            expect(phones[1].locator("article.committed").nth(count + 1)).to_be_visible(timeout=30000)
            expect(host.locator("#url")).to_have_text(join_url)
            print("ok  cloudflared was killed: the phones came back by themselves, at the same address")
        core.stdin.close()
        expect(phones[1].locator("#over-text")).to_have_text("The session has ended.")
        core.wait(15)
        print("ok  ended for the phones; exit code", core.returncode)
        assert not cloudflared(), "cloudflared is still running"
        print("ok  cloudflared is gone")
finally:
    if core.poll() is None:
        core.stdin.close()  # on Windows, terminate() would end only uv and leave the program running
        core.wait(15)
