import json
import sys
import time
from pathlib import Path

import pytest

from ai_live_interpreter_console.files import Store, data_dir
from ai_live_interpreter_console.session import Session

FAKE = [sys.executable, str(Path(__file__).with_name("fake_core.py"))]
READY = 'READY_JSON {"version": "1", "port": 8000, "host_url": "http://localhost:8000/host?key=s", "join_url": "https://192.168.1.20:8000/j/a"}'


@pytest.fixture
def folder(tmp_path):
    return data_dir(str(tmp_path / "資料 folder"))


@pytest.fixture
def plan(folder):
    def write(lines=(), check=None, **more):
        (folder / "fake.json").write_text(json.dumps({"lines": [[0, x] if isinstance(x, str) else x for x in lines], "check": check or {}, **more}),
                                          encoding="utf-8")
    write()
    return write


@pytest.fixture
def session(folder, plan):
    session = Session(Store(folder), FAKE)
    yield session
    session.stop()


def until(what, seconds=10):
    end = time.monotonic() + seconds
    while not (found := what()):
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.02)
    return found


def started(folder):
    return [json.loads(line) for line in (folder / "started.jsonl").read_text(encoding="utf-8").splitlines()]
