import copy
import unittest

from heatmap.model import (
    CATEGORY_KEYS,
    DataValidationError,
    parse_data_dict,
    parse_graphql_response,
)
from tests.helpers import make_graphql_payload, make_data, mutate


class ModelTests(unittest.TestCase):
    def test_parse_graphql_response(self):
        categories = {
            "totalCommitContributions": 12,
            "totalPullRequestContributions": 3,
            "totalIssueContributions": 2,
            "totalPullRequestReviewContributions": 1,
            "restrictedContributionsCount": 4,
        }
        payload = make_graphql_payload(
            [0, 1, 5, 12],
            user="hdlopesrocha",
            categories=categories,
            repositories=["b/repo", "a/repo", "b/repo"],
        )
        data = parse_graphql_response(payload, expected_login="HDLOPESROCHA")
        self.assertEqual(data.user, "hdlopesrocha")
        self.assertEqual(data.total, 18)
        self.assertEqual(data.max_count, 12)
        self.assertEqual(data.start_date.isoformat(), "2026-01-01")
        self.assertEqual(data.end_date.isoformat(), "2026-01-04")
        self.assertEqual(data.categories["commits"], 12)
        self.assertEqual(data.categories["pull_requests"], 3)
        self.assertEqual(data.categories["issues"], 2)
        self.assertEqual(data.categories["code_reviews"], 1)
        self.assertEqual(data.categories["restricted"], 4)
        self.assertEqual([day.count for day in data.days], [0, 1, 5, 12])
        self.assertEqual(data.commit_repositories, ("a/repo", "b/repo"))
        self.assertEqual(data.hourly_commits, ())

    def test_hourly_commits_round_trip(self):
        import datetime as dt

        from heatmap.model import HourlyCommitBucket

        hourly = (
            HourlyCommitBucket(
                hour=dt.datetime(2026, 1, 1, 15, tzinfo=dt.timezone.utc), count=4
            ),
            HourlyCommitBucket(
                hour=dt.datetime(2026, 1, 1, 9, tzinfo=dt.timezone.utc), count=2
            ),
        )
        data = make_data(
            [0, 2, 7, 1, 0],
            user="hdlopesrocha",
            repositories=["hdlopesrocha/hdlopesrocha"],
            hourly_commits=hourly,
        )
        raw = data.to_dict()
        self.assertEqual(
            raw["hourly_commits"],
            [
                {"hour": "2026-01-01T09:00:00Z", "count": 2},
                {"hour": "2026-01-01T15:00:00Z", "count": 4},
            ],
        )
        restored = parse_data_dict(copy.deepcopy(raw))
        self.assertEqual(restored, data)
        self.assertEqual(restored.commit_repositories, ("hdlopesrocha/hdlopesrocha",))

    def test_data_dict_round_trip(self):
        data = make_data([0, 2, 7, 1, 0], user="hdlopesrocha")
        restored = parse_data_dict(copy.deepcopy(data.to_dict()))
        self.assertEqual(restored, data)
        self.assertEqual(
            list(restored.to_dict()["categories"].keys()), list(CATEGORY_KEYS)
        )

    def test_days_are_sorted_and_duplicates_removed_check(self):
        payload = make_graphql_payload([1, 2, 3])
        weeks = payload["data"]["user"]["contributionsCollection"][
            "contributionCalendar"
        ]["weeks"]
        # Reverse the week order to verify canonical sorting.
        weeks.reverse()
        data = parse_graphql_response(payload)
        self.assertEqual(
            [day.date.isoformat() for day in data.days],
            ["2026-01-01", "2026-01-02", "2026-01-03"],
        )

    def test_graphql_errors_are_rejected(self):
        payload = make_graphql_payload([1, 2])
        payload["errors"] = [{"message": "Something went wrong"}]
        with self.assertRaisesRegex(DataValidationError, "errors"):
            parse_graphql_response(payload)

    def test_missing_or_incomplete_graphql_responses(self):
        valid = make_graphql_payload([0, 1, 2, 3])
        collection_path = (
            "data", "user", "contributionsCollection"
        )

        def collection(p):
            return p[collection_path[0]][collection_path[1]][collection_path[2]]

        cases = []

        p = mutate(valid); p["data"] = None; cases.append(("missing data", p))
        p = mutate(valid); p["data"]["user"] = None; cases.append(("missing user", p))
        p = mutate(valid); p["data"]["user"]["login"] = ""; cases.append(("empty login", p))
        p = mutate(valid); collection(p)["contributionCalendar"]["totalContributions"] = -1; cases.append(("negative total", p))
        p = mutate(valid); collection(p)["contributionCalendar"]["totalContributions"] = "4"; cases.append(("string total", p))
        p = mutate(valid); del collection(p)["contributionCalendar"]["totalContributions"]; cases.append(("missing calendar total", p))
        p = mutate(valid); del collection(p)["contributionCalendar"]; cases.append(("missing calendar", p))
        p = mutate(valid); collection(p)["contributionCalendar"] = None; cases.append(("null calendar", p))
        p = mutate(valid); collection(p)["contributionCalendar"]["weeks"] = []; cases.append(("empty weeks", p))
        p = mutate(valid); collection(p)["contributionCalendar"]["weeks"] = None; cases.append(("null weeks", p))
        p = mutate(valid); collection(p)["contributionCalendar"]["weeks"][0]["contributionDays"] = []; cases.append(("empty days", p))
        p = mutate(valid); del collection(p)["contributionCalendar"]["weeks"][0]["contributionDays"]; cases.append(("missing days", p))
        p = mutate(valid); del collection(p)["totalCommitContributions"]; cases.append(("missing category", p))
        p = mutate(valid); collection(p)["totalIssueContributions"] = -2; cases.append(("negative category", p))
        p = mutate(valid); collection(p)["restrictedContributionsCount"] = True; cases.append(("bool category", p))
        p = mutate(valid); del collection(p)["commitContributionsByRepository"]; cases.append(("missing repositories", p))
        p = mutate(valid); collection(p)["commitContributionsByRepository"] = None; cases.append(("null repositories", p))
        p = mutate(valid); collection(p)["commitContributionsByRepository"] = [{}]; cases.append(("missing repository", p))
        p = mutate(valid); collection(p)["commitContributionsByRepository"][0]["repository"]["nameWithOwner"] = "badname"; cases.append(("invalid repository name", p))

        first_day = lambda p: collection(p)["contributionCalendar"]["weeks"][0]["contributionDays"][0]

        p = mutate(valid); del first_day(p)["date"]; cases.append(("missing date", p))
        p = mutate(valid); first_day(p)["date"] = "01/01/2026"; cases.append(("bad date format", p))
        p = mutate(valid); first_day(p)["date"] = "2026-02-30"; cases.append(("invalid date", p))
        p = mutate(valid); first_day(p)["contributionCount"] = -1; cases.append(("negative day", p))
        p = mutate(valid); first_day(p)["contributionCount"] = 1.5; cases.append(("float day", p))
        p = mutate(valid); first_day(p)["contributionLevel"] = "EXTREME"; cases.append(("bad level", p))
        p = mutate(valid); first_day(p)["weekday"] = 6; cases.append(("weekday mismatch", p))
        p = mutate(valid); first_day(p)["weekday"] = 7; cases.append(("weekday range", p))

        p = mutate(valid)
        collection(p)["contributionCalendar"]["totalContributions"] += 1
        cases.append(("calendar total mismatch", p))
        p = mutate(valid)
        days = collection(p)["contributionCalendar"]["weeks"][0]["contributionDays"]
        days.append(copy.deepcopy(days[0]))
        cases.append(("duplicate day", p))

        for name, payload in cases:
            with self.subTest(case=name):
                with self.assertRaises(DataValidationError):
                    parse_graphql_response(payload)

    def test_login_mismatch_is_rejected(self):
        payload = make_graphql_payload([1, 2], user="someone-else")
        with self.assertRaisesRegex(DataValidationError, "expected"):
            parse_graphql_response(payload, expected_login="hdlopesrocha")

    def test_incomplete_data_json_is_rejected(self):
        valid = make_data([0, 1, 2, 3]).to_dict()
        cases = []

        p = mutate(valid); p["schema_version"] = 2; cases.append(("schema", p))
        p = mutate(valid); p["user"] = ""; cases.append(("user", p))
        p = mutate(valid); p["total_contributions"] = 999; cases.append(("total", p))
        p = mutate(valid); del p["categories"]["commits"]; cases.append(("categories", p))
        p = mutate(valid); p["categories"]["restricted"] = -1; cases.append(("negative category", p))
        p = mutate(valid); p["range"]["from"] = "2025-12-31"; cases.append(("range", p))
        p = mutate(valid); p["days"] = []; cases.append(("empty days", p))
        p = mutate(valid); del p["days"][0]["count"]; cases.append(("missing count", p))
        p = mutate(valid); p["days"][0]["weekday"] = 6; cases.append(("weekday", p))
        p = mutate(valid); p["days"].append(copy.deepcopy(p["days"][0])); cases.append(("duplicate", p))
        p = mutate(valid); p["days"][0]["date"] = "2026-01-01x"; cases.append(("bad date", p))
        p = mutate(valid); p["hourly_commits"] = "bad"; cases.append(("hourly not list", p))
        p = mutate(valid); p["hourly_commits"] = [{"hour": "2026-01-01T25:00:00Z", "count": 1}]; cases.append(("bad hour", p))
        p = mutate(valid); p["hourly_commits"] = [{"hour": "2026-01-01T12:00:00+01:00", "count": 1}]; cases.append(("hour not canonical", p))
        p = mutate(valid); p["hourly_commits"] = [{"hour": "2026-01-01T12:00:00Z", "count": -1}]; cases.append(("negative hourly count", p))
        p = mutate(valid); p["hourly_commits"] = [{"hour": "2026-01-01T12:00:00Z", "count": 1, "extra": 2}]; cases.append(("extra hourly key", p))
        p = mutate(valid)
        p["hourly_commits"] = [
            {"hour": "2026-01-01T12:00:00Z", "count": 1},
            {"hour": "2026-01-01T12:00:00Z", "count": 2},
        ]
        cases.append(("duplicate hourly bucket", p))
        p = mutate(valid); p["commit_repositories"] = ["invalid"]; cases.append(("invalid repository", p))
        p = mutate(valid); p["commit_repositories"] = "hdlopesrocha/hdlopesrocha"; cases.append(("repository not list", p))

        for name, payload in cases:
            with self.subTest(case=name):
                with self.assertRaises(DataValidationError):
                    parse_data_dict(payload)

    def test_all_zero_dataset_is_valid(self):
        data = make_data([0] * 30)
        self.assertEqual(data.total, 0)
        self.assertEqual(data.max_count, 0)
        self.assertEqual(parse_data_dict(data.to_dict()), data)


if __name__ == "__main__":
    unittest.main()
