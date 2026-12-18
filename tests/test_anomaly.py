"""模拟边界与工况中断，全部使用内存读数或临时 CSV。"""

import tempfile
import unittest
from datetime import date
from pathlib import Path

import numpy as np

from ems_analytics.anomaly import (
    DailyReview, classify_days, exception_mask, expected_mode, merge_events,
    rolling_reference, screen_slots,
)

DAY = date(2018, 1, 18)
HEADER = "start_time,end_time,category,note\n"


def sample_day(values):
    amounts = np.full((1, 96), 20.0)
    amounts[0, :len(values)] = values
    totals, mode = classify_days(amounts)
    return DailyReview([DAY], amounts, totals, mode, [])


def events(daily, *, min_slots=2, mask=None):
    base = np.full_like(daily.values, 20)
    scale = np.full_like(daily.values, 2)
    flagged, z, _ = screen_slots(daily.values, base, scale, excluded=mask)
    return merge_events(daily, base, flagged, z, min_slots)


class TestAnomalies(unittest.TestCase):
    def test_mode_boundaries_and_incomplete_day(self):
        values = np.array([[499.9], [500], [1499.9], [1500], [np.nan]])
        totals, mode = classify_days(values)
        self.assertEqual(list(mode), ["停产", "部分生产", "部分生产", "生产", "数据不足"])
        self.assertTrue(np.isnan(totals[-1]))

    def test_calendar(self):
        self.assertEqual(expected_mode(date(2018, 1, 1)), "停产")
        self.assertEqual(expected_mode(date(2018, 1, 6)), "不确定")
        self.assertEqual(expected_mode(date(2018, 1, 7)), "停产")
        self.assertEqual(expected_mode(DAY), "生产")

    def test_day_excluded_from_own_reference_and_minimum_three_per_slot(self):
        values = np.array([[100, 45], [1, 20], [2, 20], [8, np.nan], [120, 15]], float)
        base, scale = rolling_reference(values, np.array(["生产"] * 4 + ["部分生产"]))
        self.assertEqual(base[0, 0], 2)
        self.assertEqual(scale[0, 0], 2)
        self.assertTrue(np.isnan(base[0, 1]))
        self.assertTrue(np.isnan(base[-1]).all())

    def test_mad_and_relative_floor(self):
        values = np.array([[0, 0], [10, 50], [20, 51], [30, 52]], float)
        base, scale = rolling_reference(values, np.array(["停产"] * 4))
        np.testing.assert_allclose(base[0], [20, 51])
        np.testing.assert_allclose(scale[0], [14.826, 5.1])

    def test_signed_thresholds_are_strict(self):
        # +/-12 对应 |z|=4，+/-10 对应 |dev|=10，均不能触发标志。
        values = np.array([32, 8, 30, 10, 32.00001, 7.99999, np.nan])
        flag, z, eligible = screen_slots(values, 20, np.array([3, 3, 2, 2, 3, 3, 2]))
        self.assertEqual(flag.tolist(), [False, False, False, False, True, True, False])
        self.assertFalse(eligible[-1])
        self.assertTrue(np.isnan(z[-1]))

    def test_missing_breaks_count_real_zero_remains_valid(self):
        self.assertEqual(events(sample_day([40, np.nan, 40])), [])
        self.assertEqual(events(sample_day([0, 0]))[0]["偏差kWh"], -40)
        two = events(sample_day([40, 40, np.nan, 40, 40]))
        self.assertEqual([e["时段数"] for e in two], [2, 2])

    def test_min_slots_and_midnight(self):
        daily = sample_day([40, 40, 20, 40])
        self.assertEqual(len(events(daily)), 1)
        self.assertEqual(len(events(daily, min_slots=1)), 2)
        self.assertEqual(events(daily, min_slots=3), [])
        last = events(sample_day([20] * 94 + [40, 40]))[0]
        self.assertEqual((last["开始"], last["结束"]), ("23:30", "00:00"))

    def test_exception_leaves_only_isolated_slots(self):
        daily = sample_day([40, 40, 40])
        original = daily.values.copy()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.csv"
            path.write_text("# 模拟数据\n" + HEADER + "2018-01-18 00:15,2018-01-18 00:30,检修,模拟\n",
                            encoding="utf-8-sig")
            mask = exception_mask(path, daily.days)
        self.assertEqual(len(events(daily)), 1)
        self.assertEqual(mask.sum(), 1)
        self.assertEqual(events(daily, mask=mask), [])
        self.assertEqual([e["开始"] for e in events(daily, mask=mask, min_slots=1)], ["00:00", "00:30"])
        np.testing.assert_array_equal(daily.values, original)

    def test_cross_midnight_and_overlaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.csv"
            path.write_text(HEADER + "2018-01-18 23:45,2018-01-19 00:30,检修,\n"
                            "2018-01-19 00:00,2018-01-19 00:45,除湿,\n", encoding="utf-8")
            mask = exception_mask(path, [DAY, date(2018, 1, 19)])
        self.assertEqual(np.flatnonzero(mask).tolist(), [95, 96, 97, 98])

    def test_invalid_exception_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.csv"
            for contents in ["bad,header\n", HEADER + "2018-01-18 01:15,2018-01-18 01:15,检修,\n",
                             HEADER + "wrong,2018-01-18 01:00,检修,\n", HEADER + "a,b,c\n"]:
                with self.subTest(contents=contents), self.assertRaises(ValueError):
                    path.write_text(contents, encoding="utf-8")
                    exception_mask(path, [DAY])
