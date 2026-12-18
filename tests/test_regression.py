"""在临时目录运行两个入口，并钉住重构前的原始文件摘要。"""

import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from ems_analytics.io import read_uci

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/Steel_industry_data.csv"
EXPECTED = ROOT / "data/processed"
EXAMPLE = ROOT / "data/examples/sample_exceptions.csv"
HASHES = {
    "metrics.json": "FA15D11CA40659ACB0F77DE7F5386011F921ED41D9697E6DE6E5B53F4233420B",
    "anomaly_days.csv": "19B1E7DEEBDF2C9C7743A1F1EFB0325854AE05DCFA63DAC12DA04FF3E62ABFE9",
    "anomaly_events.csv": "A7260FAD163B83DC69817A785FDB2B186010DA210624658AF999BB3FEA50C12B",
    "data_quality_checks.csv": "C1CE45153AD8F313AB227F96A92960ED5B186EA021FD95315FD345C60EDFBEA3",
    "clean_15min.csv": "FBF1A23389E3BBAD348BA3ED6A6CEB1AD5B3781F05ACAC7AA808AEC1EAF7EEF9",
}


def cli(out, *options, legacy=False, check=True):
    entry = [str(ROOT / "src/energy_analysis.py")] if legacy else ["-m", "ems_analytics", "analyze"]
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1")
    return subprocess.run([sys.executable, *entry, "--input", str(RAW), "--out-dir", str(out), *options],
                          cwd=ROOT, env=env, capture_output=True, encoding="utf-8", check=check)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def total_kwh(clean_csv):
    with clean_csv.open(encoding="utf-8-sig", newline="") as stream:
        return sum(Decimal(row["kWh"]) for row in csv.DictReader(stream))


class TestRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not RAW.exists():
            raise FileNotFoundError("真实数据回归需要先运行 python data/raw/download_data.py")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        cls.default = cls.work / "baseline"
        cls.reviewed = cls.work / "reviewed"
        cli(cls.default, "--no-charts")
        cli(cls.reviewed, "--no-charts", "--exceptions-csv", str(EXAMPLE))

    def test_annual_timeline(self):
        data = read_uci(RAW)
        self.assertEqual(len(data.starts), 35040)
        self.assertEqual((data.midnights, data.nsm_bad), (365, 0))
        self.assertEqual(data.starts[0], datetime(2018, 1, 1))
        self.assertEqual(data.starts[-1], datetime(2018, 12, 31, 23, 45))
        self.assertTrue(all(b - a == timedelta(minutes=15) for a, b in zip(data.starts, data.starts[1:])))

    def test_byte_exact_original_files(self):
        self.assertEqual(set(p.name for p in self.default.iterdir()), set(HASHES))
        for name, digest in HASHES.items():
            with self.subTest(name=name):
                generated = (self.default / name).read_bytes()
                self.assertEqual(hashlib.sha256(generated).hexdigest().upper(), digest)
                if name != "clean_15min.csv":  # 大表本地重建，公开仓库只保留哈希。
                    self.assertEqual(generated, (EXPECTED / name).read_bytes())

    def test_exception_unchanged_energy_and_daily_results(self):
        for name in ["clean_15min.csv", "anomaly_days.csv", "data_quality_checks.csv"]:
            self.assertEqual((self.reviewed / name).read_bytes(), (self.default / name).read_bytes())
        before, after = [read_json(path / "metrics.json") for path in (self.default, self.reviewed)]
        self.assertEqual(before.pop("anomaly")["interval_events"], 166)
        self.assertEqual(after.pop("anomaly")["interval_events"], 159)
        self.assertEqual(before, after)
        self.assertEqual(total_kwh(self.reviewed / "clean_15min.csv"), Decimal("959636.71"))

    def test_exception_counts_and_energy(self):
        comparison = read_json(self.reviewed / "exception_review_comparison.json")
        self.assertEqual(comparison["covered_intervals"], 288)
        self.assertEqual(comparison["excluded_judged_intervals"], 256)
        self.assertEqual(comparison["delta"]["high_deviation_kWh"], -7893.5)
        self.assertEqual(comparison["delta"]["events_low"], 0)
        for folder, key in [(self.default, "before"), (self.reviewed, "after")]:
            with (folder / "anomaly_events.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(comparison[key]["interval_events"], len(rows))
            dev = [Decimal(row["偏差kWh"]) for row in rows]
            self.assertEqual(sum(dev), Decimal(str(comparison[key]["net_deviation_kWh"])))
            self.assertEqual(sum(map(abs, dev)), Decimal(str(comparison[key]["absolute_deviation_kWh"])))
        self.assertFalse(any("2018-01-18" <= row["日期"] <= "2018-01-26" and row["开始"] < "08:00"
                             for row in rows))

    def test_legacy_entry(self):
        out = self.work / "legacy"
        cli(out, "--no-charts", legacy=True)
        self.assertEqual((out / "metrics.json").read_bytes(), (EXPECTED / "metrics.json").read_bytes())

    def test_reject_invalid_thresholds_and_prices(self):
        for option, value in [("--min-slots", "0"), ("--min-dev", "-1"), ("--pf-std", "1.01"),
                              ("--z-thresh", "nan"), ("--tou-flat", "inf")]:
            with self.subTest(option=option):
                result = cli(self.work / "invalid", option, value, check=False)
                self.assertEqual(result.returncode, 2)
                self.assertIn(option, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_custom_cli_and_empty_results(self):
        folder = self.work / "custom"
        cli(folder, "--pf-std", "0.95", "--min-dev", "20", "--min-slots", "4",
            "--z-thresh", "100", "--tou-peak", "0", "--tou-flat", "0", "--tou-valley", "0", "--no-charts")
        metrics = read_json(folder / "metrics.json")
        self.assertEqual(metrics["months_pf_below_std"], 12)
        self.assertEqual(metrics["tou_total_cost_wan"], 0)
        self.assertEqual(metrics["anomaly"]["interval_events"], 0)
        self.assertEqual(len((folder / "anomaly_events.csv").read_text(encoding="utf-8-sig").splitlines()), 1)

    def test_default_charts_200_dpi(self):
        from matplotlib import font_manager
        from PIL import Image
        from ems_analytics.charts import FONTS

        if not set(FONTS).intersection(font.name for font in font_manager.fontManager.ttflist):
            self.skipTest("绘图测试需要中文字体")
        directory = self.work / "images"
        output = self.work / "full"
        result = cli(output, "--fig-dir", str(directory))
        self.assertNotIn("missing from font", result.stderr)
        self.assertEqual((output / "metrics.json").read_bytes(), (EXPECTED / "metrics.json").read_bytes())
        images = sorted(directory.glob("*.png"))
        self.assertEqual([p.name[:2] for p in images], [f"e{i}" for i in range(1, 9)])
        for path in images:
            with Image.open(path) as image:
                self.assertEqual(tuple(round(v) for v in image.info["dpi"]), (200, 200))
                self.assertGreaterEqual(image.width, 1600)
                image.verify()
