"""Makes the two zips that people download, from a commit: Core, Console, a start file and the guides. Publishes nothing.

  uv run console/tools/package.py [--commit HEAD] [--out console/dist]
"""
from __future__ import annotations

import argparse
import io
import subprocess
import tarfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NEEDED = ("LICENSE", "README.md", "pyproject.toml", "uv.lock", "src/", "console/README.md", "console/pyproject.toml", "console/uv.lock", "console/src/")
START = {"mac": "Start AI Live Interpreter.command", "windows": "Start AI Live Interpreter.bat"}
GUIDES = {"console/docs/quick-start.md": "Quick start.md", "console/docs/quick-start.zh-TW.md": "快速入門.md"}


def committed(commit: str) -> dict[str, bytes]:
    archive = subprocess.run(["git", "archive", "--format=tar", commit], cwd=ROOT, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}


def contents(files: dict[str, bytes], system: str) -> dict[str, tuple[bytes, int]]:
    """Path in the zip -> (content, file mode)."""
    out = {f"app/{name}": (data, 0o644) for name, data in files.items() if name.startswith(NEEDED)}
    start = files[f"console/launchers/{START[system]}"].replace(b"\r\n", b"\n")
    out[START[system]] = (start.replace(b"\n", b"\r\n") if system == "windows" else start, 0o755)
    return out | {to: (files[name], 0o644) for name, to in GUIDES.items()}


def build(files: dict[str, bytes], out: Path) -> list[Path]:
    version = tomllib.loads(files["console/pyproject.toml"].decode())["project"]["version"]
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for system in START:
        folder = f"ai-live-interpreter-{version}"
        made.append(out / f"{folder}-{system}.zip")
        with zipfile.ZipFile(made[-1], "w", zipfile.ZIP_DEFLATED) as archive:
            for name, (data, mode) in sorted(contents(files, system).items()):
                info = zipfile.ZipInfo(f"{folder}/{name}", (2027, 1, 1, 0, 0, 0))
                info.create_system, info.external_attr, info.compress_type = 3, (0o100000 | mode) << 16, zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
    return made


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--out", type=Path, default=ROOT / "console/dist")
    args = parser.parse_args()
    for path in build(committed(args.commit), args.out):
        print(path)
