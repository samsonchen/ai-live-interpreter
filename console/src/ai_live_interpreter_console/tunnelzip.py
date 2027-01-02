"""A named tunnel as one zip: its config file (.yml) and its credentials (<tunnel ID>.json). Checks it and puts both into ~/.cloudflared.

Adapted from simple-ars. The .json is a secret: nothing of it goes into a message, a log or a page.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

LIMIT = 1_048_576
CREDENTIALS = re.compile(r"([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})\.json")
CONFIG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.ya?ml", re.IGNORECASE)
RESERVED = re.compile(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", re.IGNORECASE)  # not file names on Windows
NAMED_CREDENTIALS = re.compile(rb"^credentials-file:.*$", re.MULTILINE)


class BadZip(Exception):
    """`reason` is a fixed code; the page has a text for each."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class TunnelZip:
    config_name: str
    config: bytes
    credentials_name: str
    credentials: bytes = field(repr=False)

    def files(self, folder: Path) -> dict[str, bytes]:
        """As they will be written: the config may name the credentials where they were on another computer."""
        here = b"credentials-file: " + json.dumps(str(folder / self.credentials_name), ensure_ascii=False).encode()
        return {self.config_name: NAMED_CREDENTIALS.sub(lambda _: here, self.config), self.credentials_name: self.credentials}


def read(path: Path) -> TunnelZip:
    try:
        if path.stat().st_size > LIMIT:
            raise BadZip("too_big")
        with zipfile.ZipFile(path) as archive:
            # A Mac adds files of its own; both files may also be in one folder.
            entries = [e for e in archive.infolist() if not e.is_dir() and not e.filename.startswith("__MACOSX/") and not e.filename.endswith(".DS_Store")]
            names = [e.filename.replace("\\", "/").rpartition("/") for e in entries]
            configs = [(e, n[2]) for e, n in zip(entries, names, strict=True) if CONFIG.fullmatch(n[2]) and not RESERVED.fullmatch(n[2])]
            secrets = [(e, n[2]) for e, n in zip(entries, names, strict=True) if CREDENTIALS.fullmatch(n[2])]
            if len(entries) != 2 or len(configs) != 1 or len(secrets) != 1 or names[0][0] != names[1][0]:
                raise BadZip("shape")
            if any(e.file_size > LIMIT for e in entries):
                raise BadZip("too_big")
            config, credentials = archive.read(configs[0][0]), archive.read(secrets[0][0])
    except (RuntimeError, NotImplementedError, zlib.error) as error:
        raise BadZip("packed") from error
    except zipfile.BadZipFile as error:
        raise BadZip("not_zip") from error
    except OSError as error:
        raise BadZip("cant_read") from error
    name, secret = configs[0][1], secrets[0][1]
    tunnel = CREDENTIALS.fullmatch(secret)[1].lower()
    try:
        said = yaml.safe_load(config.decode("utf-8-sig"))
        hosts = [str(r["hostname"]) for r in said["ingress"] if isinstance(r, dict) and r.get("hostname")]
        theirs = str(said["tunnel"]).strip().lower()
    except (UnicodeDecodeError, yaml.YAMLError, KeyError, TypeError):
        raise BadZip("config") from None  # without the cause: it quotes the file
    try:
        inside = str(json.loads(credentials)["TunnelID"]).strip().lower()
    except (ValueError, KeyError, TypeError):
        raise BadZip("credentials") from None
    if not hosts:
        raise BadZip("config")
    if not tunnel == theirs == inside:
        raise BadZip("other_tunnel")
    if name.lower() in ("config.yml", "config.yaml"):  # with this name, temporary addresses would stop working
        name = f"{tunnel}.yml"
    return TunnelZip(name, config, secret, credentials)


def different(tunnel: TunnelZip, folder: Path) -> list[str]:
    """Files that are already there with other contents."""
    out = []
    for name, data in tunnel.files(folder).items():
        try:
            if (folder / name).exists() and (folder / name).read_bytes() != data:
                out.append(name)
        except OSError:
            out.append(name)
    return out


def install(tunnel: TunnelZip, folder: Path) -> Path:
    """Returns the config file. Only this user can read the files."""
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name, data in reversed(tunnel.files(folder).items()):
            number, temporary = tempfile.mkstemp(dir=folder, prefix=".import-")  # 0600
            try:
                with os.fdopen(number, "wb") as file:
                    file.write(data)
                os.replace(temporary, folder / name)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise
    except OSError as error:
        raise BadZip("cant_write") from error
    return folder / tunnel.config_name
