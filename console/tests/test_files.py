import json
import os
import stat
from pathlib import Path

import pytest

from ai_live_interpreter.config import Config, load_env_file
from ai_live_interpreter_console.files import VALUES, NotUsable, Store, base_dir


def test_folders_of_each_system():
    home = Path("/home/x")
    assert base_dir("darwin", {}, home) == home / "Library/Application Support/ai-live-interpreter-console"
    assert base_dir("win32", {"APPDATA": "/roaming"}, home) == Path("/roaming/ai-live-interpreter-console")


def test_core_reads_what_console_writes(folder):
    store = Store(folder)
    store.set_values({"elevenlabs_key": " sk_1 ", "anthropic_key": "sk-ant-2=", "stt_url": "http://192.168.1.20:8001/v1", "stt_model": "Qwen/Q-1.7B",
                      "llm_url": "https://x.example.com:8002", "llm_key": "k$%&"})
    env = {}
    load_env_file(folder / ".env", env)
    config = Config().read_environment(env)
    assert (config.stt_key, config.anthropic_key) == ("sk_1", "sk-ant-2=")
    assert (config.local_stt.url, config.local_stt.model, config.local_llm.key) == ("http://192.168.1.20:8001/v1", "Qwen/Q-1.7B", "k$%&")
    if os.name != "nt":
        assert stat.S_IMODE((folder / ".env").stat().st_mode) == 0o600


def test_secrets_are_only_there_or_not(folder):
    store = Store(folder)
    store.set_values({name: "http://secret.example.com" if name.endswith("_url") else "secret" for name in VALUES})
    shown = store.shown()
    assert [name for name, value in shown.items() if value is True] == [name for name, (_, secret) in VALUES.items() if secret]


def test_replace_remove_and_keep_other_lines(folder):
    (folder / ".env").write_text("# mine\nAI_INTERPRETER_TRANSLATE_MODEL=m\nAI_INTERPRETER_ANTHROPIC_API_KEY=old\n", encoding="utf-8")
    store = Store(folder)
    store.set_values({"anthropic_key": "new", "elevenlabs_key": "e"})
    store.set_values({"elevenlabs_key": ""})
    assert (folder / ".env").read_text(encoding="utf-8") == "# mine\nAI_INTERPRETER_TRANSLATE_MODEL=m\nAI_INTERPRETER_ANTHROPIC_API_KEY=new\n"


@pytest.mark.parametrize("name, value", [("anthropic_key", "a\nAI_INTERPRETER_HOST_KEY=x"), ("anthropic_key", "a b"), ("anthropic_key", "a#b"),
                                         ("anthropic_key", '"a'), ("anthropic_key", "金鑰"), ("anthropic_key", 5), ("stt_url", "192.168.1.20:8001"),
                                         ("host_key", "x")])
def test_values_that_would_break_the_file(folder, name, value):
    with pytest.raises(NotUsable):
        Store(folder).set_values({"elevenlabs_key": "fine", name: value})
    assert not (folder / ".env").exists()


def test_settings_survive_a_restart_and_bad_ones_are_ignored(folder):
    Store(folder).change({"tunnel": "named", "tunnel_config": "C:\\Users\\王\\my tunnel.yml", "port": 8100})
    assert Store(folder).settings["tunnel_config"] == "C:\\Users\\王\\my tunnel.yml"
    (folder / "settings.json").write_text(json.dumps({"stt": "x", "port": True, "translator": "local", "new": 1}), encoding="utf-8")
    settings = Store(folder).settings
    assert (settings["stt"], settings["port"], settings["translator"]) == ("elevenlabs", 8000, "local") and "new" not in settings
    (folder / "settings.json").write_text("[broken", encoding="utf-8")
    assert Store(folder).settings["stt"] == "elevenlabs"
    for name, value in (("stt", "fake"), ("port", 80), ("port", "8000"), ("tunnel_config", 1), ("unknown", "")):
        with pytest.raises(NotUsable):
            Store(folder).change({name: value})
