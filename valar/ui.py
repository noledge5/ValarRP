"""The game's pages, buttons and command outputs: every string a reader sees goes through `u` (decisions 307 and 359),
never one the code parses, compares or sends to the model."""

from __future__ import annotations


def u(text: str, **values) -> str:
    """The text; with values, filled in like str.format."""
    return text.format(**values) if values else text
