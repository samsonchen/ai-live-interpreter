"""The one table of languages. Adding a language means a row here and its page text in static/i18n/."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .chinese import surely_chinese
from .latin import WORD, another, most_likely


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

ASIAN = re.compile("|".join(x.pattern for x in (KANA, HANGUL, HAN)))


def other_language(text: str, lang: str, words: int = 2) -> bool:
    """Is the text clearly in another language? By its letters, and by its words between languages in Latin letters.

    Chinese, Japanese and Korean speakers use some English, so there it takes that many English `words`, and nothing else.
    In a mixed text, a word of another script counts as much as one Asian character: names such as "QuickTunnel" are long."""
    kana, hangul, han = (len(x.findall(text)) for x in (KANA, HANGUL, HAN))
    asian, spelled = kana + hangul + han, len(WORD.findall(ASIAN.sub(" ", text)))
    size = asian + spelled
    if not size:
        return False
    if lang not in ("zh-TW", "ja", "ko"):
        return asian > size / 2 or another(ASIAN.sub(" ", text), lang)
    if not asian and spelled >= words:
        return True
    if lang == "ko":
        return kana + han > size / 2
    if lang == "zh-TW":
        return kana + hangul > size / 4
    return hangul > size / 2 or (han > 0 and not kana and (han >= 6 or surely_chinese(text)))  # a Japanese sentence of that length has kana


def language_of(text: str) -> str | None:
    """Which language is the text in? Ask only when `other_language` is sure that it isn't the one of the phone."""
    kana, hangul, han = (len(x.findall(text)) for x in (KANA, HANGUL, HAN))
    if kana + hangul + han <= len(WORD.findall(ASIAN.sub(" ", text))) / 3:
        return most_likely(ASIAN.sub(" ", text))
    if hangul > kana + han:
        return "ko"
    return "ja" if kana else "zh-TW"
