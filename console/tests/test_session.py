import json
import socket
import subprocess
import sys
import urllib.request

from ai_live_interpreter_console.files import Store
from ai_live_interpreter_console.session import Session
from conftest import READY, started, until


def test_from_start_to_stop(session, folder, plan, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "elsewhere")
    monkeypatch.setenv("AI_INTERPRETER_HOST_KEY", "elsewhere")
    plan(["some text for people", READY, 'PROGRESS_JSON {"stage": "tunnel_testing", "tunnel": "quick", "attempt": 1, "attempts": 5}', "NEW_JSON {}",
          "TUNNEL_JSON broken"])
    assert session.state() == {"state": "idle"}
    assert session.start() and not session.start()
    state = until(lambda: (s := session.state()).get("progress") and s)
    assert state["state"] == "running" and state["tunnel_state"] == "starting" and state["seconds"] == 0
    assert state["progress"] == {"stage": "tunnel_testing", "attempt": 1, "attempts": 5}
    session.stop()
    assert session.state() == {"state": "idle"}
    assert "goodbye" in (folder / "logs" / "core.log").read_text(encoding="utf-8")  # it ended by itself
    how = started(folder)[0]
    assert how["env"] == [] and how["path"].endswith(str(folder / "bin"))
    assert how["args"][:8] == ["--stt", "elevenlabs", "--translator", "anthropic", "--port", "8000", "--tunnel", "quick"]
    assert "--stop-when-stdin-closes" in how["args"] and "--no-browser" in how["args"]


def test_tunnel_changes(session, plan):
    plan([READY, 'TUNNEL_JSON {"tunnel": "quick", "state": "ready", "join_url": "https://a.trycloudflare.com/j/a"}',
          [0.4, 'TUNNEL_JSON {"tunnel": "quick", "state": "down", "code": "cloudflared_ended", "text": "x", "join_url": "https://192.168.1.20:8000/j/a"}']])
    session.start()
    state = until(lambda: (s := session.state()).get("tunnel_state") == "ready" and s)
    assert state["join_url"] == "https://a.trycloudflare.com/j/a" and state["tunnel_problem"] is None
    state = until(lambda: (s := session.state())["tunnel_state"] == "down" and s)
    assert state["tunnel_problem"] == "cloudflared_ended" and "192.168" in state["join_url"]


def test_host_page_in_the_computers_language_or_the_chosen_one(session, folder, plan, monkeypatch):
    monkeypatch.setattr("ai_live_interpreter_console.session.system_language", lambda: "zh-TW")
    for chosen, language in (("", "zh-TW"), ("en", "en")):
        session.store.change({"language": chosen})
        session.start()
        until(lambda: (folder / "started.jsonl").exists() and len(started(folder)) == (1 if not chosen else 2))
        session.stop()
        args = started(folder)[-1]["args"]
        assert args[args.index("--ui-language") + 1] == language


def test_problem_at_the_start_and_a_crash(session, plan):
    plan(['PROBLEM_JSON {"code": "port_in_use", "text": "t", "port": 8000}'], exit=2)
    session.start()
    assert until(lambda: session.state().get("problem")) == {"code": "port_in_use", "text": "t", "port": 8000}
    plan([READY], exit=1)
    session.start()
    until(lambda: session.state() == {"state": "idle", "problem": {"code": "stopped"}})
    plan([READY], exit=0)  # ended on the host page
    session.start()
    until(lambda: session.state() == {"state": "idle"})


def test_stop_while_it_starts(session, plan):
    plan([[0.3, "nothing yet"]])
    session.start()
    assert session.state()["state"] == "starting"
    session.stop()
    assert session.state() == {"state": "idle"}


def test_check(session, plan):
    plan(check={"stt": {"ok": False, "code": "key_refused", "text": "t"}, "translator": {"ok": True, "label": "Claude"}})
    assert session.check("stt")["code"] == "key_refused" and session.check("translator")["label"] == "Claude"
    assert session.check("tunnel") == {"ok": False, "code": "stopped"}  # it crashed


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_with_the_real_core(folder):
    """Keys are only used when somebody speaks, so this needs no network."""
    store = Store(folder)
    session = Session(store)
    store.change({"tunnel": "none", "port": free_port()})
    session.start()
    problem = until(lambda: session.state().get("problem"), 30)
    assert problem["code"] == "setting_missing" and len(problem["settings"]) == 2
    store.set_values({"elevenlabs_key": "x", "anthropic_key": "y"})
    session.start()
    try:
        state = until(lambda: (s := session.state())["state"] == "running" and s, 30)
        with urllib.request.urlopen(f"http://127.0.0.1:{store.settings['port']}/api/healthz", timeout=5) as answer:
            assert json.load(answer)["ok"]
        assert "/host?key=" in state["host_url"]
    finally:
        session.stop()
    assert session.state() == {"state": "idle"}


def test_core_ends_when_console_is_killed(folder):
    store = Store(folder)
    port = free_port()
    store.change({"tunnel": "none", "port": port})
    store.set_values({"elevenlabs_key": "x", "anthropic_key": "y"})
    code = ("import sys, time; from pathlib import Path\nfrom ai_live_interpreter_console.files import Store\n"
            "from ai_live_interpreter_console.session import Session\ns = Session(Store(Path(sys.argv[1]))); s.start()\n"
            "while s.state()['state'] != 'running': time.sleep(.05)\nprint('up', flush=True); time.sleep(60)")
    console = subprocess.Popen([sys.executable, "-c", code, str(folder)], stdout=subprocess.PIPE, text=True)
    assert console.stdout.readline() == "up\n"
    console.kill()
    console.wait()
    console.stdout.close()

    def gone():
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", port)) != 0
    until(gone, 15)
