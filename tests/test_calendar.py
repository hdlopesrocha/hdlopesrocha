import datetime as dt
import unittest

from heatmap.calendar import (
    MIN_MONTH_LABEL_GAP,
    WEEKDAY_LABELS,
    build_layout,
    github_weekday,
    week_start,
)
from tests.helpers import make_data, sample_counts


class CalendarLayoutTests(unittest.TestCase):
    def test_weekday_and_week_start(self):
        # 2026-01-01 is a Thursday.
        thursday = dt.date(2026, 1, 1)
        self.assertEqual(github_weekday(thursday), 4)
        self.assertEqual(week_start(thursday), dt.date(2025, 12, 28))
        sunday = dt.date(2026, 1, 4)
        self.assertEqual(github_weekday(sunday), 0)
        self.assertEqual(week_start(sunday), sunday)
        saturday = dt.date(2026, 1, 3)
        self.assertEqual(github_weekday(saturday), 6)
        self.assertEqual(week_start(saturday), dt.date(2025, 12, 28))

    def test_date_positioning_across_weeks_and_month_boundary(self):
        data = make_data([0, 1, 2, 3, 4, 5, 6, 7, 8, 9], start=dt.date(2026, 1, 1))
        layout = build_layout(data.days)
        # 2026-01-01 (Thu) .. 2026-01-10 (Sat) spans Sunday 2025-12-28 to
        # Saturday 2026-01-10 = 2 calendar columns.
        self.assertEqual(layout.week_count, 2)
        positions = {item.day.date: (item.column, item.row) for item in layout.placed_days}
        self.assertEqual(positions[dt.date(2026, 1, 1)], (0, 4))
        self.assertEqual(positions[dt.date(2026, 1, 2)], (0, 5))
        self.assertEqual(positions[dt.date(2026, 1, 3)], (0, 6))
        self.assertEqual(positions[dt.date(2026, 1, 4)], (1, 0))
        self.assertEqual(positions[dt.date(2026, 1, 5)], (1, 1))
        self.assertEqual(positions[dt.date(2026, 1, 10)], (1, 6))
        # Days in the same week share a column and advance by weekday row.
        for item in layout.placed_days:
            self.assertEqual(item.row, github_weekday(item.day.date))

    def test_month_labels_full_year(self):
        data = make_data(sample_counts(365), start=dt.date(2026, 1, 1))
        layout = build_layout(data.days)
        labels = layout.month_labels
        self.assertEqual(labels[0].column, 0)
        self.assertEqual(labels[0].text, "Jan")
        texts = [label.text for label in labels]
        self.assertEqual(
            texts,
            ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        )
        for previous, current in zip(labels, labels[1:]):
            self.assertGreaterEqual(
                current.column - previous.column, MIN_MONTH_LABEL_GAP
            )
            self.assertLess(previous.column, current.column)

    def test_month_labels_year_boundary_and_short_range(self):
        data = make_data([1] * 45, start=dt.date(2025, 12, 20))
        layout = build_layout(data.days)
        labels = layout.month_labels
        self.assertGreaterEqual(len(labels), 2)
        self.assertEqual(labels[0].text, "Dec")
        self.assertEqual(labels[0].column, 0)
        self.assertEqual(labels[1].text, "Jan")
        self.assertGreaterEqual(labels[1].column, MIN_MONTH_LABEL_GAP)

    def test_weekday_label_rows(self):
        self.assertEqual(WEEKDAY_LABELS, ((1, "Mon"), (3, "Wed"), (5, "Fri")))

    def test_layout_rejects_empty_days(self):
        with self.assertRaises(ValueError):
            build_layout([])

    def test_week_count_for_full_year(self):
        data = make_data(sample_counts(365), start=dt.date(2026, 1, 1))
        layout = build_layout(data.days)
        self.assertGreaterEqual(layout.week_count, 52)
        self.assertLessEqual(layout.week_count, 54)
        self.assertEqual(len(layout.placed_days), 365)


if __name__ == "__main__":
    unittest.main()
