"""Where posts come from. Every source answers X search queries (from:, @, keywords) the same way.

To use your own, add app/local/__init__.py with make_source(settings) and ready(settings), and set X_SOURCE
to anything but x_api. It may also add commands to app/cli.py with add_commands(subparsers).
"""

from importlib import import_module
from importlib.util import find_spec

from ..config import ROOT
from .base import SearchResult, Source
from .x_api import XApiSource


def local():
    """Your own additions, if there are any."""
    return import_module("app.local") if find_spec("app.local") else None


def make_source(settings) -> Source:
    if settings.x_source == "x_api":
        return XApiSource(settings.x_bearer_token, ROOT / "data" / "authors.json")
    if mine := local():
        return mine.make_source(settings)
    raise RuntimeError(f"Unknown X_SOURCE \"{settings.x_source}\". Use x_api.")


def ready(settings) -> tuple[str, bool]:
    """What reading X needs, and whether it is there."""
    if settings.x_source == "x_api":
        return "X_BEARER_TOKEN", bool(settings.x_bearer_token)
    mine = local()
    return mine.ready(settings) if mine else ("X_SOURCE=x_api", False)


__all__ = ["SearchResult", "Source", "local", "make_source", "ready"]
