import json
import os
import stat
import zipfile

import pytest
import yaml

from ai_live_interpreter.tunnel import read_config
from ai_live_interpreter_console import tunnelzip

ID = "0a1b2c3d-1111-2222-3333-444455556666"
CONFIG = (f"tunnel: {ID}\ncredentials-file: /Users/somebody/.cloudflared/{ID}.json\ningress:\n  - hostname: talk.example.com\n"
          "    service: http://127.0.0.1:8000\n  - service: http_status:404\n")
SECRET = json.dumps({"AccountTag": "a", "TunnelSecret": "s3cret", "TunnelID": ID})


def make(tmp_path, files):
    path = tmp_path / "tunnel.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def good(tmp_path, config="talk.yml", folder=""):
    return make(tmp_path, {f"{folder}{config}": CONFIG, f"{folder}{ID}.json": SECRET})


@pytest.mark.parametrize("extra", ["", "my tunnel/"])
def test_core_can_use_what_is_installed(tmp_path, extra):
    path = good(tmp_path, folder=extra)
    with zipfile.ZipFile(path, "a") as archive:  # as a Mac makes it
        archive.writestr("__MACOSX/._talk.yml", "x")
    folder = tmp_path / "使用者 1" / ".cloudflared"
    tunnel = tunnelzip.read(path)
    assert "s3cret" not in repr(tunnel) and tunnelzip.different(tunnel, folder) == []
    config = tunnelzip.install(tunnel, folder)
    assert read_config(str(config), 8000) == "https://talk.example.com"
    assert yaml.safe_load(config.read_text(encoding="utf-8"))["credentials-file"] == str(folder / f"{ID}.json")
    assert sorted(p.name for p in folder.iterdir()) == sorted([f"{ID}.json", "talk.yml"])
    if os.name != "nt":
        assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in folder.iterdir())
    assert tunnelzip.different(tunnel, folder) == []  # the same again needs no question
    config.write_text("mine", encoding="utf-8")
    assert tunnelzip.different(tunnel, folder) == ["talk.yml"]


def test_a_name_that_would_stop_temporary_addresses(tmp_path):
    assert tunnelzip.read(good(tmp_path, "config.yml")).config_name == f"{ID}.yml"


@pytest.mark.parametrize("files, reason", [
    ({"talk.yml": CONFIG}, "shape"), ({"talk.yml": CONFIG, f"{ID}.json": SECRET, "readme.txt": ""}, "shape"),
    ({"a/talk.yml": CONFIG, f"b/{ID}.json": SECRET}, "shape"), ({"nul.yml": CONFIG, f"{ID}.json": SECRET}, "shape"),
    ({"talk.yml": CONFIG, "secret.json": SECRET}, "shape"), ({"talk.yml": "a: [", f"{ID}.json": SECRET}, "config"),
    ({"talk.yml": f"tunnel: {ID}", f"{ID}.json": SECRET}, "config"), ({"talk.yml": CONFIG, f"{ID}.json": "s3cret"}, "credentials"),
    ({"talk.yml": CONFIG, f"{ID[:-1]}7.json": SECRET}, "other_tunnel"), ({"talk.yml": CONFIG.replace("0a1b", "ffff", 1), f"{ID}.json": SECRET}, "other_tunnel"),
    ({"talk.yml": CONFIG + "#" * tunnelzip.LIMIT, f"{ID}.json": SECRET}, "too_big")])
def test_bad_zips(tmp_path, files, reason):
    with pytest.raises(tunnelzip.BadZip) as error:
        tunnelzip.read(make(tmp_path, files))
    assert error.value.reason == reason and "s3cret" not in str(error.value)


def test_not_a_zip(tmp_path):
    (tmp_path / "x.zip").write_text("hello", encoding="utf-8")
    for name, reason in (("x.zip", "not_zip"), ("none.zip", "cant_read")):
        with pytest.raises(tunnelzip.BadZip, match=reason):
            tunnelzip.read(tmp_path / name)
