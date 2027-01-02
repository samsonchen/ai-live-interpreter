"""What programs that start this one rely on (docs/for-ai-agents.md)."""

import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from ai_live_interpreter import check, status
from ai_live_interpreter.__main__ import main
from ai_live_interpreter.stt.base import QUOTA, SttError
from ai_live_interpreter.translate.base import KEY_REFUSED, TranslateError

ROOT = Path(__file__).parent.parent
AGENTS = (ROOT / "docs/for-ai-agents.md").read_text(encoding="utf-8")


def lines(text):
    return [(name, json.loads(rest)) for name, _, rest in (line.partition(" ") for line in text.splitlines()) if name in status.NAMES]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def clean(monkeypatch, tmp_path):
    for name in list(os.environ):
        if name.startswith("AI_INTERPRETER_") or name in ("ELEVENLABS_API_KEY", "ANTHROPIC_API_KEY"):
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


def run_main(capsys, *argv):
    with pytest.raises(SystemExit) as ended:
        main(list(argv))
    said = capsys.readouterr()
    return ended.value.code, lines(said.out), said


def test_every_code_and_line_is_documented():
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src").rglob("*.py"))
    codes = set(re.findall(r'(?:Problem|last_code)(?:\(| = )"(\w+)"', source)) | set(check.SAYS) | {"model_unknown", "model_choose"}
    assert len(codes) > 15
    assert codes == set(re.findall(r"^\| `(\w+)` \| [^`]", AGENTS, re.MULTILINE)) - set(status.NAMES)
    assert all(f"`{name}`" in AGENTS for name in status.NAMES)


def test_missing_keys_have_a_code(clean, capsys):
    code, told, said = run_main(capsys, "--no-browser")
    assert code == 2 and "Missing in .env" in said.err
    assert [(n, f["code"], f["settings"]) for n, f in told] == [
        ("PROBLEM_JSON", "setting_missing", ["AI_INTERPRETER_ELEVENLABS_STT_API_KEY", "AI_INTERPRETER_ANTHROPIC_API_KEY"])]


def test_port_in_use_has_a_code(clean, capsys):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        code, told, _ = run_main(capsys, "--stt", "fake", "--translator", "fake", "--no-browser", "--port", str(port))
    assert code == 2 and told[0][1]["code"] == "port_in_use" and told[0][1]["port"] == port


def test_check_goes_on_after_a_problem(clean, capsys):
    code, told, _ = run_main(capsys, "--check", "--translator", "fake", "--cloudflare-tunnel-config", "gone.yml")
    assert code == 2
    assert [(f["part"], f["ok"], f.get("code")) for _, f in told] == [
        ("stt", False, "setting_missing"), ("translator", True, None), ("tunnel", False, "config_unreadable")]


def test_check_of_one_part(clean, capsys):
    code, told, _ = run_main(capsys, "--check", "translator", "--translator", "fake")
    assert code == 0 and [f["part"] for _, f in told] == ["translator"]


def test_check_tells_why_a_service_refuses():
    class Recognizer:
        async def check(self): raise SttError(QUOTA)

    class Translator:
        label = "x"

        def __init__(self, error): self.error = error

        async def translate(self, job):
            if self.error:
                raise self.error
            yield " "

        async def close(self): ...

    for call, code in ((check.check_stt(Recognizer()), "quota"), (check.check_translator(Translator(TranslateError(KEY_REFUSED))), "key_refused"),
                       (check.check_translator(Translator(None)), "refused")):
        with pytest.raises(status.SetupProblem) as problem:
            asyncio.run(call)
        assert problem.value.code == code


def test_stops_when_stdin_closes(tmp_path):
    port = free_port()
    program = subprocess.Popen([sys.executable, "-m", "ai_live_interpreter", "--stt", "fake", "--translator", "fake", "--no-browser", "--port",
                                str(port), "--stop-when-stdin-closes"], cwd=tmp_path, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        while not (line := program.stdout.readline()).startswith("READY_JSON"):
            assert line
        ready = lines(line)[0][1]
        assert ready["port"] == port and ready["host_url"].startswith(f"http://localhost:{port}/host?key=") and "/j/" in ready["join_url"]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/healthz", timeout=5) as answer:
            assert json.load(answer) == {"ok": True, "version": ready["version"]}
        program.stdin.close()
        assert program.wait(10) == 0
    finally:
        program.kill()
        program.wait()
        program.stdout.close()
