"""Model prompts, one text file each. $name placeholders are filled in by load()."""
from __future__ import annotations

from pathlib import Path
from string import Template

_DIR = Path(__file__).parent


def load(name: str, **values: str) -> str:
    return Template((_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()).substitute(values)
