import json
import os
import signal
import socket
import subprocess
import sys
import urllib.request
from types import SimpleNamespace

import pytest

from ai_live_interpreter_console import desktop
from ai_live_interpreter_console.__main__ import main


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_one_console_at_a_time(tmp_path):
    port = str(free_port())
    command = [sys.executable, "-m", "ai_live_interpreter_console", "--port", port, "--data-dir", str(tmp_path), "--no-browser"]
    env = {**os.environ, "AI_LIVE_INTERPRETER_CONSOLE_LANG": "zh-TW"}
    first = subprocess.Popen(command, stdout=subprocess.PIPE, encoding="utf-8", env=env,
                             **({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}))
    try:
        assert first.stdout.readline().strip() == f"http://127.0.0.1:{port}/" and "請保持這個視窗開啟" in first.stdout.readline()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/healthz", timeout=5) as answer:
            assert json.load(answer)["app"] == "ai-live-interpreter-console"
        second = subprocess.run(command, capture_output=True, encoding="utf-8", env=env, timeout=30)
        assert second.returncode == 0 and "主控台已經在執行" in second.stdout
        first.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
        assert first.wait(10) == 0
    finally:
        first.kill()
        first.wait()
        first.stdout.close()


def test_port_of_another_program(tmp_path, capsys):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        assert main(["--port", str(other.getsockname()[1]), "--data-dir", str(tmp_path), "--no-browser"]) == 2


@pytest.mark.parametrize("system", ["darwin", "win32"])
def test_file_dialog(system):
    asked = []

    def run(answers):
        def go(command, **options):
            asked.append(command)
            return SimpleNamespace(**{"returncode": 0, "stdout": "", "stderr": "", **answers.pop(0)})
        return go

    assert desktop.choose_file('a "b"', desktop.CONFIGS, system, run([{"stdout": "/x/王.yml\n"}])) == "/x/王.yml"
    if system == "darwin":
        assert '\\"b\\"' in asked[0][2]
        assert desktop.choose_file("t", desktop.ZIPS, system, run([{"returncode": 1, "stderr": "User canceled. (-128)"}])) == ""
        assert desktop.choose_file("t", desktop.ZIPS, system, run([{"returncode": 1, "stderr": "(-1743)"}, {"stdout": "/y.yml\n"}])) == "/y.yml"
    else:
        assert desktop.choose_file("t", desktop.ZIPS, system, run([{}])) == ""
    with pytest.raises(desktop.NoDialog):
        desktop.choose_file("t", desktop.ZIPS, system, run([{"returncode": 2, "stderr": "no"}]))


@pytest.mark.parametrize("given, language", [("zh-TW", "zh-TW"), ("zh_CN.UTF-8", "zh-TW"), ("en", "en"), ("de-DE", "en")])
def test_language_of_the_start_file(given, language, monkeypatch):
    monkeypatch.setenv("AI_LIVE_INTERPRETER_CONSOLE_LANG", given)
    desktop.system_language.cache_clear()
    assert desktop.system_language() == language
    desktop.system_language.cache_clear()


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS")
@pytest.mark.parametrize("said, language", [('(\n    "zh-Hant-TW",\n    "en-TW"\n)\n', "zh-TW"), ('(\n    "en-TW",\n    "zh-Hant-TW"\n)\n', "en")])
def test_language_of_a_mac(said, language, monkeypatch):
    monkeypatch.delenv("AI_LIVE_INTERPRETER_CONSOLE_LANG", raising=False)
    monkeypatch.setattr(desktop.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=said))
    desktop.system_language.cache_clear()
    assert desktop.system_language() == language
    desktop.system_language.cache_clear()
