"""The page and its API, for this computer only."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import CORE_VERSION, __version__, desktop, tunnelzip
from .cloudflared import Downloader
from .files import NotUsable, Store
from .session import Session

NAME = "ai-live-interpreter-console"
HERE = re.compile(r"http://(?:127\.0\.0\.1|localhost):(\d+)")
POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"


def missing(settings: dict, values: dict, cloudflared: bool) -> list[str]:
    """What must be there before a session can start; the page has a text for each."""
    out = []
    if settings["stt"] == "elevenlabs" and not values["elevenlabs_key"]:
        out.append("elevenlabs_key")
    if settings["stt"] == "local" and not values["stt_url"]:
        out.append("stt_url")
    if settings["translator"] == "anthropic" and not values["anthropic_key"]:
        out.append("anthropic_key")
    if settings["translator"] == "local" and not values["llm_url"]:
        out.append("llm_url")
    if settings["tunnel"] == "named" and not settings["tunnel_config"]:
        out.append("tunnel_config")
    if settings["tunnel"] != "none" and not cloudflared:
        out.append("cloudflared")
    return out


def create_app(folder: Path, port: int, session: Session | None = None, downloader: Downloader | None = None) -> FastAPI:
    session, downloader = session or Session(Store(folder)), downloader or Downloader(folder)
    store = session.store
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.session = session
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def only_this_page(request: Request, call_next) -> Response:
        """Other web pages in the same browser must not reach the API, also not through a name that leads to this computer."""
        host = request.headers.get("host", "")
        changes = request.method not in ("GET", "HEAD")
        if host not in hosts or (changes and (request.headers.get("origin") != f"http://{host}"
                                              or request.headers.get("content-type", "").partition(";")[0] != "application/json")):
            return JSONResponse({"error": "forbidden"}, 403)
        answer = await call_next(request)
        answer.headers.update({"Cache-Control": "no-store", "Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff",
                               "Referrer-Policy": "no-referrer"})
        return answer

    @app.exception_handler(NotUsable)
    async def not_usable(_: Request, error: NotUsable) -> Response:
        return JSONResponse({"error": "not_usable", "field": error.field}, 400)

    @app.get("/api/healthz")
    def healthz() -> dict:
        return {"app": NAME, "version": __version__}

    @app.get("/api/state")
    def state() -> dict:
        values, cloudflared = store.shown(), downloader.state()
        return {"version": __version__, "core_version": CORE_VERSION, "system": sys.platform, "system_language": desktop.system_language(), "settings": store.settings, "values": values,
                "cloudflared": cloudflared, "missing": missing(store.settings, values, cloudflared["found"]), "session": session.state()}

    @app.post("/api/settings")
    def change(body: dict) -> dict:
        """{"settings": {…}, "values": {…}}; both optional. A key that isn't mentioned stays."""
        settings, values = body.get("settings", {}), body.get("values", {})
        if not isinstance(settings, dict) or not isinstance(values, dict):
            raise NotUsable("")
        if values:
            store.set_values(values)
        if settings:
            store.change(settings)
        return state()

    @app.post("/api/check/{part}")
    def check(part: str) -> dict:
        if part not in ("stt", "translator", "tunnel"):
            raise HTTPException(404)
        result = session.check(part)
        if part == "tunnel" and store.settings["tunnel"] == "named":
            # The file says which port its address leads to, so nobody has to know it.
            theirs = HERE.fullmatch(result.get("service", "")) if result.get("code") == "config_port" else None
            if theirs and 1024 <= int(theirs[1]) <= 65535:
                store.change({"tunnel_port": int(theirs[1])})
                result = session.check(part)
            store.change({"tunnel_address": result["label"] if result["ok"] else ""})
        return result

    @app.post("/api/choose-config")
    def choose_config(body: dict) -> dict:
        try:
            path = desktop.choose_file(str(body.get("title", ""))[:200])
        except desktop.NoDialog:
            return {"error": "no_dialog"}
        return {"path": path}

    waiting: list[tunnelzip.TunnelZip] = []  # a zip whose files would replace others, until the person decides

    def installed(tunnel: tunnelzip.TunnelZip) -> dict:
        path = tunnelzip.install(tunnel, Path.home() / ".cloudflared")
        store.change({"tunnel": "named", "tunnel_config": str(path), "tunnel_address": ""})
        return {"path": str(path)}

    @app.post("/api/import-tunnel")
    def import_tunnel(body: dict) -> dict:
        """{"path"}: done; "" after Cancel. {"replace": [names]}: these are there and different; ask, then call …/replace."""
        waiting.clear()
        try:
            path = desktop.choose_file(str(body.get("title", ""))[:200], desktop.ZIPS)
            if not path:
                return {"path": ""}
            tunnel = tunnelzip.read(Path(path))
            if names := tunnelzip.different(tunnel, Path.home() / ".cloudflared"):
                waiting.append(tunnel)
                return {"replace": names}
            return installed(tunnel)
        except desktop.NoDialog:
            return {"error": "no_dialog"}
        except tunnelzip.BadZip as error:
            return {"error": error.reason}

    @app.post("/api/import-tunnel/replace")
    def replace_tunnel() -> dict:
        try:
            return installed(waiting.pop()) if waiting else {"path": ""}
        except tunnelzip.BadZip as error:
            return {"error": error.reason}

    @app.post("/api/start")
    def start() -> dict:
        session.start()
        return state()

    @app.post("/api/stop")
    def stop() -> dict:
        session.stop()
        return state()

    @app.post("/api/cloudflared")
    def get_cloudflared() -> dict:
        downloader.start()
        return state()

    @app.post("/api/open-folder")
    def open_folder() -> dict:
        desktop.open_folder(folder)
        return {}

    static = Path(__file__).parent / "static"

    @app.get("/")
    def page() -> Response:
        return FileResponse(static / "index.html")

    app.mount("/static", StaticFiles(directory=static))
    return app
