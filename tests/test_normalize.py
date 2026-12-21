import math
import unittest

from heatmap.normalize import (
    classify_counts,
    count_to_level,
    intensity_to_level,
    log_intensity,
)


class LogNormalizationTests(unittest.TestCase):
    def test_formula_matches_definition(self):
        self.assertAlmostEqual(log_intensity(0, 100), 0.0)
        self.assertAlmostEqual(log_intensity(100, 100), 1.0)
        self.assertAlmostEqual(
            log_intensity(3, 100), math.log(4) / math.log(101)
        )
        self.assertAlmostEqual(
            log_intensity(10, 1000), math.log(11) / math.log(1001)
        )

    def test_log_scale_lifts_low_counts_above_linear(self):
        low_log = log_intensity(5, 1000)
        low_linear = 5 / 1000
        self.assertGreater(low_log, low_linear)

    def test_zero_and_all_zero_dataset_are_safe(self):
        self.assertEqual(log_intensity(0, 0), 0.0)
        self.assertEqual(log_intensity(0, 50), 0.0)
        self.assertEqual(count_to_level(0, 0, 5), 0)
        self.assertEqual(classify_counts([0, 0, 0, 0], 5), [0, 0, 0, 0])
        self.assertEqual(classify_counts([], 5), [])

    def test_invalid_normalization_inputs(self):
        with self.assertRaises(ValueError):
            log_intensity(5, 0)
        with self.assertRaises(ValueError):
            log_intensity(11, 10)
        with self.assertRaises(ValueError):
            log_intensity(-1, 10)
        with self.assertRaises(ValueError):
            log_intensity(1, -10)
        with self.assertRaises(TypeError):
            log_intensity(1.5, 10)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            intensity_to_level(0.5, 1)
        with self.assertRaises(ValueError):
            intensity_to_level(float("nan"), 5)

    def test_zero_is_always_level_zero(self):
        for levels in range(2, 13):
            self.assertEqual(count_to_level(0, 12345, levels), 0)
            self.assertEqual(intensity_to_level(0.0, levels), 0)

    def test_any_positive_count_is_distinguishable_from_zero(self):
        max_count = 10**9
        for levels in (2, 5, 7):
            self.assertGreaterEqual(count_to_level(1, max_count, levels), 1)
            self.assertEqual(count_to_level(max_count, max_count, levels), levels - 1)

    def test_very_high_counts(self):
        huge = 10**12
        self.assertAlmostEqual(log_intensity(huge, huge), 1.0)
        self.assertEqual(count_to_level(huge, huge, 5), 4)
        self.assertEqual(count_to_level(1, huge, 5), 1)
        self.assertGreaterEqual(count_to_level(10**6, huge, 5), 1)
        self.assertLessEqual(count_to_level(10**6, huge, 5), 4)

    def test_counts_map_monotonically_to_levels(self):
        max_count = 250
        levels = 7
        previous = -1
        for count in range(0, max_count + 1):
            level = count_to_level(count, max_count, levels)
            self.assertGreaterEqual(level, previous)
            self.assertGreaterEqual(level, 0)
            self.assertLessEqual(level, levels - 1)
            previous = level
        self.assertEqual(count_to_level(max_count, max_count, levels), levels - 1)

    def test_level_boundaries(self):
        self.assertEqual(intensity_to_level(0.0, 5), 0)
        self.assertEqual(intensity_to_level(0.0001, 5), 1)
        self.assertEqual(intensity_to_level(0.25, 5), 1)
        self.assertEqual(intensity_to_level(0.2501, 5), 2)
        self.assertEqual(intensity_to_level(0.5, 5), 2)
        self.assertEqual(intensity_to_level(0.75, 5), 3)
        self.assertEqual(intensity_to_level(0.7501, 5), 4)
        self.assertEqual(intensity_to_level(1.0, 5), 4)
        self.assertEqual(intensity_to_level(1.5, 5), 4)
        self.assertEqual(intensity_to_level(-0.2, 5), 0)

    def test_consistent_mapping(self):
        counts = [0, 1, 2, 5, 20, 100, 1000]
        first = classify_counts(counts, 5)
        second = classify_counts(counts, 5)
        self.assertEqual(first, second)
        self.assertEqual(first[0], 0)
        self.assertEqual(first[-1], 4)
        self.assertEqual(first, [count_to_level(c, 1000, 5) for c in counts])

    def test_two_levels(self):
        self.assertEqual(count_to_level(0, 50, 2), 0)
        self.assertEqual(count_to_level(1, 50, 2), 1)
        self.assertEqual(count_to_level(50, 50, 2), 1)


if __name__ == "__main__":
    unittest.main()
