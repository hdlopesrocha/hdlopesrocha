"""Deterministic standalone SVG for the 90-day hourly commit heatmap."""

from __future__ import annotations

import datetime as dt

from .config import HeatmapConfig
from .model import ContributionData
from .normalize import count_to_level
from .svg import FONT_FAMILY, _number, _xml_text

SVG_WIDTH = 793
LEFT_PADDING = 36
RIGHT_PADDING = 20
TOP_PADDING = 22
LEGEND_GAP = 10
BOTTOM_PADDING = 8
LEGEND_BOX_SIZE = 10
LEGEND_BOX_GAP = 3
LEGEND_LESS_WIDTH = 24
LEGEND_MORE_TEXT = "More \u00b7 log scale \u00b7 UTC"
LEGEND_MORE_WIDTH = 122
LEGEND_TEXT_GAP = 6
HOUR_MARKS = ((0, "00:00"), (6, "06:00"), (12, "12:00"), (18, "18:00"))
MONTH_ABBREVIATIONS = (
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
MIN_MONTH_LABEL_GAP = 2


def _hourly_style(config: HeatmapConfig) -> str:
    light = config.theme("light")
    dark = config.theme("dark")
    label_classes = ".month-label, .hour-label, .legend-label"
    lines = [
        ":root { color-scheme: light dark; }",
        f".bg {{ fill: {light.background}; }}",
        f"{label_classes} {{ fill: {light.text}; font-family: {FONT_FAMILY}; font-size: 9px; }}",
        f".legend-label {{ font-size: 10px; }}",
        f".legend-scale {{ fill: {light.muted}; font-family: {FONT_FAMILY}; font-size: 10px; }}",
        f".l0 {{ fill: {light.empty}; }}",
    ]
    for index, color in enumerate(light.ramp, start=1):
        lines.append(f".l{index} {{ fill: {color}; }}")
    lines.extend(
        [
            "@media (prefers-color-scheme: dark) {",
            f"  .bg {{ fill: {dark.background}; }}",
            f"  {label_classes} {{ fill: {dark.text}; }}",
            f"  .legend-scale {{ fill: {dark.muted}; }}",
            f"  .l0 {{ fill: {dark.empty}; }}",
        ]
    )
    for index, color in enumerate(dark.ramp, start=1):
        lines.append(f"  .l{index} {{ fill: {color}; }}")
    lines.append("}")
    return "\n".join(lines)


def _format_hour(hour: int) -> str:
    return f"{hour:02d}:00"


def render_hourly_svg(
    data: ContributionData, config: HeatmapConfig, *, days: int = 90
) -> str:
    """Render a static SVG of the last ``days`` days, 24 UTC hour cells per day.

    Cells stretch horizontally across the fixed compact SVG width so the
    selected interval fits without a scrollbar.
    """

    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        raise ValueError("days must be a positive integer")

    end_date = data.end_date
    available_days = (end_date - data.start_date).days + 1
    day_count = max(1, min(days, available_days))
    start_date = end_date - dt.timedelta(days=day_count - 1)

    counts_by_hour: dict[tuple[dt.date, int], int] = {}
    for bucket in data.hourly_commits:
        utc = bucket.hour.astimezone(dt.timezone.utc)
        day = utc.date()
        if start_date <= day <= end_date:
            key = (day, utc.hour)
            counts_by_hour[key] = counts_by_hour.get(key, 0) + bucket.count

    matrix: list[list[int]] = []
    max_count = 0
    total_commits = 0
    for column in range(day_count):
        day_date = start_date + dt.timedelta(days=column)
        row_counts = [counts_by_hour.get((day_date, hour), 0) for hour in range(24)]
        for count in row_counts:
            if count > max_count:
                max_count = count
            total_commits += count
        matrix.append(row_counts)

    levels = config.levels
    light = config.theme("light")
    light_colors = light.level_colors()
    cell_height = config.cell_size
    cell_gap = min(config.cell_gap, 2)
    step_x = (SVG_WIDTH - LEFT_PADDING - RIGHT_PADDING) / day_count
    cell_width = step_x - cell_gap
    step_y = cell_height + cell_gap
    grid_top = TOP_PADDING
    grid_height = 24 * step_y - cell_gap
    legend_y = grid_top + grid_height + LEGEND_GAP
    height = legend_y + LEGEND_BOX_SIZE + BOTTOM_PADDING

    boxes_width = levels * LEGEND_BOX_SIZE + (levels - 1) * LEGEND_BOX_GAP
    legend_total_width = (
        LEGEND_LESS_WIDTH
        + LEGEND_TEXT_GAP
        + boxes_width
        + LEGEND_TEXT_GAP
        + LEGEND_MORE_WIDTH
    )
    legend_x = SVG_WIDTH - RIGHT_PADDING - legend_total_width
    boxes_start = legend_x + LEGEND_LESS_WIDTH + LEGEND_TEXT_GAP
    more_x = boxes_start + boxes_width + LEGEND_TEXT_GAP

    title = (
        f"Hourly GitHub commit heatmap (last {day_count} days) for {data.user}"
    )
    if max_count == 0:
        description = (
            f"Hourly commit counts for {data.user} from {start_date.isoformat()} "
            f"to {end_date.isoformat()} (last {day_count} days, UTC). "
            "Total commits: 0. All hours have zero commits. "
            f"The logarithmic heatmap uses {levels} color levels; hourly cells "
            "count commit timestamps only (not pull requests, issues or reviews)."
        )
    else:
        description = (
            f"Hourly commit counts for {data.user} from {start_date.isoformat()} "
            f"to {end_date.isoformat()} (last {day_count} days, UTC). "
            f"Total commits: {total_commits}; peak hour: {max_count}. "
            "Color intensity uses logarithmic normalization "
            f"I(c) = log(1 + c) / log(1 + c_max) mapped to {levels} levels; "
            "hourly cells count commit timestamps only (not pull requests, "
            "issues or reviews)."
        )

    out: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{SVG_WIDTH}" '
            f'height="{height}" viewBox="0 0 {SVG_WIDTH} {height}" role="img" '
            'aria-labelledby="hourly-heatmap-title" '
            'aria-describedby="hourly-heatmap-desc">'
        ),
        f'<title id="hourly-heatmap-title">{_xml_text(title)}</title>',
        f'<desc id="hourly-heatmap-desc">{_xml_text(description)}</desc>',
        "<style>",
        _hourly_style(config),
        "</style>",
        (
            f'<rect class="bg" x="0" y="0" width="{SVG_WIDTH}" height="{height}" '
            f'rx="6" fill="{light.background}"/>'
        ),
        '<g id="day-labels">',
    ]

    # Top axis labels: day numbers for short windows, month names otherwise.
    if day_count <= 31:
        for column in range(day_count):
            day_date = start_date + dt.timedelta(days=column)
            text = (
                f"{MONTH_ABBREVIATIONS[day_date.month]} {day_date.day}"
                if day_count <= 7
                else str(day_date.day)
            )
            x = LEFT_PADDING + column * step_x + cell_width / 2
            out.append(
                f'<text class="month-label" x="{_number(x)}" y="14" '
                f'fill="{light.text}" text-anchor="middle">{_xml_text(text)}</text>'
            )
    else:
        previous_month_key: tuple[int, int] | None = None
        last_label_column: int | None = None
        for column in range(day_count):
            day_date = start_date + dt.timedelta(days=column)
            month_key = (day_date.year, day_date.month)
            if month_key == previous_month_key:
                continue
            previous_month_key = month_key
            if last_label_column is not None and column - last_label_column < MIN_MONTH_LABEL_GAP:
                continue
            x = LEFT_PADDING + column * step_x
            out.append(
                f'<text class="month-label" x="{_number(x)}" y="14" '
                f'fill="{light.text}">{_xml_text(MONTH_ABBREVIATIONS[day_date.month])}</text>'
            )
            last_label_column = column
    out.append("</g>")

    out.append('<g id="hour-labels">')
    for hour, text in HOUR_MARKS:
        y = grid_top + hour * step_y + cell_height / 2
        out.append(
            f'<text class="hour-label" x="{LEFT_PADDING - 6}" y="{_number(y)}" '
            f'fill="{light.text}" text-anchor="end" '
            f'dominant-baseline="central">{_xml_text(text)}</text>'
        )
    out.append("</g>")

    out.append('<g id="hour-cells">')
    for column in range(day_count):
        day_date = start_date + dt.timedelta(days=column)
        date_text = day_date.isoformat()
        row_counts = matrix[column]
        x = LEFT_PADDING + column * step_x
        for hour in range(24):
            count = row_counts[hour]
            level = count_to_level(count, max_count, levels)
            color = light_colors[level]
            y = grid_top + hour * step_y
            hour_text = _format_hour(hour)
            title_text = (
                f"{date_text} {hour_text} UTC: {count} "
                f"commit{'' if count == 1 else 's'}"
            )
            out.append(
                f'<rect class="cell l{level}" x="{_number(x)}" y="{_number(y)}" '
                f'width="{_number(cell_width)}" height="{cell_height}" '
                f'rx="{_number(config.corner_radius)}" fill="{color}" '
                f'data-date="{date_text}" data-hour="{hour}" '
                f'data-count="{count}" data-level="{level}">'
                f"<title>{_xml_text(title_text)}</title>"
                "</rect>"
            )
    out.append("</g>")

    legend_center_y = legend_y + LEGEND_BOX_SIZE / 2
    out.append('<g id="legend">')
    out.append(
        "<title>Legend: fewer to more commits per hour on a logarithmic scale</title>"
    )
    out.append(
        f'<text class="legend-label" x="{legend_x}" y="{_number(legend_center_y)}" '
        f'fill="{light.text}" dominant-baseline="central">Less</text>'
    )
    for index in range(levels):
        box_x = boxes_start + index * (LEGEND_BOX_SIZE + LEGEND_BOX_GAP)
        out.append(
            f'<rect class="legend-box l{index}" x="{box_x}" y="{legend_y}" '
            f'width="{LEGEND_BOX_SIZE}" height="{LEGEND_BOX_SIZE}" rx="2" '
            f'fill="{light_colors[index]}"/>'
        )
    out.append(
        f'<text class="legend-scale" x="{more_x}" y="{_number(legend_center_y)}" '
        f'fill="{light.muted}" dominant-baseline="central">'
        f"{_xml_text(LEGEND_MORE_TEXT)}</text>"
    )
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"
