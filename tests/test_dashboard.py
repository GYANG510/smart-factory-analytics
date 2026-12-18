"""无浏览器的数据契约测试，仅依赖核心包。"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from ems_analytics import anomaly, cli, dashboard_data as dd, metrics

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / dd.SAMPLE
BASELINE = ROOT / "data/processed"
HEADER = b"start_time,end_time,category,note\n"


class TestDashboardData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.checks = dd.read_source(ROOT / dd.DEFAULT_INPUT)
        cls.base = dd.analyze(cls.data)
        cls.demo = dd.analyze(cls.data, exceptions=SAMPLE)
        cls.expected = json.loads((BASELINE / "metrics.json").read_text(encoding="utf-8"))

    def test_default_kpis_and_entire_cli_summary(self):
        self.assertEqual(len(self.checks), 9)
        self.assertEqual(self.base.totals, self.expected)
        expected = {k: self.expected[k] for k in ("total_MWh", "peak_kW", "peak_time", "load_factor",
                                                  "annual_pf", "months_pf_below_std")}
        expected["interval_events"] = self.expected["anomaly"]["interval_events"]
        self.assertEqual(self.base.kpis, expected)
        self.assertEqual(self.base.savings_wan, self.expected["shift_scenarios"]["10%"])

    def test_demo_matches_fresh_cli_comparison(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            cli.main(["analyze", "--input", str(ROOT / dd.DEFAULT_INPUT), "--out-dir", tmp,
                      "--exceptions-csv", str(SAMPLE), "--no-charts"])
            expected = json.loads((Path(tmp) / "exception_review_comparison.json").read_text(encoding="utf-8"))
            self.assertEqual(self.demo.review.comparison, expected)
            self.assertEqual(dd.work_orders(self.demo.review), (Path(tmp) / "anomaly_events.csv").read_bytes())
        self.assertEqual(self.demo.kpis["interval_events"], 159)
        self.assertEqual(expected["delta"]["high_deviation_kWh"], -7893.5)
        self.assertEqual(self.base.profile.total_kwh, self.demo.profile.total_kwh)
        self.assertEqual(round(self.demo.profile.total_kwh, 2), 959636.71)
        self.assertEqual(self.base.profile.metrics, self.demo.profile.metrics)
        self.assertEqual(self.base.review.daily.issues, self.demo.review.daily.issues)
        np.testing.assert_array_equal(self.base.review.base, self.demo.review.base)

    def test_work_orders_match_cli_including_bom_and_empty_header(self):
        content = dd.work_orders(self.base.review)
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(content, (BASELINE / "anomaly_events.csv").read_bytes())
        empty = dd.work_orders(dd.analyze(self.data, z_thresh=1000).review)
        self.assertEqual(empty.decode("utf-8-sig").splitlines(), [",".join(anomaly.EVENT_FIELDS)])

    def test_csv_bytes_use_same_parser_as_cli(self):
        payload = dd.upload_bytes(b"\xef\xbb\xbf" + SAMPLE.read_bytes(), "排班.CSV")
        upload = dd.analyze(self.data, exceptions=payload)
        self.assertEqual(upload.review.events, self.demo.review.events)
        self.assertEqual(upload.review.comparison, self.demo.review.comparison)
        no_overlap = dd.analyze(self.data, exceptions=HEADER + b"2020-01-01 00:00,2020-01-01 01:00,job,\n")
        self.assertEqual(no_overlap.review.comparison["covered_intervals"], 0)
        self.assertEqual(no_overlap.totals, self.base.totals)

    def test_invalid_upload_rejected_before_export(self):
        for payload in [b"", b"wrong,header\n", HEADER, b"\xff\xfe", b"x\x00",
                        HEADER + b"2018-01-01 01:00,2018-01-01 00:00,job,\n",
                        HEADER + b"2018-01-01 00:00,2018-01-01 01:00,,notes\n",
                        HEADER + b"not-a-time,2018-01-01 01:00,job,notes\n",
                        HEADER + b'2018-01-01 00:00,2018-01-01 01:00,job,"open',
                        HEADER + b"2018-01-01 00:00,2018-01-01 01:00,job,notes,extra\n"]:
            with self.subTest(content=payload), self.assertRaises(dd.InvalidUpload):
                dd.analyze(self.data, exceptions=dd.upload_bytes(payload, "test.csv"))
        with self.assertRaises(dd.InvalidUpload):
            dd.upload_bytes(b"x" * (dd.MAX_UPLOAD + 1), "large.csv")
        with self.assertRaises(dd.InvalidUpload):
            dd.upload_bytes(b"abc", "test.exe")

    def test_event_day_is_96_points_and_selected_segment_only(self):
        for event in self.base.review.events:
            actual, reference, low, high, selected = anomaly.event_curve(self.base.review, event, 4.0)
            self.assertEqual(actual.shape, (96,))
            self.assertEqual(actual[selected].size, event["时段数"])
            self.assertEqual(dd.SLOT_LABELS[selected.start], event["开始"])
            self.assertEqual(dd.SLOT_LABELS[selected.stop % 96], event["结束"])
            self.assertTrue(np.all(low[selected] <= reference[selected]))
            self.assertTrue(np.all(reference[selected] <= high[selected]))
            self.assertAlmostEqual(float(actual[selected].sum() / 4), event["实际电量kWh"], delta=0.051)

    def test_dynamic_pricing_uses_unrounded_heavy_load(self):
        prices = {"峰": 1.15, "平": 0.65, "谷": 0.25}
        result = dd.analyze(self.data, shift_percent=17, prices=prices)
        self.assertEqual(result.profile.metrics, metrics.build_profile(self.data, 0.90, prices).metrics)
        heavy = metrics.peak_heavy_kwh(self.data, result.profile.periods)
        self.assertEqual(result.savings_wan, metrics.shift_savings(heavy, prices, 0.17))
        self.assertEqual(dd.analyze(self.data, shift_percent=0).savings_wan, 0)
        self.assertEqual(self.base.review.events, result.review.events)

    def test_pf_and_issue_filters(self):
        result = dd.analyze(self.data, pf_std=0.95)
        self.assertEqual(result.kpis["months_pf_below_std"], 12)
        self.assertTrue(all(row["诊断"] == "低于参考线" for row in dd.monthly_diagnosis(result.profile)))
        self.assertEqual(len(dd.filter_days(result.review, [])), 41)
        selected = ["工作日停产", "工作日生产时间不足"]
        rows = dd.filter_days(result.review, selected)
        self.assertEqual(len(rows), 7)
        self.assertEqual({row["问题类型"] for row in rows}, set(selected))

    def test_source_restricted_to_raw_csv(self):
        self.assertEqual(dd.source_path(ROOT, dd.DEFAULT_INPUT), ROOT / dd.DEFAULT_INPUT)
        for path in ["../private.csv", "data/raw/../processed/anomaly_events.csv", "data/raw/download_data.py",
                     "data/examples/sample_exceptions.csv", "//invalid/share/one.csv"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                dd.source_path(ROOT, path)
        with self.assertRaises(FileNotFoundError):
            dd.source_path(ROOT, "data/raw/missing-test.csv")
