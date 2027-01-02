"""Plays Core's part: prints the lines in fake.json of its folder, then waits until stdin closes. Writes down how it was started."""
import json, os, pathlib, sys, time

here = pathlib.Path.cwd()
plan = json.loads((here / "fake.json").read_text(encoding="utf-8"))
with open(here / "started.jsonl", "a", encoding="utf-8") as file:
    file.write(json.dumps({"args": sys.argv[1:], "env": sorted(k for k in os.environ if "API_KEY" in k or k.startswith("AI_INTERPRETER_")),
                           "path": os.environ["PATH"]}) + "\n")
if "--check" in sys.argv:
    part = sys.argv[sys.argv.index("--check") + 1]
    port = sys.argv[sys.argv.index("--port") + 1]
    answer = plan["check"].get(f"{part}:{port}") or plan["check"][part]
    print("CHECK_JSON", json.dumps({"part": part, **answer}))
    sys.exit(0 if answer["ok"] else 2)
for wait, line in plan["lines"]:
    time.sleep(wait)
    print(line, flush=True)
if "exit" in plan:
    print("details for the log", file=sys.stderr)
    sys.exit(plan["exit"])
sys.stdin.read()
print("goodbye", file=sys.stderr)
