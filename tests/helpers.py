"""Deterministic test fixtures shared across the test suite."""

from __future__ import annotations

import copy
import dataclasses
import datetime as dt
from typing import Any, Iterable

from heatmap.model import (
    ContributionData,
    HourlyCommitBucket,
    parse_graphql_response,
)


def github_weekday(day: dt.date) -> int:
    return (day.weekday() + 1) % 7


def _level_for(count: int, max_count: int) -> str:
    if count <= 0 or max_count <= 0:
        return "NONE"
    ratio = count / max_count
    if ratio <= 0.25:
        return "FIRST_QUARTILE"
    if ratio <= 0.5:
        return "SECOND_QUARTILE"
    if ratio <= 0.75:
        return "THIRD_QUARTILE"
    return "FOURTH_QUARTILE"


def make_graphql_payload(
    counts: Iterable[int] | None = None,
    *,
    start: dt.date = dt.date(2026, 1, 1),
    user: str = "hdlopesrocha",
    categories: dict[str, int] | None = None,
    repositories: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Build a GraphQL-shaped contributionsCollection response."""

    values = list(counts) if counts is not None else [0] * 10
    if not values:
        raise ValueError("counts must not be empty")
    max_count = max(values)
    raw_days = []
    for offset, count in enumerate(values):
        date_value = start + dt.timedelta(days=offset)
        raw_days.append(
            {
                "date": date_value.isoformat(),
                "contributionCount": count,
                "contributionLevel": _level_for(count, max_count),
                "weekday": github_weekday(date_value),
            }
        )

    weeks: dict[dt.date, list[dict[str, Any]]] = {}
    for raw_day in raw_days:
        day_date = dt.date.fromisoformat(raw_day["date"])
        week_start = day_date - dt.timedelta(days=github_weekday(day_date))
        weeks.setdefault(week_start, []).append(raw_day)

    total = sum(values)
    default_categories = {
        "totalCommitContributions": total,
        "totalPullRequestContributions": 0,
        "totalIssueContributions": 0,
        "totalPullRequestReviewContributions": 0,
        "restrictedContributionsCount": 0,
    }
    if categories:
        default_categories.update(categories)

    repo_names = list(repositories) if repositories is not None else [
        "hdlopesrocha/hdlopesrocha"
    ]
    collection = {
        **default_categories,
        "commitContributionsByRepository": [
            {"repository": {"nameWithOwner": name}} for name in repo_names
        ],
        "contributionCalendar": {
            "totalContributions": total,
            "weeks": [
                {
                    "firstDay": week_start.isoformat(),
                    "contributionDays": days,
                }
                for week_start, days in sorted(weeks.items())
            ],
        },
    }
    return {
        "data": {
            "user": {
                "login": user,
                "contributionsCollection": collection,
            }
        }
    }


def make_data(
    counts: Iterable[int] | None = None,
    *,
    start: dt.date = dt.date(2026, 1, 1),
    user: str = "hdlopesrocha",
    categories: dict[str, int] | None = None,
    repositories: Iterable[str] | None = None,
    hourly_commits: Iterable[HourlyCommitBucket] = (),
) -> ContributionData:
    payload = make_graphql_payload(
        counts,
        start=start,
        user=user,
        categories=categories,
        repositories=repositories,
    )
    data = parse_graphql_response(payload, expected_login=user)
    return dataclasses.replace(
        data,
        hourly_commits=tuple(sorted(hourly_commits, key=lambda bucket: bucket.hour)),
    )


def sample_counts(length: int = 365) -> list[int]:
    """Representative year containing zero, low, medium and spike days."""

    counts: list[int] = []
    for index in range(length):
        if index % 13 == 0:
            count = 0
        elif index % 29 == 0:
            count = 140 + (index % 40)
        elif index % 7 == 0:
            count = 9 + (index % 6)
        elif index % 3 == 0:
            count = 3 + (index % 4)
        else:
            count = 1 + (index % 3)
        counts.append(count)
    return counts


def mutate(payload: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(payload)
