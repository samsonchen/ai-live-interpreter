"""All text passes through here before it is compared, translated, shown or saved: Chinese is always Traditional (docs/design.md §6).

Not only for people who chose Chinese: a phone set to English can overhear Chinese, and a translation can quote it."""

from __future__ import annotations

import re
from functools import lru_cache

KANA = re.compile(r"[\u3041-\u30ff\uff66-\uff9f]")


@lru_cache(maxsize=1)
def _converter():
    import opencc

    return opencc.OpenCC("s2tw")


def _used_in_japan(character: str) -> bool:
    try:
        character.encode("cp932")
    except UnicodeEncodeError:
        return False
    return True


def taiwan(text: str, lang: str) -> str:
    """The text with every Chinese part in Traditional characters. `lang` is the language it should be in."""
    convert = _converter().convert
    if lang != "ja" or text.isascii():
        return convert(text)
    # 国 and 会 are correct Japanese, so there only what Japanese doesn't use can be Chinese.
    if KANA.search(text) or all(map(_used_in_japan, text)):
        return "".join(c if _used_in_japan(c) else convert(c) for c in text)
    return convert(text)
