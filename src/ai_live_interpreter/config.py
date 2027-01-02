"""Settings: command line, environment and .env (docs/design.md §11). Keys come only from the environment or .env."""

from __future__ import annotations

import os
import secrets
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path

PREFIX = "AI_INTERPRETER_"


def load_env_file(path: str | Path = ".env", environ: MutableMapping[str, str] | None = None) -> None:
    """Put the AI_INTERPRETER_* lines of a .env file into the environment. What is already set there wins."""
    environ = os.environ if environ is None else environ
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return
    for line in text.splitlines():
        name, equals, value = line.strip().removeprefix("export ").partition("=")
        name, value = name.strip(), value.strip()
        if not equals or not name.startswith(PREFIX):
            continue
        if value[:1] in ("'", '"') and value[0] in value[1:]:
            value = value[1 : value.index(value[0], 1)]
        elif value.startswith("#"):
            value = ""
        else:
            value = value.split(" #")[0].strip()
        if value and not environ.get(name):
            environ[name] = value


@dataclass
class LocalServer:
    """A server of the host's own. Most need no key."""

    url: str = ""
    model: str = ""  # empty: the only one that the server has
    key: str = field(default="", repr=False)


@dataclass
class Config:
    port: int = 8000
    fixed_url: str = ""  # the public address of the host's own tunnel
    address: str = ""  # this computer's private address; empty: no network
    stt: str = "elevenlabs"
    translator: str = "anthropic"
    ui_language: str = "en"
    translate_model: str = "claude-haiku-5-5"
    max_open_mics: int = 6
    stt_key: str = field(default="", repr=False)
    anthropic_key: str = field(default="", repr=False)
    local_stt: LocalServer = field(default_factory=LocalServer)
    local_llm: LocalServer = field(default_factory=LocalServer)
    local_tts: LocalServer = field(default_factory=LocalServer)
    local_tts2: LocalServer = field(default_factory=LocalServer)
    host_key: str = field(default_factory=lambda: secrets.token_urlsafe(16), repr=False)
    room_token: str = field(default_factory=lambda: secrets.token_urlsafe(16), repr=False)

    def read_environment(self, env: Mapping[str, str]) -> Config:
        def get(name: str, fallback: str = "") -> str:
            return (env.get(PREFIX + name) or (env.get(fallback) if fallback else "") or "").strip()

        self.stt_key = get("ELEVENLABS_STT_API_KEY", "ELEVENLABS_API_KEY")
        self.anthropic_key = get("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY")
        self.translate_model = get("TRANSLATE_MODEL") or self.translate_model
        self.local_stt = LocalServer(get("LOCAL_STT_BASE_URL"), get("LOCAL_STT_MODEL"), get("LOCAL_STT_API_KEY"))
        self.local_llm = LocalServer(get("LOCAL_LLM_BASE_URL"), get("LOCAL_LLM_MODEL"), get("LOCAL_LLM_API_KEY"))
        self.local_tts = LocalServer(get("LOCAL_TTS_BASE_URL"), "", get("LOCAL_TTS_API_KEY"))
        self.local_tts2 = LocalServer(get("LOCAL_TTS_MORE_BASE_URL"), "", get("LOCAL_TTS_MORE_API_KEY"))
        self.host_key = get("HOST_KEY") or self.host_key
        return self

    def missing_keys(self, part: str = "") -> list[str]:
        """Names of the settings that the chosen services need and that are empty. `part`: only "stt" or "translator"."""
        needed = [("stt", self.stt == "elevenlabs" and not self.stt_key, "ELEVENLABS_STT_API_KEY"),
                  ("translator", self.translator == "anthropic" and not self.anthropic_key, "ANTHROPIC_API_KEY"),
                  ("stt", self.stt == "local" and not self.local_stt.url, "LOCAL_STT_BASE_URL"),
                  ("translator", self.translator == "local" and not self.local_llm.url, "LOCAL_LLM_BASE_URL")]
        return [PREFIX + name for of, missing, name in needed if missing and part in ("", of)]
