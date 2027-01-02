"""The website: both languages say the same things, and every link and picture on it exists."""

import re
from pathlib import Path

import pytest

from ai_live_interpreter.chinese import taiwan

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = ["index.html", "quick-start.html"]


def ids(text):
    return re.findall(r'\bid="([\w-]+)"', text)


@pytest.mark.parametrize("page", [*PAGES, *(f"zh-tw/{p}" for p in PAGES)])
def test_links_and_pictures(page):
    path = SITE / page
    text = path.read_text(encoding="utf-8")
    for target in re.findall(r'(?:href|src)="([^"]+)"', text):
        file, _, part = target.partition("#")
        if file.startswith("https://github.com/samsonchen/ai-live-interpreter/blob/main/"):
            assert (ROOT / file.partition("/main/")[2]).is_file(), target
        if file.startswith("http"):
            continue
        there = (path.parent / file).resolve() if file else path
        there = there / "index.html" if there.is_dir() else there
        assert there.is_file(), target
        assert not part or part in ids(there.read_text(encoding="utf-8")), target
    assert all(re.search(r' alt="[^"]+"', tag) for tag in re.findall(r"<img[^>]+>", text))


@pytest.mark.parametrize("page", PAGES)
def test_same_parts_in_both_languages(page):
    english, chinese = ((SITE / folder / page).read_text(encoding="utf-8") for folder in ("", "zh-tw"))
    assert ids(english) == ids(chinese)
    for tag in ("<li", "<section", "<h3", "<img", "<td", "<p"):
        assert english.count(tag) == chinese.count(tag), tag
    assert taiwan(chinese, "zh-TW").replace("臺", "台") == chinese  # never Simplified Chinese
