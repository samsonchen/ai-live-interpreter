"""All text passes through here before it is compared, translated, shown or saved: Chinese is always Traditional (docs/design.md §6).

Not only for people who chose Chinese: a phone set to English can overhear Chinese, and a translation can quote it."""

from __future__ import annotations

import re
from functools import lru_cache

KANA = re.compile(r"[\u3041-\u30ff\uff66-\uff9f]")
# For text without kana. Characters and words that Japanese doesn't use, and pairs of those that it uses only in compounds.
CHINESE = re.compile("[你您妳她們這那哪嗎呢吧啊呀喔哦欸很沒麼啥跟讓吃]|我(?!慢|々|流|孫)|謝謝|不錯|不是|不用|不要|不能|可以|早安|晚安|再見|等一|太好|好的"
                     "|真的|是的|知道|好意思|一起|今天|明天|昨天|現在是|[了是我也都就還在有和說要會把被找的].*[了是我也都就還在說要會把被找]")


@lru_cache(maxsize=3)
def _converter(kind: str = "s2tw"):
    import opencc

    return opencc.OpenCC(kind)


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


def surely_chinese(text: str) -> bool:
    """Chinese, and not a few Japanese words that happen to have no kana, such as 大丈夫 or 会議中."""
    if KANA.search(text):
        return False
    return not all(map(_used_in_japan, text)) or _converter("t2jp").convert(text) != text or bool(CHINESE.search(text))
