import importlib.util
import zipfile
from pathlib import Path

CONSOLE = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("package", CONSOLE / "tools/package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


def working_copy():
    """The files as they are now, committed or not."""
    root = CONSOLE.parent
    names = [*package.GUIDES, *(f"console/launchers/{n}" for n in package.START.values())]
    for needed in package.NEEDED:
        path = root / needed
        names += [p.relative_to(root).as_posix() for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts] if path.is_dir() else [needed]
    return {name: (root / name).read_bytes() for name in names} | {".env": b"SECRET", "console/tests/x.py": b"", "docs/design.md": b""}


def test_zips(tmp_path):
    for path, system in zip(package.build(working_copy(), tmp_path), ("mac", "windows"), strict=True):
        with zipfile.ZipFile(path) as archive:
            names = {n.split("/", 1)[1]: n for n in archive.namelist()}
            assert {"app/uv.lock", "app/console/uv.lock", "app/src/ai_live_interpreter/static/tokens.css", "Quick start.md", "快速入門.md",
                    "app/console/src/ai_live_interpreter_console/static/i18n/zh-TW.json"} <= names.keys()
            assert not any(".env" in n or "tests" in n or "docs" in n or "pycache" in n for n in names)
            start = names[package.START[system]]
            data = archive.read(start)
            if system == "mac":
                assert archive.getinfo(start).external_attr >> 16 & 0o111 and b"\r" not in data
            else:
                assert data.count(b"\r\n") == data.count(b"\n") and not data.startswith(b"\xef\xbb\xbf")


def test_start_files_say_the_same():
    """And both pass the language on, and use the Python that the tests use."""
    python = (CONSOLE.parent / ".python-version").read_text().strip()
    for name in package.START.values():
        text = (CONSOLE / "launchers" / name).read_text(encoding="utf-8")
        assert "正在為這個使用者安裝 uv" in text and "AI_LIVE_INTERPRETER_CONSOLE_LANG" in text and f"--python {python} --frozen --no-dev" in text
