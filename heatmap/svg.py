"""Deterministic standalone SVG renderer for the contribution heatmap."""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from .calendar import WEEKDAY_LABELS, CalendarLayout, build_layout
from .config import HeatmapConfig, Theme
from .model import ContributionData
from .normalize import count_to_level

LEFT_PADDING = 34
RIGHT_PADDING = 20
TOP_PADDING = 22  # leaves room for month labels above the grid
LEGEND_GAP = 10
BOTTOM_PADDING = 8
LEGEND_BOX_SIZE = 10
LEGEND_BOX_GAP = 3
LEGEND_LESS_WIDTH = 24
LEGEND_MORE_TEXT = "More \u00b7 log scale"
LEGEND_MORE_WIDTH = 88
LEGEND_TEXT_GAP = 6
FONT_FAMILY = '-apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif'


def _number(value: int | float) -> str:
    if isinstance(value, int):
        return str(value)
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _xml_text(value: str) -> str:
    return escape(value)


def _xml_attr(value: str) -> str:
    return quoteattr(value)


def _theme_style(config: HeatmapConfig) -> str:
    light = config.theme("light")
    dark = config.theme("dark")
    text_classes = ".month-label, .weekday-label, .legend-label"
    lines = [
        ":root { color-scheme: light dark; }",
        f".bg {{ fill: {light.background}; }}",
        f"{text_classes} {{ fill: {light.text}; font-family: {FONT_FAMILY}; font-size: 10px; }}",
        f".legend-scale {{ fill: {light.muted}; font-family: {FONT_FAMILY}; font-size: 10px; }}",
        f".l0 {{ fill: {light.empty}; }}",
    ]
    for index, color in enumerate(light.ramp, start=1):
        lines.append(f".l{index} {{ fill: {color}; }}")
    lines.extend(
        [
            "@media (prefers-color-scheme: dark) {",
            f"  .bg {{ fill: {dark.background}; }}",
            f"  {text_classes} {{ fill: {dark.text}; }}",
            f"  .legend-scale {{ fill: {dark.muted}; }}",
            f"  .l0 {{ fill: {dark.empty}; }}",
        ]
    )
    for index, color in enumerate(dark.ramp, start=1):
        lines.append(f"  .l{index} {{ fill: {color}; }}")
    lines.append("}")
    return "\n".join(lines)


def _legend_text(
    x: int, y: int, text: str, css_class: str, fallback_fill: str
) -> str:
    return (
        f'<text class="{css_class}" x="{x}" y="{y}" fill="{fallback_fill}" '
        f'dominant-baseline="central">{_xml_text(text)}</text>'
    )


