import datetime as dt
import json
import logging
import unittest

from heatmap.github import (
    GitHubAuthError,
    GitHubFetchError,
    GitHubRateLimitError,
    HttpResponse,
)
from heatmap.hourly import fetch_hourly_commits
from heatmap.model import DataValidationError, HourlyCommitBucket


def commit_item(sha, timestamp, *, use_committer=False):
    date_key = "committer" if use_committer else "author"
    return {
        "sha": sha,
        "commit": {
            "author": {} if use_committer else {"date": timestamp},
            "committer": {"date": timestamp},
        },
    }


def list_response(items, *, headers=None):
    merged = {"Content-Type": "application/json"}
    if headers:
        merged.update(headers)
    return HttpResponse(200, merged, json.dumps(items).encode("utf-8"))


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("Unexpected extra transport call")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class HourlyFetchTests(unittest.TestCase):
    def setUp(self):
        self.token = "secret-token-value"
        self.from_date = dt.date(2025, 12, 31)
        self.to_date = dt.date(2026, 1, 2)

    def fetch(self, transport, repositories=("owner/repo",), **kwargs):
        defaults = dict(
            login="hdlopesrocha",
            token=self.token,
            from_date=self.from_date,
            to_date=self.to_date,
            repositories=repositories,
            api_base="https://api.example",
            transport=transport,
            sleep=lambda _: None,
        )
        defaults.update(kwargs)
        return fetch_hourly_commits(**defaults)

    def test_aggregates_commits_by_utc_hour_across_repositories(self):
        first = [
            commit_item("a1", "2026-01-01T00:30:00+01:00"),  # 2025-12-31 23:30 UTC
            commit_item("a2", "2026-01-01T10:15:00Z"),
            commit_item("a3", "2026-01-01T10:45:00Z"),
            commit_item("a4", "2025-12-30T12:00:00Z"),  # outside range
        ]
        second = [
            commit_item("b1", "2026-01-01T10:05:00Z"),
            commit_item("b2", "2026-01-01T10:55:00+00:00", use_committer=True),
        ]
        transport = FakeTransport([list_response(first), list_response(second)])
        buckets = self.fetch(transport, repositories=("owner/repo", "owner/other"))
        self.assertEqual(
            buckets,
            (
                HourlyCommitBucket(
                    hour=dt.datetime(2025, 12, 31, 23, tzinfo=dt.timezone.utc),
                    count=1,
                ),
                HourlyCommitBucket(
                    hour=dt.datetime(2026, 1, 1, 10, tzinfo=dt.timezone.utc),
                    count=4,
                ),
            ),
        )
        self.assertEqual(len(transport.requests), 2)
        urls = {request.full_url for request in transport.requests}
        self.assertTrue(
            any(url.startswith("https://api.example/repos/owner/repo/commits?") for url in urls)
        )
        self.assertTrue(
            any(url.startswith("https://api.example/repos/owner/other/commits?") for url in urls)
        )
        first_request = transport.requests[0]
        self.assertEqual(first_request.get_method(), "GET")
        self.assertEqual(
            first_request.get_header("Authorization"), f"Bearer {self.token}"
        )
        url = next(url for url in urls if "/repos/owner/repo/" in url)
        self.assertIn("author=hdlopesrocha", url)
        self.assertIn("since=2025-12-31T00%3A00%3A00Z", url)
        self.assertIn("until=2026-01-03T00%3A00%3A00Z", url)
        self.assertIn("per_page=100", url)

    def test_follows_next_link_pagination_and_deduplicates_shas(self):
        first = [commit_item("a1", "2026-01-01T10:15:00Z")]
        second = [
            commit_item("a1", "2026-01-01T10:15:00Z"),  # duplicate sha
            commit_item("a2", "2026-01-01T10:30:00Z"),
        ]
        transport = FakeTransport(
            [
                list_response(
                    first,
                    headers={
                        "Link": '<https://api.example/next-page?page=2>; rel="next"'
                    },
                ),
                list_response(second),
            ]
        )
        buckets = self.fetch(transport)
        self.assertEqual(len(buckets), 1)
        self.assertEqual(buckets[0].count, 2)
        self.assertEqual(transport.requests[1].full_url, "https://api.example/next-page?page=2")

    def test_empty_repository_409_is_skipped(self):
        transport = FakeTransport(
            [
                HttpResponse(409, {}, b'{"message":"Git Repository is empty."}'),
                list_response([commit_item("b1", "2026-01-01T08:00:00Z")]),
            ]
        )
        buckets = self.fetch(transport, repositories=("owner/empty", "owner/normal"))
        self.assertEqual(len(buckets), 1)
        self.assertEqual(buckets[0].hour.hour, 8)
        self.assertEqual(buckets[0].count, 1)

    def test_no_repositories_returns_empty_without_requests(self):
        transport = FakeTransport([])
        self.assertEqual(self.fetch(transport, repositories=()), ())
        self.assertEqual(transport.requests, [])

    def test_retries_server_and_network_errors(self):
        transport = FakeTransport(
            [
                HttpResponse(500, {}, b"error"),
                OSError("connection reset"),
                list_response([commit_item("a1", "2026-01-01T10:00:00Z")]),
            ]
        )
        sleeps = []
        buckets = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(len(buckets), 1)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_retries_invalid_json(self):
        transport = FakeTransport(
            [
                HttpResponse(200, {}, b"not json"),
                list_response([commit_item("a1", "2026-01-01T10:00:00Z")]),
            ]
        )
        sleeps = []
        buckets = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(len(buckets), 1)
        self.assertEqual(sleeps, [1.0])

    def test_rate_limit_retry_after(self):
        transport = FakeTransport(
            [
                HttpResponse(429, {"Retry-After": "5"}, b"slow down"),
                list_response([commit_item("a1", "2026-01-01T10:00:00Z")]),
            ]
        )
        sleeps = []
        buckets = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(len(buckets), 1)
        self.assertEqual(sleeps, [5.0])

    def test_rate_limit_http_403_reset(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    403,
                    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1030"},
                    b"rate limit exceeded",
                ),
                list_response([commit_item("a1", "2026-01-01T10:00:00Z")]),
            ]
        )
        sleeps = []
        buckets = self.fetch(transport, sleep=sleeps.append, now=lambda: 1000.0)
        self.assertEqual(len(buckets), 1)
        self.assertEqual(sleeps, [30.0])

    def test_long_rate_limit_wait_fails_gracefully(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    403,
                    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "5000"},
                    b"rate limit exceeded",
                )
            ]
        )
        sleeps = []
        with self.assertRaises(GitHubRateLimitError):
            self.fetch(transport, sleep=sleeps.append, now=lambda: 1000.0)
        self.assertEqual(sleeps, [])

    def test_auth_and_not_found_errors_do_not_leak_token(self):
        transport = FakeTransport([HttpResponse(401, {}, b"bad credentials")])
        with self.assertRaises(GitHubAuthError) as context:
            self.fetch(transport, sleep=lambda _: None)
        self.assertNotIn(self.token, str(context.exception))

        transport = FakeTransport([HttpResponse(404, {}, b"not found")])
        with self.assertRaisesRegex(GitHubFetchError, "owner/repo"):
            self.fetch(transport, sleep=lambda _: None)

        transport = FakeTransport([HttpResponse(403, {}, b"forbidden")])
        with self.assertRaisesRegex(GitHubFetchError, "forbidden"):
            self.fetch(transport, sleep=lambda _: None)

        transport = FakeTransport([HttpResponse(418, {}, b"teapot")])
        with self.assertRaisesRegex(GitHubFetchError, "HTTP 418"):
            self.fetch(transport, sleep=lambda _: None)

    def test_retries_exhausted(self):
        transport = FakeTransport(
            [HttpResponse(503, {}, b"down"), HttpResponse(503, {}, b"down")]
        )
        sleeps = []
        with self.assertRaises(GitHubFetchError):
            self.fetch(transport, sleep=sleeps.append, max_attempts=2)
        self.assertEqual(sleeps, [1.0])

    def test_invalid_commit_payloads_are_rejected(self):
        cases = [
            ("missing sha", [{"commit": {"author": {"date": "2026-01-01T10:00:00Z"}}}]),
            ("missing commit", [{"sha": "abc"}]),
            ("missing timestamp", [{"sha": "abc", "commit": {}}]),
            ("invalid timestamp", [{"sha": "abc", "commit": {"author": {"date": "nope"}}}]),
            ("no timezone", [{"sha": "abc", "commit": {"author": {"date": "2026-01-01T10:00:00"}}}]),
        ]
        for name, items in cases:
            with self.subTest(case=name):
                transport = FakeTransport([list_response(items)])
                with self.assertRaises(DataValidationError):
                    self.fetch(transport, sleep=lambda _: None)

        transport = FakeTransport([HttpResponse(200, {}, b'{"not":"a list"}')])
        with self.assertRaises(DataValidationError):
            self.fetch(transport, sleep=lambda _: None)

    def test_max_pages_is_enforced(self):
        transport = FakeTransport(
            [list_response([commit_item("a1", "2026-01-01T10:00:00Z")], headers={"Link": '<https://api.example/page2>; rel="next"'})]
        )
        with self.assertRaisesRegex(GitHubFetchError, "Exceeded 1 pages"):
            self.fetch(transport, sleep=lambda _: None, max_pages=1)

    def test_input_validation(self):
        transport = FakeTransport([])
        with self.assertRaises(GitHubAuthError):
            self.fetch(transport, token="")
        with self.assertRaises(ValueError):
            self.fetch(transport, repositories=("badname",))
        with self.assertRaises(ValueError):
            self.fetch(
                transport,
                from_date=dt.date(2026, 1, 2),
                to_date=dt.date(2026, 1, 1),
            )
        with self.assertRaises(ValueError):
            self.fetch(
                transport,
                from_date=dt.date(2024, 1, 1),
                to_date=dt.date(2026, 1, 1),
            )
        with self.assertRaises(ValueError):
            self.fetch(transport, max_attempts=0)
        with self.assertRaises(ValueError):
            self.fetch(transport, max_pages=0)

    def test_token_not_logged(self):
        transport = FakeTransport(
            [
                HttpResponse(503, {}, b"down"),
                list_response([commit_item("a1", "2026-01-01T10:00:00Z")]),
            ]
        )
        with self.assertLogs("heatmap.hourly", level=logging.INFO) as captured:
            self.fetch(transport, sleep=lambda _: None)
        joined = "\n".join(captured.output)
        self.assertNotIn(self.token, joined)


if __name__ == "__main__":
    unittest.main()
