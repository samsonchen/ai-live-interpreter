"""The one table of languages. Adding a language means a row here and its page text in static/i18n/."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str  # in the app and the page text
    shown: str  # its own name
    stt: str  # for recognizers
    prompt: str  # in the translation prompt
    spaced: bool = True  # are words separated by spaces?


LANGUAGES = {
    lang.code: lang
    for lang in (
        Language("zh-TW", "繁體中文", "zh", "Traditional Chinese as used in Taiwan", spaced=False),
        Language("ja", "日本語", "ja", "Japanese", spaced=False),
        Language("en", "English", "en", "English"),
        Language("ko", "한국어", "ko", "Korean"),
        Language("id", "Bahasa Indonesia", "id", "Indonesian"),
        Language("vi", "Tiếng Việt", "vi", "Vietnamese"),
        Language("es", "Español", "es", "Spanish"),
        Language("de", "Deutsch", "de", "German"),
    )
}

KANA, HANGUL, HAN = re.compile(r"[\u3041-\u30fa\uff66-\uff9f]"), re.compile(r"[\uac00-\ud7a3]"), re.compile(r"[\u3400-\u9fff]")


def other_language(text: str, lang: str) -> bool:
    """Is the text clearly written in another language's letters? Languages that share their letters can't be told apart."""
    kana, hangul, han = (len(x.findall(text)) for x in (KANA, HANGUL, HAN))
    asian, letters = kana + hangul + han, sum(c.isalpha() for c in text)
    words = len([w for w in text.split() if w.isascii() and w.strip(".,!?").isalpha()])
    if not letters:
        return False
    if lang not in ("zh-TW", "ja", "ko"):
        return asian > letters / 2
    if not asian and words >= 3:  # one English word is normal in any language
        return True
    if lang == "ko":
        return kana + han > letters / 2
    if lang == "zh-TW":
        return kana + hangul > letters / 4
    return hangul > letters / 2 or (not kana and han >= 6)  # a Japanese sentence of that length has kana
