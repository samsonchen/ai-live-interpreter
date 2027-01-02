"""--check: can each chosen service be used? Nothing is opened for phones, and no sound is sent to a cloud service."""

from __future__ import annotations

from .config import Config
from .status import SetupProblem, tell
from .stt.base import Recognizer, SttError
from .translate.base import Job, TranslateError, Translator

PARTS = ("stt", "translator", "tunnel")
NAMES = {"stt": "Speech recognition", "translator": "Translation", "tunnel": "Tunnel"}
SAYS = {
    "key_refused": "The key was refused.",
    "quota": "The account has no credits left.",
    "busy": "The service is busy. Try again in a moment.",
    "unavailable": "The service doesn't answer, or not as expected.",
    "refused": "The model gave no translation.",
}


async def check_stt(recognizer: Recognizer) -> str:
    try:
        await recognizer.check()
    except SttError as error:
        raise SetupProblem(error.kind, SAYS[error.kind]) from None
    return recognizer.label


async def check_translator(translator: Translator) -> str:
    """Translates one word: a service can accept the key and still refuse to work, for example without credits."""
    try:
        text = "".join([piece async for piece in translator.translate(Job("Hello", "en", "zh-TW", True))])
    except TranslateError as error:
        raise SetupProblem(error.kind, SAYS[error.kind]) from None
    finally:
        await translator.close()
    if not text.strip():
        raise SetupProblem("refused", SAYS["refused"])
    return translator.label


def report(part: str, problem: SetupProblem | None, label: str = "") -> bool:
    print(f"{NAMES[part]}: {problem or 'works' + (f' ({label})' if label else '')}", flush=True)
    if problem:
        tell("CHECK_JSON", part=part, ok=False, code=problem.code, text=str(problem), **problem.facts)
    else:
        tell("CHECK_JSON", part=part, ok=True, label=label)
    return problem is None


async def run_check(config: Config, parts: tuple[str, ...], prepare, recognizer, translator, tunnel) -> bool:
    """The last four are functions, so that one missing key doesn't stop the other checks."""
    good = True
    for part in parts:
        try:
            if part == "tunnel":
                label = tunnel()
            else:
                if missing := config.missing_keys(part):
                    raise missing_settings(missing)
                await prepare(part)
                label = await (check_stt(recognizer()) if part == "stt" else check_translator(translator()))
            report(part, None, label)
        except SetupProblem as problem:
            good = report(part, problem) and good
    return good


def missing_settings(names: list[str]) -> SetupProblem:
    return SetupProblem("setting_missing", "Missing in .env or the environment: " + ", ".join(names)
                        + "\nCopy .env.example to .env and fill them in.", settings=names)
