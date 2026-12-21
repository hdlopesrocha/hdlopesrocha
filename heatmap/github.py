"""GitHub GraphQL client for contribution calendar data.

Uses only the Python standard library. Retries transient failures and rate
limits with bounded backoff, and never logs authentication tokens.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .model import ContributionData, parse_graphql_response

logger = logging.getLogger(__name__)

DEFAULT_ENDPOINT = "https://api.github.com/graphql"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_ATTEMPTS = 4
DEFAULT_BACKOFF_BASE = 1.0
DEFAULT_MAX_WAIT = 60.0

CONTRIBUTION_QUERY = """
query ContributionHeatmap($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    login
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      restrictedContributionsCount
      commitContributionsByRepository(maxRepositories: 100) {
        repository {
          nameWithOwner
        }
      }
      contributionCalendar {
        totalContributions
        weeks {
          firstDay
          contributionDays {
            date
            contributionCount
            contributionLevel
            weekday
          }
        }
      }
    }
  }
}
""".strip()


class GitHubFetchError(RuntimeError):
    """A GitHub API request failed."""


class GitHubAuthError(GitHubFetchError):
    """Authentication failed or no token was supplied."""


class GitHubRateLimitError(GitHubFetchError):
    """The GitHub API rate limit prevented a successful request."""


class GitHubGraphQLError(GitHubFetchError):
    """The GraphQL response contained errors."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


Transport = Callable[[urllib.request.Request, float], HttpResponse]


def default_transport(request: urllib.request.Request, timeout: float) -> HttpResponse:
    """Perform one HTTP request, returning error statuses instead of raising."""

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return HttpResponse(
                status=response.status,
                headers=dict(response.headers.items()),
                body=response.read(),
            )
    except urllib.error.HTTPError as exc:
        headers = dict(exc.headers.items()) if exc.headers is not None else {}
        try:
            body = exc.read()
        finally:
            exc.close()
        return HttpResponse(status=exc.code, headers=headers, body=body)
    except urllib.error.URLError as exc:
        raise OSError(f"network error: {exc.reason}") from exc


def _lower_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {str(key).lower(): str(value) for key, value in headers.items()}


def _retry_after_seconds(headers: Mapping[str, str], now: float) -> float | None:
    retry_after = headers.get("retry-after")
    if retry_after is not None:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            pass
    remaining = headers.get("x-ratelimit-remaining")
    reset = headers.get("x-ratelimit-reset")
    if remaining == "0" and reset is not None:
        try:
            return max(1.0, float(reset) - now)
        except ValueError:
            return None
    return None


def _is_rate_limit_http(status: int, headers: Mapping[str, str], body: bytes) -> bool:
    if status == 429 or headers.get("x-ratelimit-remaining") == "0":
        return True
    if "retry-after" in headers:
        return True
    if status == 403:
        try:
            text = body.decode("utf-8", errors="replace").lower()
        except Exception:  # pragma: no cover - defensive
            return False
        return "rate limit" in text or "secondary rate" in text
    return False


def _graphql_errors_rate_limited(errors: Any) -> bool:
    if not isinstance(errors, list):
        return False
    for error in errors:
        if not isinstance(error, dict):
            continue
        candidates = [
            error.get("type"),
            (error.get("extensions") or {}).get("type")
            if isinstance(error.get("extensions"), dict)
            else None,
            (error.get("extensions") or {}).get("code")
            if isinstance(error.get("extensions"), dict)
            else None,
        ]
        for candidate in candidates:
            if candidate and str(candidate).upper() in {"RATE_LIMITED", "RATE_LIMIT"}:
                return True
        message = str(error.get("message", "")).lower()
        if "rate limit" in message:
            return True
    return False


def _summarize_graphql_errors(errors: Any) -> str:
    if not isinstance(errors, list):
        return str(errors)[:300]
    messages = []
    for error in errors:
        if isinstance(error, dict):
            messages.append(str(error.get("message", error)))
        else:
            messages.append(str(error))
    return "; ".join(messages)[:500]


def _sleep_or_fail(
    *,
    attempt: int,
    max_attempts: int,
    delay: float,
    max_wait: float,
    error_factory: Callable[[str], GitHubFetchError],
    message: str,
    sleep: Callable[[float], None],
) -> None:
    if attempt >= max_attempts:
        raise error_factory(f"{message} (after {attempt} attempts)")
    if delay > max_wait:
        raise error_factory(
            f"{message}; required retry wait of {delay:.0f}s exceeds limit of "
            f"{max_wait:.0f}s"
        )
    logger.warning(
        "GitHub request failed (%s); retrying in %.1fs (attempt %d/%d)",
        message,
        delay,
        attempt + 1,
        max_attempts,
    )
    sleep(delay)


def fetch_contributions(
    login: str,
    token: str,
    from_date: dt.date,
    to_date: dt.date,
    *,
    endpoint: str = DEFAULT_ENDPOINT,
    transport: Transport = default_transport,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.time,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    timeout: float = DEFAULT_TIMEOUT,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    max_wait: float = DEFAULT_MAX_WAIT,
) -> ContributionData:
    """Fetch and validate a user's contribution calendar via GraphQL."""

    if not isinstance(login, str) or not login.strip():
        raise ValueError("A GitHub login is required")
    if not token:
        raise GitHubAuthError(
            "No GitHub token supplied. Set CONTRIBUTIONS_TOKEN (or GITHUB_TOKEN)."
        )
    if from_date > to_date:
        raise ValueError("from_date must not be after to_date")
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    if (to_date - from_date).days > 365:
        raise ValueError("Contribution date range cannot exceed one year")

    payload = {
        "query": CONTRIBUTION_QUERY,
        "variables": {
            "login": login,
            "from": f"{from_date.isoformat()}T00:00:00Z",
            "to": f"{to_date.isoformat()}T23:59:59Z",
        },
    }
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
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
                message=f"network error: {exc}",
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
                    message=f"invalid JSON response: {exc}",
                    sleep=sleep,
                )
                continue

            if isinstance(decoded, dict) and decoded.get("errors"):
                errors = decoded["errors"]
                if _graphql_errors_rate_limited(errors):
                    delay = _retry_after_seconds(headers, now())
                    if delay is None:
                        delay = min(backoff_base * (2 ** (attempt - 1)), max_wait)
                    _sleep_or_fail(
                        attempt=attempt,
                        max_attempts=max_attempts,
                        delay=delay,
                        max_wait=max_wait,
                        error_factory=GitHubRateLimitError,
                        message=f"GitHub GraphQL rate limit: {_summarize_graphql_errors(errors)}",
                        sleep=sleep,
                    )
                    continue
                raise GitHubGraphQLError(
                    "GitHub GraphQL returned errors: "
                    + _summarize_graphql_errors(errors)
                )

            # Raises DataValidationError for malformed/incomplete responses so
            # callers never publish a partial visualization.
            return parse_graphql_response(decoded, expected_login=login)

        if status == 401:
            raise GitHubAuthError(
                "GitHub rejected the token (HTTP 401). Check CONTRIBUTIONS_TOKEN."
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
                message=f"GitHub API rate limit (HTTP {status})",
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
                message=f"GitHub API server error (HTTP {status})",
                sleep=sleep,
            )
            continue

        if status == 403:
            raise GitHubFetchError(
                "GitHub API forbidden (HTTP 403). Check token permissions "
                "(contents: read and access to the profile user)."
            )
        raise GitHubFetchError(f"Unexpected GitHub API response (HTTP {status})")

    raise GitHubFetchError("GitHub request failed after retries")  # pragma: no cover
