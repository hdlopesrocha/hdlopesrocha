import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from heatmap import cli
from heatmap.github import GitHubFetchError
from heatmap.model import HourlyCommitBucket, parse_data_dict
from tests.helpers import make_data, make_graphql_payload

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "heatmap.json"


class CliTests(unittest.TestCase):
    def test_render_from_data_file_is_deterministic(self):
        hourly = (
            HourlyCommitBucket(
                hour=__import__("datetime").datetime(
                    2026, 1, 1, 12, tzinfo=__import__("datetime").timezone.utc
                ),
                count=3,
            ),
        )
        data = make_data(
            [0, 1, 4, 100],
            start=__import__("datetime").date(2026, 1, 1),
            hourly_commits=hourly,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            data_path = temp / "data.json"
            data_path.write_text(json.dumps(data.to_dict()), encoding="utf-8")
            out_dir = temp / "out"
            args = [
                "render",
                "--data",
                str(data_path),
                "--config",
                str(CONFIG_PATH),
                "--out-dir",
                str(out_dir),
            ]
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(args), 0)
            for name in (
                "heatmap.svg",
                "hourly-90d.svg",
                "data.json",
                "index.html",
                ".nojekyll",
            ):
                self.assertTrue((out_dir / name).is_file(), name)
            first = {
                name: (out_dir / name).read_bytes()
                for name in ("heatmap.svg", "hourly-90d.svg", "data.json", "index.html")
            }
            self.assertEqual(parse_data_dict(json.loads(first["data.json"])), data)
            self.assertIn(b"<svg", first["heatmap.svg"])
            self.assertIn(b"<svg", first["hourly-90d.svg"])
            self.assertIn(b"hourly github commit heatmap", first["hourly-90d.svg"].lower())

            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(args), 0)
            second = {
                name: (out_dir / name).read_bytes()
                for name in ("heatmap.svg", "hourly-90d.svg", "data.json", "index.html")
            }
            self.assertEqual(first, second)

    def test_render_rejects_invalid_data_without_writing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            data_path = temp / "bad.json"
            data_path.write_text('{"schema_version": 1, "days": []}', encoding="utf-8")
            out_dir = temp / "out"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = cli.main(
                    [
                        "render",
                        "--data",
                        str(data_path),
                        "--config",
                        str(CONFIG_PATH),
                        "--out-dir",
                        str(out_dir),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("error:", stderr.getvalue())
            self.assertFalse(out_dir.exists())

    def test_update_failure_does_not_publish_partial_outputs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            out_dir = Path(temp_dir) / "out"
            stderr = io.StringIO()
            with mock.patch(
                "heatmap.cli.fetch_contributions",
                side_effect=GitHubFetchError("API unavailable"),
            ), mock.patch.dict(os.environ, {"CONTRIBUTIONS_TOKEN": "dummy-token"}), contextlib.redirect_stderr(stderr):
                code = cli.main(
                    [
                        "update",
                        "--user",
                        "hdlopesrocha",
                        "--from",
                        "2026-01-01",
                        "--to",
                        "2026-12-31",
                        "--config",
                        str(CONFIG_PATH),
                        "--out-dir",
                        str(out_dir),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("API unavailable", stderr.getvalue())
            self.assertFalse(out_dir.exists())

    def test_update_without_token_fails_before_network(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            out_dir = Path(temp_dir) / "out"
            stderr = io.StringIO()
            env = {"CONTRIBUTIONS_TOKEN": "", "GITHUB_TOKEN": ""}
            with mock.patch.dict(os.environ, env), contextlib.redirect_stderr(stderr):
                code = cli.main(
                    [
                        "update",
                        "--user",
                        "hdlopesrocha",
                        "--from",
                        "2026-01-01",
                        "--to",
                        "2026-12-31",
                        "--config",
                        str(CONFIG_PATH),
                        "--out-dir",
                        str(out_dir),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("No GitHub token", stderr.getvalue())
            self.assertFalse(out_dir.exists())

    def test_update_success_writes_outputs_and_summary(self):
        import datetime as dt

        data = make_data(
            [0, 1, 2, 50],
            start=dt.date(2026, 1, 1),
            repositories=["hdlopesrocha/hdlopesrocha", "hdlopesrocha/other"],
        )
        hourly = (
            HourlyCommitBucket(
                hour=dt.datetime(2026, 1, 2, 9, tzinfo=dt.timezone.utc), count=4
            ),
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            out_dir = temp / "out"
            summary_path = temp / "summary.md"
            env = {
                "CONTRIBUTIONS_TOKEN": "dummy-token",
                "GITHUB_STEP_SUMMARY": str(summary_path),
            }
            captured = {}
            hourly_captured = {}

            def fake_fetch(login, token, from_date, to_date, **kwargs):
                captured.update(
                    login=login,
                    token=token,
                    from_date=from_date,
                    to_date=to_date,
                    kwargs=kwargs,
                )
                return data

            def fake_hourly(login, token, from_date, to_date, repositories, **kwargs):
                hourly_captured.update(
                    login=login,
                    token=token,
                    from_date=from_date,
                    to_date=to_date,
                    repositories=tuple(repositories),
                    kwargs=kwargs,
                )
                return hourly

            with mock.patch("heatmap.cli.fetch_contributions", side_effect=fake_fetch), mock.patch(
                "heatmap.cli.fetch_hourly_commits", side_effect=fake_hourly
            ), mock.patch.dict(os.environ, env), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main(
                    [
                        "update",
                        "--user",
                        "hdlopesrocha",
                        "--from",
                        "2026-01-01",
                        "--to",
                        "2026-01-04",
                        "--config",
                        str(CONFIG_PATH),
                        "--out-dir",
                        str(out_dir),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(captured["login"], "hdlopesrocha")
            self.assertEqual(captured["token"], "dummy-token")
            self.assertEqual(captured["from_date"].isoformat(), "2026-01-01")
            self.assertEqual(captured["to_date"].isoformat(), "2026-01-04")
            self.assertEqual(hourly_captured["login"], "hdlopesrocha")
            self.assertEqual(hourly_captured["token"], "dummy-token")
            self.assertEqual(
                hourly_captured["repositories"],
                ("hdlopesrocha/hdlopesrocha", "hdlopesrocha/other"),
            )
            for name in (
                "heatmap.svg",
                "hourly-90d.svg",
                "data.json",
                "index.html",
                ".nojekyll",
            ):
                self.assertTrue((out_dir / name).is_file(), name)
            stored = parse_data_dict(json.loads((out_dir / "data.json").read_text()))
            self.assertEqual(stored, __import__("dataclasses").replace(data, hourly_commits=hourly))
            summary = summary_path.read_text()
            self.assertIn("Total contributions:** 53", summary)
            self.assertIn("Hourly commit buckets:** 1 (4 commits)", summary)
            self.assertIn("logarithmic, 5 levels", summary)
            self.assertNotIn("dummy-token", summary)

    def test_hourly_failure_does_not_publish_partial_outputs(self):
        data = make_data([0, 1, 2], start=__import__("datetime").date(2026, 1, 1))
        with tempfile.TemporaryDirectory() as temp_dir:
            out_dir = Path(temp_dir) / "out"
            stderr = io.StringIO()
            with mock.patch("heatmap.cli.fetch_contributions", return_value=data), mock.patch(
                "heatmap.cli.fetch_hourly_commits",
                side_effect=GitHubFetchError("commits API down"),
            ), mock.patch.dict(
                os.environ, {"CONTRIBUTIONS_TOKEN": "dummy-token"}
            ), contextlib.redirect_stderr(stderr):
                code = cli.main(
                    [
                        "update",
                        "--user",
                        "hdlopesrocha",
                        "--from",
                        "2026-01-01",
                        "--to",
                        "2026-01-03",
                        "--config",
                        str(CONFIG_PATH),
                        "--out-dir",
                        str(out_dir),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("commits API down", stderr.getvalue())
            self.assertFalse(out_dir.exists())

    def test_update_date_validation(self):
        stderr = io.StringIO()
        with mock.patch.dict(os.environ, {"CONTRIBUTIONS_TOKEN": "dummy-token"}), contextlib.redirect_stderr(stderr):
            code = cli.main(
                [
                    "update",
                    "--user",
                    "hdlopesrocha",
                    "--from",
                    "2026-12-31",
                    "--to",
                    "2026-01-01",
                    "--config",
                    str(CONFIG_PATH),
                    "--out-dir",
                    "unused",
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("--from must not be after --to", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
