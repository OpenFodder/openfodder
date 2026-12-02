"""Compatibility wrapper for high-level tile visual classes."""

from __future__ import annotations

from tile_semantics import build_visual_classifier


def build_classifier(prefix: str, sub_variant: str | None = None):
    """Return f(tile_id) -> visual class.

    Existing corpus tools import this function. The implementation now lives in
    tile_semantics.py so visual classes and HIT/BHT-derived terrain semantics
    stay in one place.
    """
    return build_visual_classifier(prefix, sub_variant)
