"""Console's folder: settings.json (no secrets) and .env (keys and the addresses of local servers), which Core reads itself."""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import tempfile
import threading
from collections.abc import Mapping
from pathlib import Path

APP = "ai-live-interpreter-console"
PREFIX = "AI_INTERPRETER_"
# name on the page -> (name in .env, is it a secret?)
VALUES = {
    "elevenlabs_key": ("ELEVENLABS_STT_API_KEY", True),
    "anthropic_key": ("ANTHROPIC_API_KEY", True),
    "stt_url": ("LOCAL_STT_BASE_URL", False),
    "stt_model": ("LOCAL_STT_MODEL", False),
    "stt_key": ("LOCAL_STT_API_KEY", True),
    "llm_url": ("LOCAL_LLM_BASE_URL", False),
    "llm_model": ("LOCAL_LLM_MODEL", False),
    "llm_key": ("LOCAL_LLM_API_KEY", True),
}
USABLE = re.compile(r"[!$%&(-~]{1,500}")  # printable ASCII without spaces, quotes and #, which mean something in .env

CHOICES = {"language": ("", "en", "zh-TW"), "stt": ("elevenlabs", "local"), "translator": ("anthropic", "local"),
           "tunnel": ("quick", "named", "none")}
DEFAULTS = {"language": "", "stt": "elevenlabs", "translator": "anthropic", "tunnel": "quick", "tunnel_config": "", "tunnel_port": 8000,
            "tunnel_address": "", "port": 8000}


class NotUsable(ValueError):
    """`field` can't have this value."""

    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field


def base_dir(platform: str = sys.platform, env: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    home = home or Path.home()
    if platform == "win32":
        return Path(env.get("APPDATA") or home / "AppData" / "Roaming") / APP
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP
    return home / ".local" / "share" / APP


def data_dir(override: str | None = None) -> Path:
    folder = Path(override).expanduser().resolve() if override else base_dir()
    for sub in ("bin", "logs"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    if os.name != "nt":  # on Windows, the user's AppData is already private
        folder.chmod(0o700)
    return folder


def write(path: Path, text: str) -> None:
    """All or nothing, and readable only by this user."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")  # mkstemp makes it 0600
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        os.replace(name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(name)
        raise


class Store:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._lock = threading.Lock()
        self.settings = dict(DEFAULTS)
        with contextlib.suppress(OSError, ValueError, AttributeError):
            saved = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
            for name, value in saved.items():
                with contextlib.suppress(NotUsable):
                    self.settings[name] = self._usable(name, value)

    @staticmethod
    def _usable(name: str, value: object) -> object:
        if name in CHOICES:
            good = value in CHOICES[name]
        elif name in ("port", "tunnel_port"):
            good = type(value) is int and 1024 <= value <= 65535
        else:
            good = name in DEFAULTS and isinstance(value, str) and len(value) < 2000
        if not good:
            raise NotUsable(name)
        return value

    def change(self, changes: Mapping[str, object]) -> None:
        with self._lock:
            new = {**self.settings, **{name: self._usable(name, value) for name, value in changes.items()}}
            write(self.folder / "settings.json", json.dumps(new, indent=1, ensure_ascii=False))
            self.settings = new

    def _lines(self) -> list[str]:
        try:
            return (self.folder / ".env").read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError:
            return []

    def values(self) -> dict[str, str]:
        found = {}
        for line in self._lines():
            name, _, value = line.partition("=")
            found[name.strip()] = value.strip()
        return {page: found.get(PREFIX + name, "") for page, (name, _) in VALUES.items()}

    def shown(self) -> dict[str, object]:
        """For the page: a secret is only there or not."""
        return {page: bool(value) if VALUES[page][1] else value for page, value in self.values().items()}

    def set_values(self, changes: Mapping[str, object]) -> None:
        """An empty text removes the value."""
        new = {}
        for page, value in changes.items():
            value = value.strip() if isinstance(value, str) else None
            if page not in VALUES or value is None or (value and not USABLE.fullmatch(value)):
                raise NotUsable(page)
            if page.endswith("_url") and value and not re.match(r"https?://[^/]", value):
                raise NotUsable(page)
            new[PREFIX + VALUES[page][0]] = value
        with self._lock:
            kept = [line for line in self._lines() if line.partition("=")[0].strip() not in new]
            write(self.folder / ".env", "".join(line + "\n" for line in kept + [f"{k}={v}" for k, v in new.items() if v]))
