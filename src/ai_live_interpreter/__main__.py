"""Command line, startup and shutdown."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import socket
import ssl
import sys
import webbrowser
from urllib.parse import quote

import uvicorn
from fastapi import FastAPI

from . import __version__
from .certificate import server_context
from .config import PREFIX, Config, load_env_file
from .local_server import LocalProblem, find_model
from .network import listen, private_address
from .protocol import MAX_MESSAGE
from .server import Hub, create_app
from .stt.base import Recognizer
from .timing import Timing
from .translate.base import Translator
from .tunnel import NamedTunnel, QuickTunnel, TunnelProblem, find_cloudflared, read_config

SETUP_PROBLEM = 2


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ai-live-interpreter", description="Live captions between languages, on people's phones.")
    parser.add_argument("--port", type=int, default=8000)
    reach = parser.add_mutually_exclusive_group()
    reach.add_argument("--tunnel", choices=["none", "quick"], default="none",
                       help="none: this computer and its local network; quick: also a temporary public address from Cloudflare, for trying out")
    reach.add_argument("--cloudflare-tunnel-config", metavar="FILE",
                       help="also run your Cloudflare named tunnel, with its fixed address, from its config file, "
                            "e.g. ~/.cloudflared/my-tunnel.yml")
    parser.add_argument("--stt", choices=["elevenlabs", "local", "fake"], default="elevenlabs",
                        help="speech recognition; local: your own server, set in .env; fake plays a script")
    parser.add_argument("--translator", choices=["anthropic", "local", "fake"], default="anthropic",
                        help="local: your own server, set in .env; fake only marks the text")
    parser.add_argument("--data-dir", help="write times and error codes of every step to a new folder here; never what was said")
    parser.add_argument("--ui-language", choices=["en", "zh-TW"], default="en", help="language of the host page")
    parser.add_argument("--no-browser", action="store_true", help="don't open the host page")
    parser.add_argument("--version", action="version", version=__version__)
    return parser.parse_args(argv)


def make_recognizer(config: Config) -> Recognizer:
    if config.stt == "elevenlabs":
        from .stt.elevenlabs import ElevenLabs

        return ElevenLabs(config.stt_key)
    if config.stt == "local":
        from .stt.local import LocalRecognizer

        return LocalRecognizer(config.local_stt.url, config.local_stt.key, config.local_stt.model)
    from .stt.fake import FakeRecognizer

    return FakeRecognizer()


def make_translator(config: Config) -> Translator:
    if config.translator == "anthropic":
        from .translate.anthropic import Claude

        return Claude(config.anthropic_key, config.translate_model)
    if config.translator == "local":
        from .translate.local import LocalTranslator

        return LocalTranslator(config.local_llm.url, config.local_llm.key, config.local_llm.model)
    from .translate.fake import FakeTranslator

    return FakeTranslator()


async def check_local_servers(config: Config) -> None:
    for chosen, what, server, name in ((config.stt, "speech recognition", config.local_stt, "LOCAL_STT"),
                                       (config.translator, "translation", config.local_llm, "LOCAL_LLM")):
        if chosen == "local":
            server.model = await find_model(what, server.url, server.key, server.model, PREFIX + name)
            print(f"Local {what}: {server.model}", flush=True)


def make_server(app: FastAPI, tls: ssl.SSLContext | None = None) -> uvicorn.Server:
    settings = uvicorn.Config(app, log_level="warning", access_log=False, lifespan="off", ws="websockets-sansio",
                              ws_max_size=MAX_MESSAGE + 1024, timeout_graceful_shutdown=2)
    settings.load()
    settings.ssl = tls
    server = uvicorn.Server(settings)
    server.install_signal_handlers = lambda: None  # older and newer uvicorn: we stop it ourselves, after saying goodbye
    server.capture_signals = contextlib.nullcontext
    return server


async def run(config: Config, sockets: list[socket.socket], open_browser: bool, data_dir: str | None = None,
              cloudflared: str = "", tunnel_file: str = "") -> int:
    timing = Timing(data_dir)
    hub = Hub(config, make_recognizer(config), make_translator(config), timing)
    app = create_app(hub)
    # This computer uses plain http://localhost; others use https:// on the private address, at the same port.
    servers = [make_server(app), *([make_server(app, server_context(config.address))] if config.address else [])]
    loop = asyncio.get_running_loop()
    for name in ("SIGINT", "SIGTERM", *(["SIGHUP"] if hasattr(signal, "SIGHUP") else [])):
        try:
            loop.add_signal_handler(getattr(signal, name), hub.ended.set)
        except NotImplementedError:  # Windows
            signal.signal(getattr(signal, name), lambda *_: loop.call_soon_threadsafe(hub.ended.set))
    serving = [asyncio.create_task(server.serve([s])) for server, s in zip(servers, sockets, strict=True)]
    while not all(server.started for server in servers):
        for task in serving:
            if task.done():
                task.result()
                return 1
        await asyncio.sleep(0.02)
    host_url = f"{hub.base_url}/host?key={quote(config.host_key, safe='')}"
    print(f"ai-live-interpreter {__version__} is ready.\nHost page: {host_url}\nJoin page: {hub.join_url}\nPress Ctrl-C to stop.", flush=True)

    shown = ""

    def tell(state: str, url: str) -> None:
        nonlocal shown
        hub.tunnel_changed(state, url)
        if url and url != shown:
            shown = url
            print(f"Public join page: {hub.join_url}", flush=True)

    tunnel = None
    if cloudflared:
        named = tunnel_file and NamedTunnel(cloudflared, tunnel_file, config.fixed_url, tell)
        tunnel = asyncio.create_task((named or QuickTunnel(cloudflared, config.port, tell)).run())
    if open_browser:
        webbrowser.open(host_url)
    await asyncio.wait({*serving, asyncio.create_task(hub.ended.wait())}, return_when=asyncio.FIRST_COMPLETED)
    await hub.close()
    if tunnel:
        tunnel.cancel()
        await asyncio.gather(tunnel, return_exceptions=True)
    logging.getLogger("uvicorn.error").setLevel(logging.CRITICAL)  # phones that don't answer the goodbye are no error
    for server in servers:
        server.should_exit = True
    await asyncio.gather(*serving)
    timing.close()
    return 0


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "httpcore", "anthropic", "websockets"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    load_env_file()
    config = Config(port=args.port, stt=args.stt, translator=args.translator, ui_language=args.ui_language).read_environment(os.environ)
    if missing := config.missing_keys():
        print("Missing in .env or the environment: " + ", ".join(missing) + "\nCopy .env.example to .env and fill them in.", file=sys.stderr)
        sys.exit(SETUP_PROBLEM)
    try:
        cloudflared, tunnel_file = "", args.cloudflare_tunnel_config or ""
        if tunnel_file:
            config.fixed_url = read_config(tunnel_file, config.port)
        if tunnel_file or args.tunnel == "quick":
            cloudflared = find_cloudflared(quick=not tunnel_file)
        asyncio.run(check_local_servers(config))
    except (TunnelProblem, LocalProblem) as problem:
        print(problem, file=sys.stderr)
        sys.exit(SETUP_PROBLEM)
    config.address = private_address()
    try:
        sockets = listen(config.port, config.address)
    except OSError:
        print(f"Port {config.port} is already in use. Choose another one with --port.", file=sys.stderr)
        sys.exit(SETUP_PROBLEM)
    sys.exit(asyncio.run(run(config, sockets, not args.no_browser, args.data_dir, cloudflared, tunnel_file)))


if __name__ == "__main__":
    main()
