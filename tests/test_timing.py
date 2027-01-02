import importlib.util
import json
from pathlib import Path

from ai_live_interpreter.timing import Timing

spec = importlib.util.spec_from_file_location("report", Path(__file__).parent.parent / "tools/latency_report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def test_report(tmp_path, capsys):
    events = [(0, "start", {}), (0.5, "text", {}), (1.2, "first_word", {"lang": "en"}), (1, "text", {}), (4.6, "ended", {"quiet": 0.6}),
              (5, "committed", {}), (5.5, "translated", {"lang": "en", "failed": False}), (6, "translated", {"lang": "ja", "failed": True})]
    file = tmp_path / "e.jsonl"
    file.write_text("\n".join(json.dumps({"t": t, "what": w, "segment": "s1", **more}) for t, w, more in events), encoding="utf-8")
    report.main([file])
    rows = {line[:42].strip(): line[42:].split() for line in capsys.readouterr().out.splitlines()[1:]}
    assert rows["Speech starts -> own text"] == ["0.50", "0.50", "1"]
    assert rows["Speech starts -> first translated words"][2] == "2"
    assert rows["Speech ends -> own final text"][0] == "1.00" and rows["Speech ends -> final translation"] == ["1.50", "1.50", "1"]


def test_nothing_is_written_by_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Timing(None)(what="start", segment="s1")
    assert list(tmp_path.iterdir()) == []
    timing = Timing("data")
    timing(what="start", segment="s1", lang="en")
    timing.close()
    timing(what="committed", segment="s1")  # a sentence that is cut off by stopping: ignored
    (file,) = tmp_path.glob("data/runs/*/events.jsonl")
    assert json.loads(file.read_text(encoding="utf-8"))["what"] == "start"