def render_svg(data: ContributionData, config: HeatmapConfig) -> str:
    """Render a standalone, deterministic SVG document."""

    layout: CalendarLayout = build_layout(data.days)
    max_count = data.max_count
    levels = config.levels
    light = config.theme("light")
    dark = config.theme("dark")
    step = config.step
    cell_size = config.cell_size
    corner_radius = config.corner_radius
    grid_left = LEFT_PADDING
    grid_top = TOP_PADDING
    grid_width = layout.week_count * step - config.cell_gap
    grid_height = 7 * step - config.cell_gap

    boxes_width = levels * LEGEND_BOX_SIZE + (levels - 1) * LEGEND_BOX_GAP
    legend_total_width = (
        LEGEND_LESS_WIDTH
        + LEGEND_TEXT_GAP
        + boxes_width
        + LEGEND_TEXT_GAP
        + LEGEND_MORE_WIDTH
    )
    content_width = max(grid_width, legend_total_width)
    width = LEFT_PADDING + content_width + RIGHT_PADDING
    legend_y = grid_top + grid_height + LEGEND_GAP
    height = legend_y + LEGEND_BOX_SIZE + BOTTOM_PADDING

    title = f"Logarithmic GitHub contribution heatmap for {data.user}"
    if max_count == 0:
        description = (
            f"Daily contribution counts from {data.start_date.isoformat()} to "
            f"{data.end_date.isoformat()} for {data.user}. "
            f"Total contributions: {data.total}. All days have zero contributions. "
            f"The logarithmic heatmap uses {levels} color levels."
        )
    else:
        description = (
            f"Daily contribution counts from {data.start_date.isoformat()} to "
            f"{data.end_date.isoformat()} for {data.user}. "
            f"Total contributions: {data.total}; peak day: {max_count}. "
            f"Color intensity uses logarithmic normalization "
            f"I(c) = log(1 + c) / log(1 + c_max) mapped to {levels} levels."
        )

    out: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="heatmap-title" aria-describedby="heatmap-desc">'
        ),
        f'<title id="heatmap-title">{_xml_text(title)}</title>',
        f'<desc id="heatmap-desc">{_xml_text(description)}</desc>',
        "<style>",
        _theme_style(config),
        "</style>",
        (
            f'<rect class="bg" x="0" y="0" width="{width}" height="{height}" '
            f'rx="6" fill="{light.background}"/>'
        ),
        '<g id="month-labels">',
    ]

    month_baseline_y = 14
    for label in layout.month_labels:
        x = grid_left + label.column * step
        out.append(
            f'<text class="month-label" x="{x}" y="{month_baseline_y}" '
            f'fill="{light.text}">{_xml_text(label.text)}</text>'
        )
    out.append("</g>")

    out.append('<g id="weekday-labels">')
    for row, text in WEEKDAY_LABELS:
        y = grid_top + row * step + cell_size / 2
        out.append(
            f'<text class="weekday-label" x="{grid_left - 6}" y="{_number(y)}" '
            f'fill="{light.text}" text-anchor="end" '
            f'dominant-baseline="central">{_xml_text(text)}</text>'
        )
    out.append("</g>")

    out.append('<g id="day-cells">')
    light_colors = light.level_colors()
    for placed in layout.placed_days:
        day = placed.day
        x = grid_left + placed.column * step
        y = grid_top + placed.row * step
        level = count_to_level(day.count, max_count, levels)
        color = light_colors[level]
        plural = "" if day.count == 1 else "s"
        date_text = day.date.isoformat()
        out.append(
            f'<rect class="cell l{level}" x="{x}" y="{y}" '
            f'width="{cell_size}" height="{cell_size}" '
            f'rx="{_number(corner_radius)}" fill="{color}" '
            f'data-date="{_xml_attr(date_text)[1:-1]}" data-count="{day.count}" '
            f'data-level="{level}">'
            f'<title>{_xml_text(date_text)}: {day.count} contribution{plural}</title>'
            "</rect>"
        )
    out.append("</g>")

    legend_x = LEFT_PADDING + content_width - legend_total_width
    legend_center_y = legend_y + LEGEND_BOX_SIZE / 2
    boxes_start = legend_x + LEGEND_LESS_WIDTH + LEGEND_TEXT_GAP
    more_x = boxes_start + boxes_width + LEGEND_TEXT_GAP

    out.append('<g id="legend">')
    out.append(
        '<title>Legend: fewer to more contributions on a logarithmic scale</title>'
    )
    out.append(
        _legend_text(
            legend_x,
            _number(legend_center_y),
            "Less",
            "legend-label",
            light.text,
        )
    )
    for index in range(levels):
        box_x = boxes_start + index * (LEGEND_BOX_SIZE + LEGEND_BOX_GAP)
        out.append(
            f'<rect class="legend-box l{index}" x="{box_x}" y="{legend_y}" '
            f'width="{LEGEND_BOX_SIZE}" height="{LEGEND_BOX_SIZE}" rx="2" '
            f'fill="{light_colors[index]}"/>'
        )
    out.append(
        _legend_text(
            more_x,
            _number(legend_center_y),
            LEGEND_MORE_TEXT,
            "legend-scale",
            light.muted,
        )
    )
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"
