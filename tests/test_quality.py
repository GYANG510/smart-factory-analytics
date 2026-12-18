"""UCI 列格式、缺测、时间戳和指标口径。"""

import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import numpy as np

from ems_analytics.io import LABELS, NUMERIC, interval_start, read_uci
from ems_analytics.metrics import build_profile, tou_period
from ems_analytics.quality import check_quality, power_factor


def sample_csv(rows):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sample.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["date", "NSM", *NUMERIC, *LABELS])
            writer.writerows(rows)
        return read_uci(path)


class TestQuality(unittest.TestCase):
    def test_midnight_is_last_quarter_of_label_day(self):
        self.assertEqual(interval_start(datetime(2018, 12, 31)), datetime(2018, 12, 31, 23, 45))
        self.assertEqual(interval_start(datetime(2018, 1, 2, 0, 15)), datetime(2018, 1, 2))
        with self.assertRaises(ValueError):
            interval_start(datetime(2018, 1, 1, 0, 4))

    def test_power_factor(self):
        actual = power_factor([3, 4, 0, 0, np.nan], [4, 3, 1, 0, 2])
        np.testing.assert_allclose(actual, [0.6, 0.8, 0.0, np.nan, np.nan], equal_nan=True)

    def test_missing_blank_nan_and_gap(self):
        rows = [[f"01/01/2018 {label}", nsm, value, 4, 0, 0, 60, "Light_Load", "Weekday", "Monday"]
                for label, nsm, value in [("01:00", 3600, "NaN"), ("00:15", 900, 3), ("00:30", 1800, "")]]
        data = sample_csv(rows)
        days, grid = data.day_matrix()
        self.assertEqual(len(days), 1)
        self.assertEqual(grid[0, 0], 3)
        self.assertTrue(np.isnan(grid[0, 1:4]).all())
        checks = check_quality(data)
        self.assertIn("缺口 1 处", checks[3]["结果"])
        self.assertIn("缺失 2 条", checks[4]["结果"])

    def test_quality_results_respond_to_source_values(self):
        data = sample_csv([["01/01/2018 00:15", 0, 3, 4, 0, 0, 90, "Light_Load", "Holiday", "Tuesday"]])
        checks = check_quality(data)
        self.assertEqual(len(checks), 9)
        self.assertIn("不一致 1", checks[1]["结果"])
        self.assertEqual(data.starts[0], datetime(2018, 1, 1))
        self.assertIn("30.000", checks[5]["结果"])
        self.assertIn("需核对", checks[5]["结论"])
        self.assertIn("无正值", checks[6]["结果"])
        self.assertIn("不一致 1", checks[7]["结果"])
        self.assertIn("0 个", checks[8]["结果"])

    def test_tou_boundaries_and_custom_tariff(self):
        hours = [0, 7, 8, 11, 13, 19, 22, 23]
        self.assertEqual([tou_period(h) for h in hours], list("谷谷峰平峰平谷谷"))
        data = sample_csv([["01/01/2018 08:15", 29700, 10000, 7500, 0, 0, 80,
                            "Maximum_Load", "Weekday", "Monday"]])
        result = build_profile(data, 0.81, {"峰": 2, "平": 1, "谷": 0.5}).metrics
        self.assertEqual(result["shift_scenarios"]["10%"], 0.15)
        self.assertEqual(result["monthly_pf"][0], 0.8)
        self.assertIsNone(result["monthly_pf"][1])
        self.assertEqual(result["months_pf_below_std"], 1)
        self.assertEqual(result["tou_total_cost_wan"], 2.0)
