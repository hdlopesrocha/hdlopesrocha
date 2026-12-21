import datetime as dt
import json
import logging
import unittest
import urllib.request

from heatmap.github import (
    GitHubAuthError,
    GitHubFetchError,
    GitHubGraphQLError,
    GitHubRateLimitError,
    HttpResponse,
    fetch_contributions,
)
from heatmap.model import DataValidationError
from tests.helpers import make_graphql_payload


def json_response(payload, status=200, headers=None):
    return HttpResponse(
        status=status,
        headers=headers or {"Content-Type": "application/json"},
        body=json.dumps(payload).encode("utf-8"),
    )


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


class GitHubFetchTests(unittest.TestCase):
    def setUp(self):
        self.valid_payload = make_graphql_payload([0, 1, 2, 3, 5])
        self.from_date = dt.date(2026, 1, 1)
        self.to_date = dt.date(2026, 12, 31)
        self.token = "super-secret-token-value"

    def fetch(self, transport, **kwargs):
        defaults = dict(
            login="hdlopesrocha",
            token=self.token,
            from_date=self.from_date,
            to_date=self.to_date,
            endpoint="https://example.test/graphql",
            transport=transport,
            sleep=lambda _: None,
        )
        defaults.update(kwargs)
        return fetch_contributions(**defaults)

    def test_successful_request_and_parsing(self):
        transport = FakeTransport([json_response(self.valid_payload)])
        data = self.fetch(transport)
        self.assertEqual(data.total, 11)
        self.assertEqual(len(transport.requests), 1)
        request = transport.requests[0]
        self.assertEqual(request.full_url, "https://example.test/graphql")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(
            request.get_header("Authorization"), f"Bearer {self.token}"
        )
        self.assertIn("application/json", request.get_header("Content-type"))
        body = json.loads(request.data.decode("utf-8"))
        self.assertIn("contributionsCollection", body["query"])
        self.assertIn("contributionCalendar", body["query"])
        self.assertIn("totalCommitContributions", body["query"])
        self.assertIn("commitContributionsByRepository", body["query"])
        self.assertEqual(body["variables"]["login"], "hdlopesrocha")
        self.assertEqual(body["variables"]["from"], "2026-01-01T00:00:00Z")
        self.assertEqual(body["variables"]["to"], "2026-12-31T23:59:59Z")

    def test_retries_server_error_then_succeeds(self):
        transport = FakeTransport(
            [
                HttpResponse(500, {}, b"server error"),
                HttpResponse(502, {}, b"bad gateway"),
                json_response(self.valid_payload),
            ]
        )
        sleeps = []
        data = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(data.total, 11)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_retries_network_error_then_succeeds(self):
        transport = FakeTransport([OSError("connection reset"), json_response(self.valid_payload)])
        sleeps = []
        data = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(data.total, 11)
        self.assertEqual(sleeps, [1.0])

    def test_retries_invalid_json_then_succeeds(self):
        transport = FakeTransport(
            [HttpResponse(200, {}, b"<html>not json</html>"), json_response(self.valid_payload)]
        )
        sleeps = []
        data = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(data.total, 11)
        self.assertEqual(sleeps, [1.0])

    def test_retries_http_429_retry_after(self):
        transport = FakeTransport(
            [
                HttpResponse(429, {"Retry-After": "7"}, b"slow down"),
                json_response(self.valid_payload),
            ]
        )
        sleeps = []
        data = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(data.total, 11)
        self.assertEqual(sleeps, [7.0])

    def test_retries_http_403_rate_limit_reset(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    403,
                    {
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": "1025",
                        "Content-Type": "application/json",
                    },
                    b'{"message":"API rate limit exceeded"}',
                ),
                json_response(self.valid_payload),
            ]
        )
        sleeps = []
        data = self.fetch(transport, sleep=sleeps.append, now=lambda: 1000.0)
        self.assertEqual(data.total, 11)
        self.assertEqual(sleeps, [25.0])

    def test_rate_limit_wait_too_long_fails_gracefully(self):
        transport = FakeTransport(
            [
                HttpResponse(
                    403,
                    {
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": "5000",
                    },
                    b'{"message":"API rate limit exceeded"}',
                )
            ]
        )
        sleeps = []
        with self.assertRaises(GitHubRateLimitError):
            self.fetch(transport, sleep=sleeps.append, now=lambda: 1000.0)
        self.assertEqual(sleeps, [])

    def test_http_403_secondary_rate_limit_message(self):
        transport = FakeTransport(
            [
                HttpResponse(403, {}, b'{"message":"You have exceeded a secondary rate limit"}'),
                json_response(self.valid_payload),
            ]
        )
        sleeps = []
        data = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(data.total, 11)
        self.assertEqual(sleeps, [1.0])

    def test_retries_exhausted_on_5xx(self):
        transport = FakeTransport(
            [HttpResponse(503, {}, b"down"), HttpResponse(503, {}, b"down")]
        )
        sleeps = []
        with self.assertRaises(GitHubFetchError):
            self.fetch(transport, sleep=sleeps.append, max_attempts=2)
        self.assertEqual(sleeps, [1.0])

    def test_auth_error_does_not_retry_or_leak_token(self):
        transport = FakeTransport([HttpResponse(401, {}, b"bad credentials")])
        sleeps = []
        with self.assertRaises(GitHubAuthError) as context:
            self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(sleeps, [])
        self.assertNotIn(self.token, str(context.exception))
        self.assertEqual(len(transport.requests), 1)

    def test_missing_token(self):
        transport = FakeTransport([])
        with self.assertRaises(GitHubAuthError):
            self.fetch(transport, token="")

    def test_forbidden_without_rate_limit(self):
        transport = FakeTransport(
            [HttpResponse(403, {}, b'{"message":"Forbidden"}')]
        )
        with self.assertRaisesRegex(GitHubFetchError, "forbidden"):
            self.fetch(transport, sleep=lambda _: None)

    def test_unexpected_http_status(self):
        transport = FakeTransport([HttpResponse(418, {}, b"teapot")])
        with self.assertRaisesRegex(GitHubFetchError, "HTTP 418"):
            self.fetch(transport, sleep=lambda _: None)

    def test_graphql_errors_are_not_published(self):
        transport = FakeTransport(
            [json_response({"errors": [{"message": "Field does not exist"}]})]
        )
        with self.assertRaises(GitHubGraphQLError):
            self.fetch(transport, sleep=lambda _: None)

    def test_graphql_rate_limit_retries(self):
        transport = FakeTransport(
            [
                json_response(
                    {
                        "errors": [
                            {
                                "message": "API rate limit exceeded",
                                "type": "RATE_LIMITED",
                            }
                        ]
                    }
                ),
                json_response(self.valid_payload),
            ]
        )
        sleeps = []
        data = self.fetch(transport, sleep=sleeps.append)
        self.assertEqual(data.total, 11)
        self.assertEqual(sleeps, [1.0])

    def test_invalid_payload_raises_validation_error(self):
        bad_payload = make_graphql_payload([1, 2, 3])
        bad_payload["data"]["user"]["contributionsCollection"][
            "contributionCalendar"
        ]["weeks"][0]["contributionDays"][0]["contributionCount"] = -5
        transport = FakeTransport([json_response(bad_payload)])
        with self.assertRaises(DataValidationError):
            self.fetch(transport, sleep=lambda _: None)

    def test_input_validation(self):
        transport = FakeTransport([])
        with self.assertRaises(ValueError):
            self.fetch(transport, login="")
        with self.assertRaises(ValueError):
            self.fetch(
                transport,
                from_date=dt.date(2026, 1, 1),
                to_date=dt.date(2024, 1, 1),
            )
        with self.assertRaises(ValueError):
            self.fetch(
                transport,
                from_date=dt.date(2024, 1, 1),
                to_date=dt.date(2026, 1, 1),
            )
        with self.assertRaises(ValueError):
            self.fetch(transport, max_attempts=0)

    def test_token_not_logged_on_retry(self):
        transport = FakeTransport(
            [
                HttpResponse(503, {}, b"down"),
                json_response(self.valid_payload),
            ]
        )
        with self.assertLogs("heatmap.github", level=logging.WARNING) as captured:
            self.fetch(transport, sleep=lambda _: None)
        joined = "\n".join(captured.output)
        self.assertNotIn(self.token, joined)


if __name__ == "__main__":
    unittest.main()
