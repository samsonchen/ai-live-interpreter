"""This computer's language, its own file dialog, and opening a folder. Adapted from simple-ars."""

from __future__ import annotations

import functools
import os
import subprocess
import sys
from pathlib import Path


class NoDialog(Exception):
    """The dialog could not be shown."""


@functools.cache
def system_language() -> str:
    """Any Chinese setting gives Traditional Chinese, anything else English. The start files pass it on."""
    name = os.environ.get("AI_LIVE_INTERPRETER_CONSOLE_LANG", "")
    try:
        if not name and sys.platform == "win32":
            import ctypes

            chinese = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04
            name = "zh" if chinese else "en"
        elif not name and sys.platform == "darwin":  # LANG in a terminal is often English on a Chinese Mac
            said = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout
            name = said.strip('( \n"')
    except (OSError, subprocess.SubprocessError):
        pass
    name = name or os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    return "zh-TW" if name.lower().startswith("zh") else "en"


def quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


CONFIGS = ".cloudflared", "Cloudflare config (*.yml;*.yaml)|*.yml;*.yaml|All files (*.*)|*.*"  # the folder is normally hidden
ZIPS = "Downloads", "Zip (*.zip)|*.zip|All files (*.*)|*.*"


def choose_file(title: str, kind: tuple[str, str] = CONFIGS, system: str = sys.platform, run=subprocess.run) -> str:
    """The path of the chosen file; "" after Cancel. `kind`: where to start, and the filter on Windows."""
    folder = Path.home() / kind[0]
    start = str(folder if folder.is_dir() else Path.home())
    options = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
    if system == "win32":
        program = [sys.executable, "-I", str(Path(__file__).with_name("windialog.py")), title, start, kind[1], str(os.getpid())]
        commands = [program]
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    elif system == "darwin":
        choose = (f"set f to choose file with prompt {quoted(title)} default location (POSIX file {quoted(start)}) with invisibles\n"
                  "return POSIX path of f")
        # In front of the browser; without permission to control it, the dialog may open behind.
        commands = [["osascript", "-e", f"tell application (path to frontmost application as text)\n{choose}\nend tell"],
                    ["osascript", "-e", choose]]
    else:
        raise NoDialog
    for command in commands:
        try:
            answer = run(command, **options)
        except OSError as error:
            raise NoDialog from error
        if answer.returncode == 0:
            return answer.stdout.lstrip("\ufeff").rstrip("\r\n")
        if "-128" in answer.stderr:  # macOS: Cancel
            return ""
        if not any(code in answer.stderr for code in ("-1743", "-1728", "-1708")):
            break
    raise NoDialog


def open_folder(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
