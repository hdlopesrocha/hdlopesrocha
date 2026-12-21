"""Intensity normalization and color-level quantization.

The heatmap uses logarithmic normalization:

    I(c) = log(1 + c) / log(1 + c_max)

Zero contributions always map to level 0 (the empty color). Positive
contributions map to levels 1..levels-1, with ``c_max`` always mapping to
the strongest level.
"""

from __future__ import annotations

import math
from typing import Iterable


def _require_non_negative_int(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer")
    if value < 0:
        raise ValueError(f"{name} must be non-negative")


def log_intensity(count: int, max_count: int) -> float:
    """Return the logarithmic normalized intensity for ``count``.

    Returns 0.0 for a zero count or for an all-zero dataset. Raises
    ``ValueError`` when ``count > max_count`` or when a positive count is
    paired with a zero maximum.
    """

    _require_non_negative_int(count, "count")
    _require_non_negative_int(max_count, "max_count")

    if count == 0:
        return 0.0
    if max_count == 0:
        raise ValueError("max_count must be positive when count is positive")
    if count > max_count:
        raise ValueError("count cannot exceed max_count")

    return math.log1p(count) / math.log1p(max_count)


def intensity_to_level(intensity: float, levels: int) -> int:
    """Quantize an intensity in [0, 1] into levels 0..levels-1.

    Level 0 is reserved for zero intensity. Positive intensities are divided
    evenly across levels 1..levels-1 using a ceiling so every positive value
    is at least level 1 and an intensity of 1.0 reaches the top level.
    """

    if isinstance(levels, bool) or not isinstance(levels, int) or levels < 2:
        raise ValueError("levels must be an integer >= 2")
    if math.isnan(intensity):
        raise ValueError("intensity must not be NaN")

    if intensity <= 0.0:
        return 0
    if intensity >= 1.0:
        return levels - 1

    positive_levels = levels - 1
    level = math.ceil(intensity * positive_levels)
    return max(1, min(positive_levels, level))


def count_to_level(count: int, max_count: int, levels: int) -> int:
    """Map a daily count to a logarithmic color level."""

    _require_non_negative_int(count, "count")
    if count == 0:
        return 0
    return intensity_to_level(log_intensity(count, max_count), levels)


def classify_counts(counts: Iterable[int], levels: int) -> list[int]:
    """Map a sequence of daily counts to logarithmic color levels."""

    if isinstance(levels, bool) or not isinstance(levels, int) or levels < 2:
        raise ValueError("levels must be an integer >= 2")
    values = list(counts)
    max_count = max(values, default=0)
    return [count_to_level(count, max_count, levels) for count in values]
