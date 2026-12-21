"""Configuration loading and validation for the heatmap."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


class ConfigError(ValueError):
    """Raised when the heatmap configuration is missing or invalid."""


_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_TOP_LEVEL_KEYS = {"levels", "cell_size", "cell_gap", "corner_radius", "themes"}
_THEME_KEYS = {"background", "text", "muted", "empty", "ramp"}


@dataclass(frozen=True)
class Theme:
    background: str
    text: str
    muted: str
    empty: str
    ramp: tuple[str, ...]

    def level_colors(self) -> tuple[str, ...]:
        """Colors indexed by level (0 is the empty color)."""

        return (self.empty, *self.ramp)


@dataclass(frozen=True)
class HeatmapConfig:
    levels: int
    cell_size: int
    cell_gap: int
    corner_radius: float
    themes: Mapping[str, Theme]

    @property
    def step(self) -> int:
        return self.cell_size + self.cell_gap

    def theme(self, name: str = "light") -> Theme:
        try:
            return self.themes[name]
        except KeyError as exc:
            raise ConfigError(f"Unknown theme {name!r}") from exc

    def to_dict(self) -> dict[str, Any]:
        return {
            "levels": self.levels,
            "cell_size": self.cell_size,
            "cell_gap": self.cell_gap,
            "corner_radius": self.corner_radius,
            "themes": {
                name: {
                    "background": theme.background,
                    "text": theme.text,
                    "muted": theme.muted,
                    "empty": theme.empty,
                    "ramp": list(theme.ramp),
                }
                for name, theme in self.themes.items()
            },
        }


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_color(value: Any, path: str) -> str:
    if not isinstance(value, str) or not _HEX_COLOR.match(value):
        raise ConfigError(f"{path} must be a 6-digit hex color like #216e39")
    return value.lower()


def _validate_theme(raw: Any, name: str, levels: int) -> Theme:
    if not isinstance(raw, dict):
        raise ConfigError(f"themes.{name} must be an object")
    missing = _THEME_KEYS - raw.keys()
    extra = raw.keys() - _THEME_KEYS
    if missing:
        raise ConfigError(f"themes.{name} is missing: {', '.join(sorted(missing))}")
    if extra:
        raise ConfigError(f"themes.{name} has unknown keys: {', '.join(sorted(extra))}")

    ramp_raw = raw["ramp"]
    if not isinstance(ramp_raw, list):
        raise ConfigError(f"themes.{name}.ramp must be a list of colors")
    if len(ramp_raw) != levels - 1:
        raise ConfigError(
            f"themes.{name}.ramp must contain exactly {levels - 1} colors "
            f"for levels={levels} (got {len(ramp_raw)})"
        )

    return Theme(
        background=_validate_color(raw["background"], f"themes.{name}.background"),
        text=_validate_color(raw["text"], f"themes.{name}.text"),
        muted=_validate_color(raw["muted"], f"themes.{name}.muted"),
        empty=_validate_color(raw["empty"], f"themes.{name}.empty"),
        ramp=tuple(
            _validate_color(color, f"themes.{name}.ramp[{index}]")
            for index, color in enumerate(ramp_raw)
        ),
    )


def parse_config(raw: Any) -> HeatmapConfig:
    if not isinstance(raw, dict):
        raise ConfigError("Configuration root must be a JSON object")
    missing = _TOP_LEVEL_KEYS - raw.keys()
    extra = raw.keys() - _TOP_LEVEL_KEYS
    if missing:
        raise ConfigError(f"Configuration is missing: {', '.join(sorted(missing))}")
    if extra:
        raise ConfigError(f"Configuration has unknown keys: {', '.join(sorted(extra))}")

    levels = raw["levels"]
    if not _is_int(levels) or not 2 <= levels <= 12:
        raise ConfigError("levels must be an integer between 2 and 12")

    cell_size = raw["cell_size"]
    if not _is_int(cell_size) or not 6 <= cell_size <= 24:
        raise ConfigError("cell_size must be an integer between 6 and 24")

    cell_gap = raw["cell_gap"]
    if not _is_int(cell_gap) or not 1 <= cell_gap <= 8:
        raise ConfigError("cell_gap must be an integer between 1 and 8")

    corner_radius = raw["corner_radius"]
    if (
        isinstance(corner_radius, bool)
        or not isinstance(corner_radius, (int, float))
        or corner_radius < 0
        or corner_radius > cell_size / 2
    ):
        raise ConfigError("corner_radius must be a number between 0 and cell_size / 2")

    themes_raw = raw["themes"]
    if not isinstance(themes_raw, dict):
        raise ConfigError("themes must be an object")
    if set(themes_raw) != {"light", "dark"}:
        raise ConfigError("themes must contain exactly 'light' and 'dark'")

    themes = {
        name: _validate_theme(themes_raw[name], name, levels)
        for name in ("light", "dark")
    }
    return HeatmapConfig(
        levels=levels,
        cell_size=cell_size,
        cell_gap=cell_gap,
        corner_radius=float(corner_radius),
        themes=themes,
    )


def load_config(path: str | Path) -> HeatmapConfig:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"Could not read configuration {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in configuration {path}: {exc}") from exc
    return parse_config(raw)
