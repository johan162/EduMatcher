"""Market Infrastructure Quiz: web-based exams from the exchange question bank."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("edumatcher-miquiz")  # the distribution name (PyPI)
except PackageNotFoundError:  # pragma: no cover - running from a bare checkout
    __version__ = "0+unknown"
