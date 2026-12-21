import datetime as dt
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from heatmap.config import load_config, parse_config
from heatmap.hourly_svg import (
    LEFT_PADDING,
    SVG_WIDTH,
    render_hourly_svg,
)
from heatmap.model import HourlyCommitBucket
from heatmap.normalize import count_to_level
from tests.helpers import make_data, sample_counts

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "heatmap.json"
SVG_NS = "http://www.w3.org/2000/svg"
NS = {"svg": SVG_NS}


def tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


class HourlySvgTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(CONFIG_PATH)
        start = dt.date(2026, 1, 1)
        counts = sample_counts(365)
        # Include a peak hour in the last 90 days (Nov 16, 2026) and a few
        # other buckets so all levels are exercised.
        buckets = [
            HourlyCommitBucket(
                hour=dt.datetime(2026, 11, 16, 1, tzinfo=dt.timezone.utc),
                count=8,
            ),
            HourlyCommitBucket(
                hour=dt.datetime(2026, 11, 16, 2, tzinfo=dt.timezone.utc),
                count=4,
            ),
            HourlyCommitBucket(
                hour=dt.datetime(2026, 11, 16, 3, tzinfo=dt.timezone.utc),
                count=1,
            ),
            # Outside the 90-day window and must not affect c_max.
            HourlyCommitBucket(
                hour=dt.datetime(2026, 1, 2, 5, tzinfo=dt.timezone.utc),
                count=999,
            ),
        ]
        self.data = make_data(counts, start=start, hourly_commits=buckets)
        self.svg = render_hourly_svg(self.data, self.config, days=90)
        self.root = ET.fromstring(self.svg)

    def test_root_svg_metadata_and_style(self):
        self.assertEqual(self.root.tag, tag("svg"))
        self.assertEqual(self.root.get("width"), str(SVG_WIDTH))
        self.assertEqual(self.root.get("role"), "img")
        self.assertIn("aria-labelledby", self.root.attrib)
        self.assertIn("aria-describedby", self.root.attrib)
        title = self.root.find("svg:title", NS).text
        self.assertIn("Hourly GitHub commit heatmap", title)
        self.assertIn("last 90 days", title)
        desc = self.root.find("svg:desc", NS).text
        self.assertIn("log(1 + c) / log(1 + c_max)", desc)
        self.assertIn("Total commits: 13", desc)
        self.assertIn("2026-10-03", desc)
        self.assertIn("2026-12-31", desc)
        self.assertIn("commit timestamps only", desc)
        style = self.root.find("svg:style", NS).text
        self.assertIn("prefers-color-scheme: dark", style)
        self.assertIn(self.config.theme("light").background, style)
        self.assertIn(self.config.theme("dark").background, style)
        self.assertNotIn("<script", self.svg)

    def test_90_days_of_cells_24_per_column(self):
        cells = [
            rect
            for rect in self.root.findall(".//svg:rect", NS)
            if "cell" in (rect.get("class") or "").split()
        ]
        self.assertEqual(len(cells), 90 * 24)
        dates = sorted({cell.get("data-date") for cell in cells})
        self.assertEqual(len(dates), 90)
        self.assertEqual(dates[0], "2026-10-03")
        self.assertEqual(dates[-1], "2026-12-31")
        for date_value in dates:
            hours = sorted(
                int(cell.get("data-hour"))
                for cell in cells
                if cell.get("data-date") == date_value
            )
            self.assertEqual(hours, list(range(24)))

    def test_cell_levels_positioning_and_titles(self):
        cells = {
            (cell.get("data-date"), int(cell.get("data-hour"))): cell
            for cell in self.root.findall(".//svg:rect", NS)
            if "cell" in (cell.get("class") or "").split()
        }
        peak = cells[("2026-11-16", 1)]
        self.assertEqual(peak.get("data-count"), "8")
        self.assertEqual(peak.get("data-level"), "4")
        self.assertEqual(peak.get("class"), "cell l4")
        self.assertEqual(
            peak.find("svg:title", NS).text,
            "2026-11-16 01:00 UTC: 8 commits",
        )
        low = cells[("2026-11-16", 3)]
        self.assertEqual(low.get("data-count"), "1")
        self.assertGreaterEqual(int(low.get("data-level")), 1)
        zero = cells[("2026-11-16", 4)]
        self.assertEqual(zero.get("class"), "cell l0")
        self.assertEqual(zero.find("svg:title", NS).text, "2026-11-16 04:00 UTC: 0 commits")
        # The out-of-window 999-commit bucket must not alter this window's max.
        self.assertEqual(peak.get("data-level"), "4")

        # Ensure cells stretch evenly to fit within the configured width.
        xs = sorted(float(cell.get("x")) for cell in cells.values())
        widths = {cell.get("width") for cell in cells.values()}
        self.assertEqual(len(widths), 1)
        width = float(next(iter(widths)))
        max_right = max(
            float(cell.get("x")) + float(cell.get("width"))
            for cell in cells.values()
        )
        self.assertLessEqual(max_right, SVG_WIDTH)
        self.assertAlmostEqual(xs[0], LEFT_PADDING, places=3)
        self.assertGreater(width, 0)
        self.assertEqual(len(xs), 90 * 24)
        for date_value in ("2026-10-03", "2026-12-31"):
            for hour in (0, 23):
                cell = cells[(date_value, hour)]
                self.assertTrue(cell.get("y"))
        # Row hour 0 is above row hour 23; day columns advance in x.
        self.assertLess(
            float(cells[("2026-11-16", 0)].get("y")),
            float(cells[("2026-11-16", 12)].get("y")),
        )
        self.assertLess(
            float(cells[("2026-11-15", 1)].get("x")),
            float(cells[("2026-11-16", 1)].get("x")),
        )
        # Verify sample non-peak mapping matches normalization.
        self.assertEqual(
            int(low.get("data-level")),
            count_to_level(1, 8, self.config.levels),
        )

    def test_labels_and_legend(self):
        hour_labels = [
            text.text
            for text in self.root.findall(
                ".//svg:g[@id='hour-labels']/svg:text", NS
            )
        ]
        self.assertEqual(hour_labels, ["00:00", "06:00", "12:00", "18:00"])
        day_labels = [
            text.text
            for text in self.root.findall(
                ".//svg:g[@id='day-labels']/svg:text", NS
            )
        ]
        self.assertEqual(day_labels, ["Oct", "Nov", "Dec"])
        legend = self.root.find(".//svg:g[@id='legend']", NS)
        boxes = [
            rect
            for rect in legend.findall("svg:rect", NS)
            if "legend-box" in (rect.get("class") or "")
        ]
        self.assertEqual(len(boxes), self.config.levels)
        legend_text = " ".join(text.text for text in legend.findall("svg:text", NS))
        self.assertIn("Less", legend_text)
        self.assertIn("log scale", legend_text)

    def test_deterministic_rendering(self):
        self.assertEqual(self.svg, render_hourly_svg(self.data, self.config, days=90))
        # Reordered input buckets produce identical output.
        reordered = make_data(
            sample_counts(365),
            start=dt.date(2026, 1, 1),
            hourly_commits=tuple(reversed(self.data.hourly_commits)),
        )
        self.assertEqual(self.svg, render_hourly_svg(reordered, self.config, days=90))

    def test_all_zero_hourly_data(self):
        data = make_data(sample_counts(120), start=dt.date(2026, 1, 1))
        svg = render_hourly_svg(data, self.config, days=90)
        root = ET.fromstring(svg)
        cells = [
            rect
            for rect in root.findall(".//svg:rect", NS)
            if "cell" in (rect.get("class") or "").split()
        ]
        self.assertEqual(len(cells), 90 * 24)
        self.assertTrue(all(cell.get("class") == "cell l0" for cell in cells))
        desc = root.find("svg:desc", NS).text
        self.assertIn("All hours have zero commits", desc)

    def test_custom_levels_and_colors_and_invalid_days(self):
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        raw["levels"] = 4
        raw["themes"]["light"]["ramp"] = ["#a1a1a1", "#a2a2a2", "#a3a3a3"]
        raw["themes"]["dark"]["ramp"] = ["#b1b1b1", "#b2b2b2", "#b3b3b3"]
        config = parse_config(raw)
        svg = render_hourly_svg(self.data, config, days=90)
        root = ET.fromstring(svg)
        peak = [
            rect
            for rect in root.findall(".//svg:rect", NS)
            if rect.get("data-date") == "2026-11-16"
            and rect.get("data-hour") == "1"
        ][0]
        self.assertEqual(peak.get("class"), "cell l3")
        self.assertEqual(peak.get("fill"), "#a3a3a3")
        style = root.find("svg:style", NS).text
        self.assertIn("#b3b3b3", style)
        for invalid in (0, -1, True):
            with self.assertRaises(ValueError):
                render_hourly_svg(self.data, config, days=invalid)


if __name__ == "__main__":
    unittest.main()
