import copy
import datetime as dt
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from heatmap.calendar import build_layout
from heatmap.config import load_config, parse_config
from heatmap.normalize import count_to_level
from heatmap.svg import LEFT_PADDING, TOP_PADDING, render_svg
from tests.helpers import make_data, sample_counts

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "heatmap.json"
SVG_NS = "http://www.w3.org/2000/svg"
NS = {"svg": SVG_NS}


def tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


class SvgTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(CONFIG_PATH)
        self.data = make_data(
            [0, 1, 2, 5, 20, 1000], start=dt.date(2026, 1, 1)
        )
        self.svg = render_svg(self.data, self.config)
        self.root = ET.fromstring(self.svg)

    def test_root_svg_is_accessible_and_self_contained(self):
        self.assertEqual(self.root.tag, tag("svg"))
        self.assertEqual(self.root.get("role"), "img")
        self.assertIn("aria-labelledby", self.root.attrib)
        self.assertIn("aria-describedby", self.root.attrib)
        self.assertIn("viewBox", self.root.attrib)
        self.assertGreater(int(self.root.get("width")), 0)
        self.assertGreater(int(self.root.get("height")), 0)
        self.assertTrue(self.root.find("svg:title", NS).text.startswith("Logarithmic GitHub"))
        desc = self.root.find("svg:desc", NS).text
        self.assertIn("log(1 + c) / log(1 + c_max)", desc)
        self.assertIn("Total contributions: 1028", desc)
        style = self.root.find("svg:style", NS).text
        self.assertIn("prefers-color-scheme: dark", style)
        self.assertIn(self.config.theme("light").background, style)
        self.assertIn(self.config.theme("dark").background, style)
        self.assertNotIn("<script", self.svg)
        self.assertNotIn("href=", self.svg)

    def test_cells_match_days_layout_and_log_levels(self):
        layout = build_layout(self.data.days)
        placed = {item.day.date: item for item in layout.placed_days}
        cells = [
            rect
            for rect in self.root.findall(".//svg:rect", NS)
            if "cell" in (rect.get("class") or "").split()
        ]
        self.assertEqual(len(cells), len(self.data.days))
        max_count = self.data.max_count
        light_colors = self.config.theme("light").level_colors()
        for rect in cells:
            date_value = dt.date.fromisoformat(rect.get("data-date"))
            item = placed[date_value]
            expected_x = LEFT_PADDING + item.column * self.config.step
            expected_y = TOP_PADDING + item.row * self.config.step
            self.assertEqual(int(rect.get("x")), expected_x)
            self.assertEqual(int(rect.get("y")), expected_y)
            level = count_to_level(item.day.count, max_count, self.config.levels)
            self.assertEqual(rect.get("data-count"), str(item.day.count))
            self.assertEqual(rect.get("data-level"), str(level))
            self.assertEqual(rect.get("fill"), light_colors[level])
            self.assertEqual(rect.get("class"), f"cell l{level}")
            title = rect.find("svg:title", NS).text
            plural = "" if item.day.count == 1 else "s"
            self.assertEqual(
                title, f"{date_value.isoformat()}: {item.day.count} contribution{plural}"
            )

    def test_sunday_is_top_row_and_weeks_increase_x(self):
        cells = {
            rect.get("data-date"): rect
            for rect in self.root.findall(".//svg:rect", NS)
            if "cell" in (rect.get("class") or "").split()
        }
        # 2026-01-04 is a Sunday in the next column.
        sunday = cells["2026-01-04"]
        thursday = cells["2026-01-01"]
        saturday = cells["2026-01-03"]
        self.assertEqual(int(sunday.get("y")), TOP_PADDING)
        self.assertEqual(int(thursday.get("y")), TOP_PADDING + 4 * self.config.step)
        self.assertEqual(int(saturday.get("y")), TOP_PADDING + 6 * self.config.step)
        self.assertEqual(
            int(sunday.get("x")) - int(thursday.get("x")), self.config.step
        )
        self.assertEqual(int(thursday.get("x")), int(saturday.get("x")))

    def test_zero_day_is_distinct_and_peak_reaches_strongest_level(self):
        cells = {
            rect.get("data-date"): rect
            for rect in self.root.findall(".//svg:rect", NS)
            if "cell" in (rect.get("class") or "").split()
        }
        zero = cells["2026-01-01"]
        low = cells["2026-01-02"]
        peak = cells["2026-01-06"]
        self.assertEqual(zero.get("class"), "cell l0")
        self.assertGreaterEqual(int(low.get("data-level")), 1)
        self.assertEqual(peak.get("class"), "cell l4")
        self.assertNotEqual(zero.get("fill"), low.get("fill"))

    def test_legend_month_and_weekday_labels(self):
        legend = self.root.find(".//svg:g[@id='legend']", NS)
        boxes = [
            rect
            for rect in legend.findall("svg:rect", NS)
            if "legend-box" in (rect.get("class") or "")
        ]
        self.assertEqual(len(boxes), self.config.levels)
        self.assertEqual(
            [box.get("class") for box in boxes],
            [f"legend-box l{i}" for i in range(self.config.levels)],
        )
        legend_text = " ".join(
            text.text for text in legend.findall("svg:text", NS)
        )
        self.assertIn("Less", legend_text)
        self.assertIn("log scale", legend_text)
        month_labels = [
            text.text
            for text in self.root.findall(
                ".//svg:g[@id='month-labels']/svg:text", NS
            )
        ]
        self.assertEqual(month_labels[0], "Jan")
        weekday_labels = [
            text.text
            for text in self.root.findall(
                ".//svg:g[@id='weekday-labels']/svg:text", NS
            )
        ]
        self.assertEqual(weekday_labels, ["Mon", "Wed", "Fri"])

    def test_render_is_deterministic(self):
        self.assertEqual(
            self.svg, render_svg(self.data, self.config)
        )
        # Re-parsed data with the same input yields identical bytes.
        data2 = make_data(
            [0, 1, 2, 5, 20, 1000], start=dt.date(2026, 1, 1)
        )
        self.assertEqual(self.svg, render_svg(data2, self.config))

    def test_all_zero_dataset(self):
        data = make_data([0] * 60, start=dt.date(2026, 1, 1))
        svg = render_svg(data, self.config)
        root = ET.fromstring(svg)
        cells = [
            rect
            for rect in root.findall(".//svg:rect", NS)
            if "cell" in (rect.get("class") or "").split()
        ]
        self.assertEqual(len(cells), 60)
        self.assertTrue(all(rect.get("class") == "cell l0" for rect in cells))
        self.assertEqual(int(cells[0].get("data-level")), 0)
        desc = root.find("svg:desc", NS).text
        self.assertIn("All days have zero contributions", desc)

    def test_custom_levels_and_colors(self):
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        raw["levels"] = 7
        raw["themes"]["light"]["ramp"] = [
            "#a1a1a1",
            "#a2a2a2",
            "#a3a3a3",
            "#a4a4a4",
            "#a5a5a5",
            "#a6a6a6",
        ]
        raw["themes"]["dark"]["ramp"] = [
            "#b1b1b1",
            "#b2b2b2",
            "#b3b3b3",
            "#b4b4b4",
            "#b5b5b5",
            "#b6b6b6",
        ]
        config = parse_config(raw)
        svg = render_svg(self.data, config)
        root = ET.fromstring(svg)
        legend = root.find(".//svg:g[@id='legend']", NS)
        boxes = [
            rect
            for rect in legend.findall("svg:rect", NS)
            if "legend-box" in (rect.get("class") or "")
        ]
        self.assertEqual(len(boxes), 7)
        peak = [
            rect
            for rect in root.findall(".//svg:rect", NS)
            if rect.get("data-date") == "2026-01-06"
        ][0]
        self.assertEqual(peak.get("class"), "cell l6")
        self.assertEqual(peak.get("fill"), "#a6a6a6")
        style = root.find("svg:style", NS).text
        self.assertIn(".l6", style)
        self.assertIn("#b6b6b6", style)

    def test_full_year_svg_is_compact(self):
        data = make_data(sample_counts(365), start=dt.date(2026, 1, 1))
        svg = render_svg(data, self.config)
        self.assertLess(len(svg.encode("utf-8")), 120_000)
        ET.fromstring(svg)


if __name__ == "__main__":
    unittest.main()
