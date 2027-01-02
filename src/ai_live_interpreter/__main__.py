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
import threading
import time
import webbrowser
from urllib.parse import quote

import uvicorn
from fastapi import FastAPI

from . import __version__
from .certificate import server_context
from .check import PARTS, missing_settings, run_check
from .config import PREFIX, Config, load_env_file
from .local_server import find_model
from .network import listen, private_address
from .protocol import MAX_MESSAGE
from .server import Hub, create_app
from .status import SetupProblem, tell
from .stt.base import Recognizer
from .timing import Timing
from .translate.base import Translator
from .tunnel import READY, STARTING, NamedTunnel, QuickTunnel, find_cloudflared, read_config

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
    parser.add_argument("--check", nargs="?", const="all", choices=["all", *PARTS],
                        help="test the chosen services (or only one of them) and the tunnel's settings, then exit; "
                             "translates one word, so a cloud service charges a tiny amount")
    parser.add_argument("--stop-when-stdin-closes", action="store_true",
                        help="for programs that start this one: stop when they close our standard input, or end")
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


async def find_local_models(config: Config, part: str = "") -> None:
    for of, chosen, what, server, name in (("stt", config.stt, "speech recognition", config.local_stt, "LOCAL_STT"),
                                           ("translator", config.translator, "translation", config.local_llm, "LOCAL_LLM")):
        if chosen == "local" and part in ("", of):
            server.model = await find_model(what, server.url, server.key, server.model, PREFIX + name)
            print(f"Local {what}: {server.model}", flush=True)


def find_tunnel(args: argparse.Namespace, config: Config) -> str:
    """The cloudflared program, or "" without a tunnel. Checks the settings of the tunnel."""
    if args.cloudflare_tunnel_config:
        config.fixed_url = read_config(args.cloudflare_tunnel_config, config.port)
    return find_cloudflared(quick=args.tunnel == "quick") if args.cloudflare_tunnel_config or args.tunnel == "quick" else ""


def check(args: argparse.Namespace, config: Config) -> bool:
    def tunnel() -> str:
        return config.fixed_url or "cloudflared" if find_tunnel(args, config) else ""

    return asyncio.run(run_check(config, PARTS if args.check == "all" else (args.check,), lambda part: find_local_models(config, part),
                                 lambda: make_recognizer(config), lambda: make_translator(config), tunnel))


def when_window_closes(call):
    """Windows ends a program as soon as its handler for a closed window returns. Wait there, so that the phones get the goodbye."""
    if sys.platform != "win32":
        return None
    import ctypes

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint32)
    def closing(event: int) -> int:
        if event != 2:  # CTRL_CLOSE_EVENT
            return 0
        call()
        time.sleep(4.5)  # it gives us 5 s; a normal end comes first
        return 1

    ctypes.windll.kernel32.SetConsoleCtrlHandler(closing, 1)
    return closing


def when_stdin_closes(call) -> None:
    def wait() -> None:
        with contextlib.suppress(OSError):
            while os.read(0, 1024):
                pass
        call()

    threading.Thread(target=wait, daemon=True).start()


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
              cloudflared: str = "", tunnel_file: str = "", until_stdin_closes: bool = False) -> int:
    timing = Timing(data_dir)
    hub = Hub(config, make_recognizer(config), make_translator(config), timing)
    app = create_app(hub)
    # This computer uses plain http://localhost; others use https:// on the private address, at the same port.
    servers = [make_server(app), *([make_server(app, server_context(config.address))] if config.address else [])]
    loop = asyncio.get_running_loop()
    for name in ("SIGINT", "SIGTERM", *(n for n in ("SIGHUP", "SIGBREAK") if hasattr(signal, n))):
        try:
            loop.add_signal_handler(getattr(signal, name), hub.ended.set)
        except NotImplementedError:  # Windows
            signal.signal(getattr(signal, name), lambda *_: loop.call_soon_threadsafe(hub.ended.set))
    closing = when_window_closes(lambda: loop.call_soon_threadsafe(hub.ended.set))  # noqa: F841: Windows calls it, so it must stay
    if until_stdin_closes:
        when_stdin_closes(lambda: loop.call_soon_threadsafe(hub.ended.set))
    serving = [asyncio.create_task(server.serve([s])) for server, s in zip(servers, sockets, strict=True)]
    while not all(server.started for server in servers):
        for task in serving:
            if task.done():
                task.result()
                return 1
        await asyncio.sleep(0.02)
    host_url = f"{hub.base_url}/host?key={quote(config.host_key, safe='')}"
    print(f"ai-live-interpreter {__version__} is ready.\nHost page: {host_url}\nJoin page: {hub.join_url}\nPress Ctrl-C to stop.", flush=True)
    tell("READY_JSON", version=__version__, port=config.port, host_url=host_url, join_url=hub.join_url)

    shown = ""

    def changed(state: str, url: str) -> None:
        nonlocal shown
        hub.tunnel_changed(state, url)
        if state == READY:
            tell("TUNNEL_JSON", tunnel=kind, state=state, join_url=hub.join_url)
        elif state != STARTING:
            tell("TUNNEL_JSON", tunnel=kind, state=state, code=runner.last_code, text=runner.last_error, join_url=hub.join_url)
        if url and url != shown:
            shown = url
            print(f"Public join page: {hub.join_url}", flush=True)

    tunnel = None
    if cloudflared:
        kind = "named" if tunnel_file else "quick"
        runner = (NamedTunnel(cloudflared, tunnel_file, config.fixed_url, changed) if tunnel_file
                  else QuickTunnel(cloudflared, config.port, changed))
        runner.progress = lambda stage, attempt: tell("PROGRESS_JSON", stage=stage, tunnel=kind, attempt=attempt, attempts=runner.TRIES)
        tunnel = asyncio.create_task(runner.run())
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


def prepare(args: argparse.Namespace, config: Config) -> tuple[list[socket.socket], str]:
    """Everything that the host may have to correct before a session can start."""
    if missing := config.missing_keys():
        raise missing_settings(missing)
    cloudflared = find_tunnel(args, config)
    asyncio.run(find_local_models(config))
    config.address = private_address()
    try:
        return listen(config.port, config.address), cloudflared
    except OSError:
        raise SetupProblem("port_in_use", f"Port {config.port} is already in use. Choose another one with --port.", port=config.port) from None


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "httpcore", "anthropic", "websockets"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    load_env_file()
    config = Config(port=args.port, stt=args.stt, translator=args.translator, ui_language=args.ui_language).read_environment(os.environ)
    if args.check:
        sys.exit(0 if check(args, config) else SETUP_PROBLEM)
    try:
        sockets, cloudflared = prepare(args, config)
    except SetupProblem as problem:
        print(problem, file=sys.stderr, flush=True)
        tell("PROBLEM_JSON", code=problem.code, text=str(problem), **problem.facts)
        sys.exit(SETUP_PROBLEM)
    sys.exit(asyncio.run(run(config, sockets, not args.no_browser, args.data_dir, cloudflared, args.cloudflare_tunnel_config or "",
                             args.stop_when_stdin_closes)))


if __name__ == "__main__":
    main()
