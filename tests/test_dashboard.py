import datetime as dt
import json
import re
import unittest
from pathlib import Path

from heatmap.config import load_config
from heatmap.dashboard import _json_for_script, render_dashboard
from heatmap.model import HourlyCommitBucket
from tests.helpers import make_data, sample_counts

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "heatmap.json"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(CONFIG_PATH)
        self.data = make_data(sample_counts(120), start=__import__("datetime").date(2026, 1, 1))
        self.html = render_dashboard(self.data, self.config)

    def test_payload_matches_data_and_config(self):
        match = re.search(
            r'<script id="heatmap-payload" type="application/json">(.*?)</script>',
            self.html,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        payload = json.loads(match.group(1))
        self.assertEqual(payload["data"], self.data.to_dict())
        self.assertEqual(payload["config"], self.config.to_dict())

    def test_dashboard_features_and_self_containment(self):
        self.assertIn("Math.log1p", self.html)
        self.assertIn('data-scale="log"', self.html)
        self.assertIn('data-scale="linear"', self.html)
        self.assertNotIn('id="range-control"', self.html)
        self.assertNotIn("data-range=", self.html)
        self.assertNotIn("overflow-x: auto", self.html)
        self.assertIn('data-theme="dark"', self.html)
        self.assertIn("prefers-color-scheme: dark", self.html)
        self.assertIn("contributionCalendar", self.html)
        self.assertIn('id="hourly-range-control"', self.html)
        self.assertIn('id="hourly-grid"', self.html)
        self.assertIn('id="hourly-legend"', self.html)
        self.assertIn('data-hourly-range="1"', self.html)
        self.assertIn('data-hourly-range="365"', self.html)
        self.assertIn("renderHourly", self.html)
        self.assertIn("hourly_commits", self.html)
        self.assertIn("24 UTC hours per day", self.html)
        self.assertNotRegex(self.html, r'(?:src|href)\s*=\s*["\']https?://')
        for index in range(self.config.levels):
            self.assertIn(
                f".cell.hm-l{index}, .legend-box.hm-l{index} "
                f"{{ background: var(--hm-l{index}); }}",
                self.html,
            )

    def test_hourly_payload_is_embedded(self):
        bucket = HourlyCommitBucket(
            hour=dt.datetime(2026, 1, 2, 9, tzinfo=dt.timezone.utc), count=3
        )
        data = make_data([0, 1, 2], hourly_commits=(bucket,))
        html = render_dashboard(data, self.config)
        match = re.search(
            r'<script id="heatmap-payload" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        payload = json.loads(match.group(1))
        self.assertEqual(
            payload["data"]["hourly_commits"],
            [{"hour": "2026-01-02T09:00:00Z", "count": 3}],
        )

    def test_deterministic_output(self):
        self.assertEqual(self.html, render_dashboard(self.data, self.config))

    def test_json_script_escaping(self):
        dangerous = {"value": "</script><script>alert(1)</script>&\u2028"}
        encoded = _json_for_script(dangerous)
        self.assertNotIn("<", encoded)
        self.assertNotIn(">", encoded)
        self.assertNotIn("&", encoded)
        self.assertEqual(json.loads(encoded), dangerous)


if __name__ == "__main__":
    unittest.main()
