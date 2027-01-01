"""All Chinese text passes through here before it is compared, translated, shown or saved (docs/design.md §6)."""

from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def _converter():
    import opencc

    return opencc.OpenCC("s2tw")


def taiwan(text: str, lang: str) -> str:
    """The text in Traditional characters if `lang` is Chinese, otherwise unchanged."""
    return _converter().convert(text) if lang == "zh-TW" else text
