import copy
import json
import tempfile
import unittest
from pathlib import Path

from heatmap.config import ConfigError, load_config, parse_config

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "heatmap.json"


def raw_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


class ConfigTests(unittest.TestCase):
    def test_default_config_loads(self):
        config = load_config(CONFIG_PATH)
        self.assertEqual(config.levels, 5)
        self.assertEqual(config.step, 14)
        self.assertEqual(len(config.theme("light").ramp), 4)
        self.assertEqual(len(config.theme("dark").ramp), 4)
        self.assertEqual(config.theme("light").level_colors()[0], "#ebedf0")

    def test_config_to_dict_round_trips(self):
        config = load_config(CONFIG_PATH)
        self.assertEqual(parse_config(config.to_dict()), config)

    def test_levels_and_ramp_must_agree(self):
        raw = raw_config()
        raw["levels"] = 7
        with self.assertRaises(ConfigError):
            parse_config(raw)

    def test_custom_levels_and_colors(self):
        raw = raw_config()
        raw["levels"] = 4
        raw["themes"]["light"]["ramp"] = ["#aaaaaa", "#bbbbbb", "#cccccc"]
        raw["themes"]["dark"]["ramp"] = ["#111111", "#222222", "#333333"]
        config = parse_config(raw)
        self.assertEqual(config.levels, 4)
        self.assertEqual(config.theme("light").ramp, ("#aaaaaa", "#bbbbbb", "#cccccc"))

    def test_invalid_config_values(self):
        cases = []
        raw = raw_config()
        raw["levels"] = 1
        cases.append(raw)
        raw = raw_config()
        raw["levels"] = 13
        cases.append(raw)
        raw = raw_config()
        raw["cell_size"] = 3
        cases.append(raw)
        raw = raw_config()
        raw["cell_gap"] = 0
        cases.append(raw)
        raw = raw_config()
        raw["corner_radius"] = 99
        cases.append(raw)
        raw = raw_config()
        raw["themes"]["light"]["ramp"][0] = "red"
        cases.append(raw)
        raw = raw_config()
        del raw["themes"]["dark"]
        cases.append(raw)
        raw = raw_config()
        raw["unknown"] = True
        cases.append(raw)
        raw = raw_config()
        del raw["levels"]
        cases.append(raw)
        for case in cases:
            with self.subTest(case=case.keys()):
                with self.assertRaises(ConfigError):
                    parse_config(case)

    def test_load_config_errors(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            missing = Path(temp_dir) / "missing.json"
            with self.assertRaises(ConfigError):
                load_config(missing)
            invalid = Path(temp_dir) / "invalid.json"
            invalid.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(invalid)


if __name__ == "__main__":
    unittest.main()
