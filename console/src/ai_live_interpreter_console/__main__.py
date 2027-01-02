"""The command: one Console at a time, on this computer only."""

from __future__ import annotations

import argparse
import contextlib
import json
import locale
import os
import signal
import socket
import subprocess
import sys
import threading
import urllib.request
import webbrowser

import uvicorn

from . import __version__
from .app import NAME, create_app
from .files import data_dir

HOST = "127.0.0.1"
TEXT = {
    "open": ("Keep this window open. To quit, stop the session first, then close this window.",
             "請保持這個視窗開啟。要結束時，請先停止活動，再關閉這個視窗。"),
    "running": ("The console is already running: {url}", "主控台已經在執行：{url}"),
    "port": ("Port {port} is already used by another program. Close it, or start with --port <number>.",
             "連接埠 {port} 已被其他程式使用。請關閉該程式，或以 --port <數字> 重新啟動。"),
}


def chinese() -> bool:
    """The start files pass the system's language on. Any Chinese setting shows Traditional Chinese."""
    name = os.environ.get("AI_LIVE_INTERPRETER_CONSOLE_LANG", "")
    if not name:
        with contextlib.suppress(ValueError):
            name = locale.getlocale()[0] or ""
        name = name or os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    return name.lower().startswith(("zh", "chinese"))


def say(key: str, **values) -> None:
    print(TEXT[key][chinese()].format(**values), flush=True)


def already_running(port: int) -> bool:
    with contextlib.suppress(OSError, ValueError):
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(f"http://{HOST}:{port}/api/healthz", timeout=2) as answer:
            return json.load(answer).get("app") == NAME
    return False


def listen(port: int) -> socket.socket:
    sock = socket.socket()
    # On Windows, SO_REUSEADDR would let two programs share the port; elsewhere it only skips the wait after a restart.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if sys.platform == "win32" else socket.SO_REUSEADDR, 1)
    try:
        sock.bind((HOST, port))
    except OSError:
        sock.close()
        raise
    return sock


def open_browser(url: str) -> None:
    if sys.platform == "darwin":
        subprocess.Popen(["open", url])
    else:
        webbrowser.open(url)


class Server(uvicorn.Server):
    """Every way of closing leads to a normal end, so that the session is stopped."""

    @contextlib.contextmanager
    def capture_signals(self):
        for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"):
            if hasattr(signal, name) and threading.current_thread() is threading.main_thread():
                signal.signal(getattr(signal, name), lambda *_: setattr(self, "should_exit", True))
        yield


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog=NAME)
    parser.add_argument("--port", type=int, default=8400)
    parser.add_argument("--data-dir", help="another folder for settings and keys")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    url = f"http://{HOST}:{args.port}/"
    try:
        sock = listen(args.port)
    except OSError:
        if not already_running(args.port):
            say("port", port=args.port)
            return 2
        say("running", url=url)
        if not args.no_browser:
            open_browser(url)
        return 0
    app = create_app(data_dir(args.data_dir), args.port)
    server = Server(uvicorn.Config(app, log_level="warning", access_log=False, lifespan="off", timeout_graceful_shutdown=2))

    def started() -> None:
        while not server.started and not server.should_exit:
            threading.Event().wait(0.05)
        if server.started:
            print(url, flush=True)
            say("open")
            if not args.no_browser:
                open_browser(url)

    threading.Thread(target=started, daemon=True).start()
    try:
        server.run(sockets=[sock])
    finally:
        app.state.session.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
