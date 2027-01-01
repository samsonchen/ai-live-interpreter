"""The one table of languages. Adding a language means a row here and its page text in static/i18n/."""

from __future__ import annotations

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
