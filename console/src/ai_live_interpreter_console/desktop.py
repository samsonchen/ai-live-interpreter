"""This computer's own file dialog, and opening a folder. Adapted from simple-ars."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


class NoDialog(Exception):
    """The dialog could not be shown."""


def quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def choose_config(title: str, system: str = sys.platform, run=subprocess.run) -> str:
    """The path of a tunnel's config file; "" after Cancel. Starts in ~/.cloudflared, which is normally hidden."""
    folder = Path.home() / ".cloudflared"
    start = str(folder if folder.is_dir() else Path.home())
    options = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
    if system == "win32":
        program = [sys.executable, "-I", str(Path(__file__).with_name("windialog.py")), title, start,
                   "Cloudflare config (*.yml;*.yaml)|*.yml;*.yaml|All files (*.*)|*.*"]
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
