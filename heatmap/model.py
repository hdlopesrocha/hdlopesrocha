"""Canonical contribution data model and API payload validation."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Mapping

SCHEMA_VERSION = 1
ALLOWED_CONTRIBUTION_LEVELS = frozenset(
    {
        "NONE",
        "FIRST_QUARTILE",
        "SECOND_QUARTILE",
        "THIRD_QUARTILE",
        "FOURTH_QUARTILE",
    }
)

# Category keys stored in data.json mapped to their GitHub GraphQL fields.
CATEGORY_GQL_FIELDS: tuple[tuple[str, str], ...] = (
    ("commits", "totalCommitContributions"),
    ("pull_requests", "totalPullRequestContributions"),
    ("issues", "totalIssueContributions"),
    ("code_reviews", "totalPullRequestReviewContributions"),
    ("restricted", "restrictedContributionsCount"),
)
CATEGORY_KEYS = tuple(key for key, _ in CATEGORY_GQL_FIELDS)

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DataValidationError(ValueError):
    """Raised when contribution data is missing, malformed, or incomplete."""


@dataclass(frozen=True)
class Day:
    date: dt.date
    count: int
    level: str
    weekday: int  # GitHub convention: 0 = Sunday ... 6 = Saturday

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date.isoformat(),
            "count": self.count,
            "level": self.level,
            "weekday": self.weekday,
        }


@dataclass(frozen=True)
class ContributionData:
    user: str
    days: tuple[Day, ...]
    total: int
    categories: Mapping[str, int]

    @property
    def start_date(self) -> dt.date:
        return self.days[0].date

    @property
    def end_date(self) -> dt.date:
        return self.days[-1].date

    @property
    def max_count(self) -> int:
        return max((day.count for day in self.days), default=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "user": self.user,
            "range": {
                "from": self.start_date.isoformat(),
                "to": self.end_date.isoformat(),
            },
            "total_contributions": self.total,
            "categories": {key: int(self.categories[key]) for key in CATEGORY_KEYS},
            "days": [day.to_dict() for day in self.days],
        }


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_int(value: Any, path: str, *, minimum: int = 0) -> int:
    if not _is_int(value):
        raise DataValidationError(f"{path} must be an integer")
    if value < minimum:
        raise DataValidationError(f"{path} must be >= {minimum}")
    return value


def _parse_iso_date(value: Any, path: str) -> dt.date:
    if not isinstance(value, str) or not _ISO_DATE.match(value):
        raise DataValidationError(f"{path} must be a YYYY-MM-DD date string")
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise DataValidationError(f"{path} is not a valid calendar date") from exc


def _expected_github_weekday(day: dt.date) -> int:
    # Python: Monday=0..Sunday=6. GitHub: Sunday=0..Saturday=6.
    return (day.weekday() + 1) % 7


def _validate_day_fields(
    date_value: Any,
    count_value: Any,
    level_value: Any,
    weekday_value: Any,
    path: str,
) -> Day:
    day_date = _parse_iso_date(date_value, f"{path}.date")
    count = _require_int(count_value, f"{path}.count")
    if not isinstance(level_value, str) or level_value not in ALLOWED_CONTRIBUTION_LEVELS:
        raise DataValidationError(f"{path}.level is not a recognised contribution level")
    weekday = _require_int(weekday_value, f"{path}.weekday")
    if weekday > 6:
        raise DataValidationError(f"{path}.weekday must be between 0 and 6")
    expected = _expected_github_weekday(day_date)
    if weekday != expected:
        raise DataValidationError(
            f"{path}.weekday ({weekday}) does not match {day_date.isoformat()} "
            f"(expected {expected})"
        )
    return Day(date=day_date, count=count, level=level_value, weekday=weekday)


def _parse_graphql_day(raw: Any, path: str) -> Day:
    if not isinstance(raw, dict):
        raise DataValidationError(f"{path} must be an object")
    for key in ("date", "contributionCount", "contributionLevel", "weekday"):
        if key not in raw:
            raise DataValidationError(f"{path}.{key} is missing")
    return _validate_day_fields(
        raw["date"],
        raw["contributionCount"],
        raw["contributionLevel"],
        raw["weekday"],
        path,
    )


def _parse_data_day(raw: Any, path: str) -> Day:
    if not isinstance(raw, dict):
        raise DataValidationError(f"{path} must be an object")
    for key in ("date", "count", "level", "weekday"):
        if key not in raw:
            raise DataValidationError(f"{path}.{key} is missing")
    return _validate_day_fields(
        raw["date"], raw["count"], raw["level"], raw["weekday"], path
    )


def _finalize_days(days: list[Day]) -> tuple[Day, ...]:
    if not days:
        raise DataValidationError("Contribution calendar contains no days")
    seen: set[dt.date] = set()
    for day in days:
        if day.date in seen:
            raise DataValidationError(f"Duplicate contribution day: {day.date.isoformat()}")
        seen.add(day.date)
    return tuple(sorted(days, key=lambda item: item.date))


def parse_graphql_response(
    payload: Any, *, expected_login: str | None = None
) -> ContributionData:
    """Validate a GitHub GraphQL contributionsCollection response."""

    if not isinstance(payload, dict):
        raise DataValidationError("GraphQL response must be a JSON object")

    errors = payload.get("errors")
    if errors:
        messages = []
        if isinstance(errors, list):
            for error in errors:
                if isinstance(error, dict) and error.get("message"):
                    messages.append(str(error["message"]))
                else:
                    messages.append(str(error))
        else:
            messages.append(str(errors))
        raise DataValidationError(
            "GraphQL response contains errors: " + "; ".join(messages)[:500]
        )

    data = payload.get("data")
    if not isinstance(data, dict):
        raise DataValidationError("GraphQL response is missing data")
    user = data.get("user")
    if not isinstance(user, dict):
        raise DataValidationError("GraphQL response is missing user data")
    login = user.get("login")
    if not isinstance(login, str) or not login.strip():
        raise DataValidationError("GraphQL response is missing user.login")
    if expected_login is not None and login.casefold() != expected_login.casefold():
        raise DataValidationError(
            f"GraphQL response is for user {login!r}, expected {expected_login!r}"
        )

    collection = user.get("contributionsCollection")
    if not isinstance(collection, dict):
        raise DataValidationError("GraphQL response is missing contributionsCollection")
    collection_total = _require_int(
        collection.get("totalContributions"),
        "contributionsCollection.totalContributions",
    )

    calendar = collection.get("contributionCalendar")
    if not isinstance(calendar, dict):
        raise DataValidationError("contributionsCollection is missing contributionCalendar")
    calendar_total = _require_int(
        calendar.get("totalContributions"),
        "contributionCalendar.totalContributions",
    )

    weeks = calendar.get("weeks")
    if not isinstance(weeks, list) or not weeks:
        raise DataValidationError("contributionCalendar.weeks must be a non-empty list")

    days: list[Day] = []
    for week_index, week in enumerate(weeks):
        week_path = f"contributionCalendar.weeks[{week_index}]"
        if not isinstance(week, dict):
            raise DataValidationError(f"{week_path} must be an object")
        first_day = week.get("firstDay")
        if first_day is not None:
            _parse_iso_date(first_day, f"{week_path}.firstDay")
        contribution_days = week.get("contributionDays")
        if not isinstance(contribution_days, list) or not contribution_days:
            raise DataValidationError(
                f"{week_path}.contributionDays must be a non-empty list"
            )
        for day_index, raw_day in enumerate(contribution_days):
            days.append(
                _parse_graphql_day(raw_day, f"{week_path}.contributionDays[{day_index}]")
            )

    sorted_days = _finalize_days(days)
    day_sum = sum(day.count for day in sorted_days)
    if calendar_total != day_sum:
        raise DataValidationError(
            "Incomplete contributionCalendar: totalContributions "
            f"({calendar_total}) does not match the sum of daily counts ({day_sum})"
        )
    if collection_total != calendar_total:
        raise DataValidationError(
            "Incomplete contributionsCollection: totalContributions "
            f"({collection_total}) does not match contributionCalendar "
            f"totalContributions ({calendar_total})"
        )

    categories: dict[str, int] = {}
    for key, field in CATEGORY_GQL_FIELDS:
        if field not in collection:
            raise DataValidationError(f"contributionsCollection.{field} is missing")
        categories[key] = _require_int(
            collection[field], f"contributionsCollection.{field}"
        )

    return ContributionData(
        user=login,
        days=sorted_days,
        total=collection_total,
        categories=categories,
    )


def parse_data_dict(payload: Any) -> ContributionData:
    """Validate and load the canonical data.json representation."""

    if not isinstance(payload, dict):
        raise DataValidationError("Contribution data must be a JSON object")
    schema_version = payload.get("schema_version")
    if not _is_int(schema_version) or schema_version != SCHEMA_VERSION:
        raise DataValidationError(
            f"Unsupported schema_version (expected {SCHEMA_VERSION})"
        )
    user = payload.get("user")
    if not isinstance(user, str) or not user.strip():
        raise DataValidationError("user must be a non-empty string")

    total = _require_int(payload.get("total_contributions"), "total_contributions")

    raw_categories = payload.get("categories")
    if not isinstance(raw_categories, dict):
        raise DataValidationError("categories must be an object")
    if set(raw_categories) != set(CATEGORY_KEYS):
        raise DataValidationError(
            "categories must contain exactly: " + ", ".join(CATEGORY_KEYS)
        )
    categories = {
        key: _require_int(raw_categories[key], f"categories.{key}")
        for key in CATEGORY_KEYS
    }

    range_value = payload.get("range")
    if not isinstance(range_value, dict) or set(range_value) != {"from", "to"}:
        raise DataValidationError("range must contain exactly 'from' and 'to'")
    range_from = _parse_iso_date(range_value.get("from"), "range.from")
    range_to = _parse_iso_date(range_value.get("to"), "range.to")

    raw_days = payload.get("days")
    if not isinstance(raw_days, list) or not raw_days:
        raise DataValidationError("days must be a non-empty list")
    days = [
        _parse_data_day(raw_day, f"days[{index}]")
        for index, raw_day in enumerate(raw_days)
    ]
    sorted_days = _finalize_days(days)

    day_sum = sum(day.count for day in sorted_days)
    if total != day_sum:
        raise DataValidationError(
            f"total_contributions ({total}) does not match the sum of daily counts ({day_sum})"
        )
    if sorted_days[0].date != range_from or sorted_days[-1].date != range_to:
        raise DataValidationError(
            "range does not match the first and last contribution day dates"
        )

    return ContributionData(
        user=user,
        days=sorted_days,
        total=total,
        categories=categories,
    )
