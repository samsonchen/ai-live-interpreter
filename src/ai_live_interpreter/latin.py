"""Tells the languages in Latin letters apart, by common words and, for other words, groups of three letters.

The numbers in latin.json are made by tools/build_latin_words.py: for each language, how unlikely a word is there, compared
with the language where it is most common (10 × natural logarithm). One clear word is worth about 50.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import cache
from pathlib import Path

FILE = Path(__file__).with_name("latin.json")
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
CLEAR = 40  # from here on, a text is surely in another language
MOST, MOST_UNKNOWN = 50, 20  # what one word can add: no single word decides against all the others


@cache
def data() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def words(text: str) -> list[str]:
    return [w.replace("’", "'") for w in WORD.findall(unicodedata.normalize("NFC", text).casefold())]


def groups(word: str) -> list[str]:
    word = f"^{word}$"
    return [word[i : i + 3] for i in range(len(word) - 2)]


def _unlikely(word: str) -> list[float]:
    known = data()
    if word in known["words"]:
        return [min(x, MOST) for x in known["words"][word]]
    found = [known["groups"][g] for g in groups(word) if g in known["groups"]]
    if not found:
        return [0] * len(known["languages"])
    sums = [sum(column) for column in zip(*found, strict=True)]
    return [min((x - min(sums)) / 2, MOST_UNKNOWN) for x in sums]


def _totals(said: list[str]) -> list[float]:
    return [sum(column) for column in zip(*map(_unlikely, said), strict=True)]


def most_likely(text: str) -> str | None:
    """The language that the words fit best."""
    if not (said := words(text)):
        return None
    totals = _totals(said)
    return data()["languages"][totals.index(min(totals))]


def another(text: str, lang: str) -> bool:
    """Is the text clearly in another language in Latin letters than `lang`?

    A single English word doesn't count: "Sorry" and "OK" are said in every language."""
    said, languages = words(text), data()["languages"]
    if not said or lang not in languages:
        return False
    totals = _totals(said)
    if len(said) == 1 and totals[languages.index("en")] == min(totals):
        return False
    return totals[languages.index(lang)] - min(totals) >= CLEAR
