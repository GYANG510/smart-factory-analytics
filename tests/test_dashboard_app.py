"""可选依赖环境中的 Streamlit 无头交互测试。"""

import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

from ems_analytics import dashboard_data as dd, io

ROOT = Path(__file__).resolve().parents[1]
HAS_APP = all(importlib.util.find_spec(name) for name in ("streamlit", "plotly"))


@unittest.skipUnless(HAS_APP, "请安装 .[app,test] 以运行看板冒烟测试")
class TestDashboardApp(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest

        self.app = AppTest.from_file(ROOT / "app/dashboard.py", default_timeout=30).run()
        self.assertFalse(self.app.exception)

    def rerun(self):
        self.app.run()
        self.assertFalse(self.app.exception)

    def test_default_render_and_cached_source(self):
        a = self.app
        self.assertEqual([tab.label for tab in a.tabs], ["总览与数据核验", "负荷画像与分时电价模拟",
                                                       "功率因数诊断", "异常用电复核工作台"])
        self.assertFalse(a.error)
        self.assertEqual([m.value for m in a.metric[:6]], ["959.6", "628.7 kW", "17.4%", "0.903", "7 个月", "166 起"])
        self.assertEqual(a.metric[1].delta, "2018-11-22 09:30")
        self.assertEqual(len(a.get("plotly_chart")), 7)
        self.assertEqual(len(a.selectbox[0].options), 166)
        self.assertEqual(len(a.table[0].value), 9)
        with patch.object(io, "read_uci", side_effect=AssertionError("调参重复读盘")):
            a.slider(key="shift").set_value(0)
            a.slider(key="price_峰").set_value(1.25)
            self.rerun()
        self.assertEqual(a.metric[8].value, "0.00")
        self.assertNotEqual(a.metric[6].value, "82.85")

    def test_demo_and_event_selection(self):
        a = self.app
        a.checkbox(key="demo").check()
        self.rerun()
        self.assertEqual(a.metric[5].value, "159 起")
        self.assertEqual([m.value for m in a.metric[-3:]], ["166 → 159", "30,548.5 → 22,655.0", "959,636.71"])
        self.assertEqual(len(a.selectbox[0].options), 159)
        a.selectbox[0].select_index(158)
        a.multiselect(key="issues").set_value(["工作日停产"])
        self.rerun()
        self.assertEqual(a.selectbox[0].value, 158)
        self.assertEqual(len(a.dataframe[-1].value), 5)
        self.assertEqual(len(a.download_button), 1)

    def test_thresholds_and_no_events(self):
        a = self.app
        a.button(key="pf_0.95").click()
        self.rerun()
        self.assertEqual(a.slider(key="pf").value, 0.95)
        self.assertEqual(a.metric[4].value, "12 个月")
        a.number_input(key="z").set_value(1000.0)
        a.number_input(key="dev").set_value(11.0)
        a.number_input(key="slots").set_value(3)
        self.rerun()
        self.assertEqual(a.metric[5].value, "0 起")
        self.assertFalse(a.selectbox)
        self.assertTrue(a.info)

    def test_upload_invalid_and_valid(self):
        a = self.app
        a.file_uploader[0].set_value(("bad.csv", b"bad,header\n", "text/csv"))
        self.rerun()
        self.assertTrue(any("四列" in e.value for e in a.error))
        self.assertFalse(a.download_button)
        a.file_uploader[0].set_value(("demo.csv", (ROOT / dd.SAMPLE).read_bytes(), "text/csv"))
        self.rerun()
        self.assertFalse(a.error)
        self.assertEqual(a.metric[5].value, "159 起")

    def test_missing_file_guidance(self):
        self.app.text_input(key="source").set_value("data/raw/missing-test.csv")
        self.rerun()
        self.assertTrue(self.app.warning)
        self.assertIn("python data/raw/download_data.py", self.app.code[0].value)
        self.assertFalse(self.app.download_button)
