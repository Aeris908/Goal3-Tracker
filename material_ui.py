"""Embed the local Material 3 theme in standalone HTML exports."""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def material_style():
    theme = Path(__file__).with_name("frontend") / "material.css"
    return f"<style>{theme.read_text(encoding='utf-8')}</style>"
