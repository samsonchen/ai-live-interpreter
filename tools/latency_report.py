"""How long each step took, from the events.jsonl files that --data-dir makes (docs/design.md §7.6).

  uv run tools/latency_report.py DATA_DIR/runs/*/events.jsonl
"""

import json
import sys
from collections import defaultdict


def measure(events):
    """Seconds for each step, from the events of one run."""
    segments = defaultdict(lambda: {"first": {}, "done": {}})
    for e in events:
        s = segments[e["segment"]]
        match e["what"]:
            case "start":
                s["start"] = e["t"]
            case "text":
                s.setdefault("text", e["t"])
            case "ended":
                s["spoken"] = e["t"] - e["quiet"]
            case "committed":
                s["final"] = e["t"]
            case "first_word":
                s["first"][e["lang"]] = e["t"]
            case "translated":
                s["first"].setdefault(e["lang"], e["t"])
                if not e["failed"]:
                    s["done"][e["lang"]] = e["t"]
    result = defaultdict(list)
    for s in segments.values():
        if "final" not in s or "start" not in s:
            continue
        result["Speech starts -> own text"].append(s.get("text", s["final"]) - s["start"])
        result["Speech starts -> first translated words"] += [t - s["start"] for t in s["first"].values()]
        if "spoken" in s:
            result["Speech ends -> own final text"].append(s["final"] - s["spoken"])
            result["Speech ends -> final translation"] += [t - s["spoken"] for t in s["done"].values()]
    return result


def main(paths):
    total = defaultdict(list)
    for path in paths:
        with open(path, encoding="utf-8") as file:
            for name, times in measure(map(json.loads, file)).items():
                total[name] += times
    print(f"{'':42}{'median':>8}{'95%':>8}{'count':>7}")
    for name, times in total.items():
        times.sort()
        if times:
            print(f"{name:42}{times[len(times) // 2]:8.2f}{times[min(len(times) - 1, int(len(times) * 0.95))]:8.2f}{len(times):7}")


if __name__ == "__main__":
    main(sys.argv[1:]) if sys.argv[1:] else sys.exit(__doc__)
