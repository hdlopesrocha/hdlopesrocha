"""Calendar grid positioning and month/weekday labels."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Iterable

from .model import Day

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

# GitHub-style calendar shows Mon/Wed/Fri labels on rows 1, 3 and 5.
WEEKDAY_LABELS: tuple[tuple[int, str], ...] = ((1, "Mon"), (3, "Wed"), (5, "Fri"))

# Minimum column distance between two month labels to avoid overlapping text.
MIN_MONTH_LABEL_GAP = 2


@dataclass(frozen=True)
class PlacedDay:
    day: Day
    column: int
    row: int


@dataclass(frozen=True)
class MonthLabel:
    year: int
    month: int
    column: int
    text: str


@dataclass(frozen=True)
class CalendarLayout:
    week_count: int
    placed_days: tuple[PlacedDay, ...]
    month_labels: tuple[MonthLabel, ...]


def github_weekday(day: dt.date) -> int:
    """Return weekday using GitHub's convention (0 = Sunday .. 6 = Saturday)."""

    return (day.weekday() + 1) % 7


def week_start(day: dt.date) -> dt.date:
    """Return the Sunday on or before ``day``."""

    return day - dt.timedelta(days=github_weekday(day))


def build_layout(days: Iterable[Day]) -> CalendarLayout:
    ordered = sorted(days, key=lambda item: item.date)
    if not ordered:
        raise ValueError("Cannot build a calendar layout without days")

    first_week = week_start(ordered[0].date)
    last_week = week_start(ordered[-1].date)
    week_count = (last_week - first_week).days // 7 + 1

    placed: list[PlacedDay] = []
    occupied: set[tuple[int, int]] = set()
    for day in ordered:
        if github_weekday(day.date) != day.weekday:
            raise ValueError(f"Inconsistent weekday for {day.date.isoformat()}")
        col = (week_start(day.date) - first_week).days // 7
        row = day.weekday
        if (col, row) in occupied:
            raise ValueError(f"Duplicate calendar position for {day.date.isoformat()}")
        occupied.add((col, row))
        placed.append(PlacedDay(day=day, column=col, row=row))

    # Month labels are anchored at the first displayed day for the first column,
    # and at the Sunday starting each subsequent week. A new label is emitted
    # when the month changes, provided it will not collide with the previous one.
    month_labels: list[MonthLabel] = []
    previous_month_key: tuple[int, int] | None = None
    last_label_column: int | None = None
    for col in range(week_count):
        if col == 0:
            anchor = ordered[0].date
        else:
            anchor = first_week + dt.timedelta(days=7 * col)
        month_key = (anchor.year, anchor.month)
        if month_key == previous_month_key:
            continue
        previous_month_key = month_key
        if last_label_column is not None and col - last_label_column < MIN_MONTH_LABEL_GAP:
            continue
        month_labels.append(
            MonthLabel(
                year=anchor.year,
                month=anchor.month,
                column=col,
                text=MONTH_ABBREVIATIONS[anchor.month],
            )
        )
        last_label_column = col

    return CalendarLayout(
        week_count=week_count,
        placed_days=tuple(sorted(placed, key=lambda item: (item.column, item.row))),
        month_labels=tuple(month_labels),
    )
