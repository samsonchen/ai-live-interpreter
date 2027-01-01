"""Live captions between languages, run from the host's own computer."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ai-live-interpreter")
except PackageNotFoundError:
    __version__ = "0"
