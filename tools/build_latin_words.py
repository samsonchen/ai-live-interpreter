"""Builds src/ai_live_interpreter/latin.json, with which languages.py tells languages in Latin letters apart.

    uv run tools/build_latin_words.py FOLDER

FOLDER gets the example sentences of tatoeba.org (CC BY 2.0, about 45 MB). The result has, for common words and for groups
of three letters, how much less likely each is in every language than in the one where it is most common. It then tests
itself with sentences that were not used for building, and prints the results.
"""

from __future__ import annotations

import bz2
import json
import math
import random
import sys
import urllib.request
from collections import Counter
from pathlib import Path

from ai_live_interpreter import latin

SOURCE = "https://downloads.tatoeba.org/exports/per_language/{0}/{0}_sentences.tsv.bz2"
LANGUAGES = {"en": "eng", "es": "spa", "de": "deu", "vi": "vie", "id": "ind"}
WORDS, GROUPS = 500, 1000  # the most common ones of each language
RARE_WORD, RARE_GROUP = 2e-6, 2e-5
TEST, BUILD = 5000, 200_000  # sentences


def names(sentences: dict[str, list[str]]) -> set[str]:
    """Words that are nearly always capitalized inside a sentence, such as Google and York: they say nothing about the
    language. German capitalizes all nouns, so it can't help here."""
    big, small = Counter(), Counter()
    for lang in LANGUAGES.keys() - {"de"}:
        for sentence in sentences[lang]:
            for word in latin.WORD.findall(sentence)[1:]:
                (big if word[0].isupper() else small)[word.casefold()] += 1
    return {w for w, n in big.items() if n >= 5 and n > 4 * small[w] and len(w) > 2 and "'" not in w and "’" not in w}


def table(counts: dict[str, Counter], most: int, rare: float, without: set[str] = frozenset()) -> dict[str, list[int]]:
    total = {lang: sum(c.values()) for lang, c in counts.items()}
    keep = sorted({w for c in counts.values() for w, _ in c.most_common(most)} - without)
    result = {}
    for word in keep:
        logs = [math.log(counts[lang][word] / total[lang] + rare) for lang in LANGUAGES]
        result[word] = [round(10 * (max(logs) - x)) for x in logs]
    return result


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    build, test = {}, {}
    for lang, code in LANGUAGES.items():
        file = folder / f"{code}.bz2"
        if not file.exists():
            urllib.request.urlretrieve(SOURCE.format(code), file)
        with bz2.open(file, "rt", encoding="utf-8") as lines:
            sentences = [line.rstrip("\n").split("\t")[2] for line in lines]
        random.Random(1).shuffle(sentences)
        test[lang], build[lang] = sentences[:TEST], sentences[TEST : TEST + BUILD]
    words = {lang: Counter(w for s in build[lang] for w in latin.words(s)) for lang in LANGUAGES}
    groups = {lang: Counter() for lang in LANGUAGES}
    for lang, counter in words.items():
        for word, n in counter.items():
            for group in latin.groups(word):
                groups[lang][group] += min(n, 50)
    made = {
        "source": "Made from the sentences of tatoeba.org (CC BY 2.0) by tools/build_latin_words.py",
        "languages": list(LANGUAGES),
        "words": table(words, WORDS, RARE_WORD, names(build)),
        "groups": table(groups, GROUPS, RARE_GROUP),
    }
    latin.FILE.write_text(json.dumps(made, ensure_ascii=False, separators=(",", ":")).replace("],", "],\n") + "\n", encoding="utf-8")
    latin.data.cache_clear()
    print(f"{latin.FILE.name}: {len(made['words'])} words, {len(made['groups'])} groups, {latin.FILE.stat().st_size // 1024} KB")
    print("words    own sentence taken for another language    other language noticed")
    for low, high in ((1, 1), (2, 2), (3, 3), (4, 5), (6, 99)):
        own = [latin.another(s, lang) for lang in LANGUAGES for s in test[lang] if low <= len(latin.words(s)) <= high]
        other = [latin.another(s, phone) for lang in LANGUAGES for s in test[lang] if low <= len(latin.words(s)) <= high
                 for phone in LANGUAGES if phone != lang]
        print(f"{low}-{high:<6} {sum(own):6} of {len(own):<6} {100 * sum(other) / len(other):30.1f}%")


if __name__ == "__main__":
    main()
