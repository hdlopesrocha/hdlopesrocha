"""Fetch real commit timestamps and aggregate them into UTC hour buckets.

GitHub's contribution calendar only exposes daily totals. To provide an hourly
heatmap without inventing data, this module reads actually authored commits
from the repositories in which the user made commit contributions during the
requested range, using the GitHub REST commits API.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from typing import Callable, Iterable, Mapping

from .github import (
    DEFAULT_BACKOFF_BASE,
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_MAX_WAIT,
    DEFAULT_TIMEOUT,
    GitHubAuthError,
    GitHubFetchError,
    GitHubRateLimitError,
    Transport,
    _is_rate_limit_http,
    _lower_headers,
    _retry_after_seconds,
    _sleep_or_fail,
    default_transport,
)
from .model import DataValidationError, HourlyCommitBucket

logger = logging.getLogger(__name__)

DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_MAX_PAGES = 100
NEXT_LINK = re.compile(r'<([^>]+)>;\s*rel="next"')


def _parse_commit_timestamp(value: object, path: str) -> dt.datetime:
    if not isinstance(value, str) or not value.strip():
        raise DataValidationError(f"{path} must be an ISO-8601 timestamp")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise DataValidationError(f"{path} is not a valid timestamp") from exc
    if parsed.tzinfo is None:
        raise DataValidationError(f"{path} must include a timezone offset")
    return parsed.astimezone(dt.timezone.utc)


def _extract_commit_timestamp(item: object, path: str) -> tuple[str, dt.datetime]:
    if not isinstance(item, dict):
        raise DataValidationError(f"{path} must be an object")
    sha = item.get("sha")
    if not isinstance(sha, str) or not sha.strip():
        raise DataValidationError(f"{path}.sha is missing")
    commit = item.get("commit")
    if not isinstance(commit, dict):
        raise DataValidationError(f"{path}.commit is missing")
    author = commit.get("author")
    committer = commit.get("committer")
    date_value = author.get("date") if isinstance(author, dict) else None
    if not isinstance(date_value, str) and isinstance(committer, dict):
        date_value = committer.get("date")
    timestamp = _parse_commit_timestamp(date_value, f"{path}.commit.author.date")
    return sha.strip(), timestamp


def _request_commits_page(
    url: str,
    *,
    token: str,
    repo: str,
    transport: Transport,
    sleep: Callable[[float], None],
    now: Callable[[], float],
    max_attempts: int,
    timeout: float,
    backoff_base: float,
    max_wait: float,
) -> tuple[list[object], Mapping[str, str]] | None:
    """Return one commits page, or None when the repository is empty."""

    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "hdlopesrocha-logarithmic-heatmap/1.0",
        },
    )

    for attempt in range(1, max_attempts + 1):
        try:
            response = transport(request, timeout)
        except (OSError, TimeoutError) as exc:
            delay = min(backoff_base * (2 ** (attempt - 1)), max_wait)
            _sleep_or_fail(
                attempt=attempt,
                max_attempts=max_attempts,
                delay=delay,
                max_wait=max_wait,
                error_factory=GitHubFetchError,
                message=f"network error while fetching commits for {repo}: {exc}",
                sleep=sleep,
            )
            continue

        status = response.status
        headers = _lower_headers(response.headers)

        if status == 200:
            try:
                decoded = json.loads(response.body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                delay = min(backoff_base * (2 ** (attempt - 1)), max_wait)
                _sleep_or_fail(
                    attempt=attempt,
                    max_attempts=max_attempts,
                    delay=delay,
                    max_wait=max_wait,
                    error_factory=GitHubFetchError,
                    message=f"invalid JSON from commits API for {repo}: {exc}",
                    sleep=sleep,
                )
                continue
            if not isinstance(decoded, list):
                raise DataValidationError(
                    f"Commits API response for {repo} is not a JSON list"
                )
            return decoded, headers

        if status == 409:
            return None

        if status == 401:
            raise GitHubAuthError(
                "GitHub rejected the token (HTTP 401) while fetching commits."
            )

        if status in (403, 429) and _is_rate_limit_http(status, headers, response.body):
            delay = _retry_after_seconds(headers, now())
            if delay is None:
                delay = min(backoff_base * (2 ** (attempt - 1)), max_wait)
            _sleep_or_fail(
                attempt=attempt,
                max_attempts=max_attempts,
                delay=delay,
                max_wait=max_wait,
                error_factory=GitHubRateLimitError,
                message=f"GitHub API rate limit while fetching commits for {repo} (HTTP {status})",
                sleep=sleep,
            )
            continue

        if 500 <= status <= 599:
            delay = min(backoff_base * (2 ** (attempt - 1)), max_wait)
            _sleep_or_fail(
                attempt=attempt,
                max_attempts=max_attempts,
                delay=delay,
                max_wait=max_wait,
                error_factory=GitHubFetchError,
                message=f"GitHub API server error while fetching commits for {repo} (HTTP {status})",
                sleep=sleep,
            )
            continue

        if status == 404:
            raise GitHubFetchError(
                f"Repository {repo} was not found or the token cannot read it (HTTP 404)."
            )
        if status == 403:
            raise GitHubFetchError(
                f"GitHub API forbidden while fetching commits for {repo} (HTTP 403). "
                "Check token permissions."
            )
        raise GitHubFetchError(
            f"Unexpected GitHub API response while fetching commits for {repo} (HTTP {status})"
        )

    raise GitHubFetchError(
        f"Fetching commits for {repo} failed after retries"
    )  # pragma: no cover


def fetch_hourly_commits(
    login: str,
    token: str,
    from_date: dt.date,
    to_date: dt.date,
    repositories: Iterable[str],
    *,
    api_base: str = DEFAULT_API_BASE,
    transport: Transport = default_transport,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.time,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    timeout: float = DEFAULT_TIMEOUT,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    max_wait: float = DEFAULT_MAX_WAIT,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> tuple[HourlyCommitBucket, ...]:
    """Fetch commit timestamps and aggregate counts per UTC hour.

    Commits are read from ``repositories`` (``owner/name`` strings) with the
    author filter set to ``login`` and the requested date range. Counts are
    exact commit counts per UTC hour; no PR/issue/review timestamps are
    estimated here.
    """

    if not isinstance(login, str) or not login.strip():
        raise ValueError("A GitHub login is required")
    if not token:
        raise GitHubAuthError(
            "No GitHub token supplied. Set CONTRIBUTIONS_TOKEN (or GITHUB_TOKEN)."
        )
    if from_date > to_date:
        raise ValueError("from_date must not be after to_date")
    if (to_date - from_date).days > 365:
        raise ValueError("Commit date range cannot exceed one year")
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    if max_pages < 1:
        raise ValueError("max_pages must be >= 1")

    repo_names: list[str] = []
    seen_repos: set[str] = set()
    for repo in repositories:
        if not isinstance(repo, str) or not repo.strip() or "/" not in repo:
            raise ValueError(f"Invalid repository name: {repo!r}")
        cleaned = repo.strip()
        if cleaned not in seen_repos:
            seen_repos.add(cleaned)
            repo_names.append(cleaned)
    repo_names.sort()
    if not repo_names:
        logger.info("No repositories with commit contributions; hourly commits are empty.")
        return ()

    start_dt = dt.datetime.combine(from_date, dt.time.min, tzinfo=dt.timezone.utc)
    end_exclusive = dt.datetime.combine(
        to_date + dt.timedelta(days=1), dt.time.min, tzinfo=dt.timezone.utc
    )
    since = f"{from_date.isoformat()}T00:00:00Z"
    until = f"{(to_date + dt.timedelta(days=1)).isoformat()}T00:00:00Z"

    hour_counts: dict[dt.datetime, int] = {}
    total_commits = 0

    for repo in repo_names:
        encoded_repo = urllib.parse.quote(repo, safe="/")
        query = urllib.parse.urlencode(
            {
                "author": login,
                "since": since,
                "until": until,
                "per_page": "100",
                "page": "1",
            }
        )
        next_url: str | None = (
            f"{api_base.rstrip('/')}/repos/{encoded_repo}/commits?{query}"
        )
        page_number = 1
        repo_commits = 0
        repo_seen_shas: set[str] = set()

        while next_url is not None:
            if page_number > max_pages:
                raise GitHubFetchError(
                    f"Exceeded {max_pages} pages while fetching commits for {repo}"
                )
            result = _request_commits_page(
                next_url,
                token=token,
                repo=repo,
                transport=transport,
                sleep=sleep,
                now=now,
                max_attempts=max_attempts,
                timeout=timeout,
                backoff_base=backoff_base,
                max_wait=max_wait,
            )
            if result is None:
                logger.info("Repository %s is empty; skipping commits.", repo)
                break
            items, headers = result
            for index, item in enumerate(items):
                path = f"{repo} commits page {page_number} item {index}"
                sha, timestamp = _extract_commit_timestamp(item, path)
                if sha in repo_seen_shas:
                    continue
                repo_seen_shas.add(sha)
                if not (start_dt <= timestamp < end_exclusive):
                    continue
                hour = timestamp.replace(minute=0, second=0, microsecond=0)
                hour_counts[hour] = hour_counts.get(hour, 0) + 1
                repo_commits += 1
                total_commits += 1

            link_header = headers.get("link", "")
            match = NEXT_LINK.search(link_header)
            next_url = match.group(1) if match else None
            page_number += 1

        logger.info("Fetched %d commits from %s", repo_commits, repo)

    buckets = tuple(
        HourlyCommitBucket(hour=hour, count=hour_counts[hour])
        for hour in sorted(hour_counts)
        if hour_counts[hour] > 0
    )
    logger.info(
        "Aggregated %d commits into %d UTC hour buckets across %d repositories.",
        total_commits,
        len(buckets),
        len(repo_names),
    )
    return buckets
