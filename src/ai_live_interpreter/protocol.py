"""WebSocket messages from phones, and their validation (docs/design.md §9)."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass

from .languages import LANGUAGES

VERSION = 1
MAX_MESSAGE = 16 * 1024
AUDIO = 1  # frame kind: microphone audio. Kinds from 2 up are reserved, host-to-phone audio included.
_HEADER = struct.Struct("<BBHII")


class BadMessage(Exception):
    """The message breaks the protocol; the connection ends."""


def _language(value: object) -> bool:
    return isinstance(value, str) and value in LANGUAGES


def _text(limit: int):
    return lambda value: isinstance(value, str) and len(value) <= limit


def _bool(value: object) -> bool:
    return isinstance(value, bool)


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**53


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _small_dict(value: object) -> bool:
    return isinstance(value, dict) and len(value) <= 20


# type -> (required fields, optional fields)
_MESSAGES = {
    "hello": (
        {"protocol": _int, "room_token": _text(100), "lang": _language},
        {"resume_token": _text(100), "name": _text(200), "last_event": _int},
    ),
    "set_lang": ({"lang": _language}, {}),
    "set_mute": ({"muted": _bool}, {}),
    "mic_info": ({}, {"label_kind": _text(50), "settings": _small_dict}),
    "visibility": ({"visible": _bool}, {}),
    "ping": ({"t": _number}, {}),
    "listen": ({"on": _bool}, {"whole": _bool}),
    "voice_info": ({"info": _small_dict}, {}),
    "leave": ({}, {}),
}


def parse(raw: str) -> dict | None:
    """A checked message with only the known fields, or None for a type this version doesn't know."""
    if len(raw) > MAX_MESSAGE:
        raise BadMessage("too_big")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise BadMessage("not_json") from None
    if not isinstance(data, dict) or not isinstance(data.get("type"), str):
        raise BadMessage("no_type")
    if data["type"] not in _MESSAGES:
        return None
    required, optional = _MESSAGES[data["type"]]
    message = {"type": data["type"]}
    for name, check in {**required, **optional}.items():
        if data.get(name) is None:
            if name in required:
                raise BadMessage("missing_field")
        elif not check(data[name]):
            raise BadMessage("bad_field")
        else:
            message[name] = data[name]
    return message


@dataclass(frozen=True)
class Frame:
    seq: int
    t_ms: int  # the phone's clock
    pcm: bytes  # 16 kHz, mono, signed 16-bit little-endian


def parse_frame(raw: bytes) -> Frame | None:
    """A microphone frame, or None for a kind this version doesn't know."""
    if len(raw) > MAX_MESSAGE:
        raise BadMessage("too_big")
    if len(raw) < _HEADER.size:
        raise BadMessage("short_frame")
    kind, _flags, _reserved, seq, t_ms = _HEADER.unpack_from(raw)
    if kind != AUDIO:
        return None
    pcm = raw[_HEADER.size :]
    if len(pcm) % 2:
        raise BadMessage("odd_frame")
    return Frame(seq, t_ms, pcm)


def make_frame(seq: int, t_ms: int, pcm: bytes) -> bytes:
    return _HEADER.pack(AUDIO, 0, 0, seq, t_ms) + pcm
