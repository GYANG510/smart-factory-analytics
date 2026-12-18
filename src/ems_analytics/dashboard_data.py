"""看板的数据接口。不依赖 Streamlit 或 Plotly，可在核心环境独立验证。"""

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import anomaly, io, metrics, quality

DEFAULT_INPUT = "data/raw/Steel_industry_data.csv"
SAMPLE = "data/examples/sample_exceptions.csv"
MAX_UPLOAD = 2 * 1024 * 1024
SLOT_LABELS = [anomaly.slot_label(i) for i in range(io.SLOTS_PER_DAY)]


class InvalidUpload(ValueError):
    """可直接展示给操作者的例外表错误。"""


@dataclass(frozen=True)
class Dashboard:
    profile: metrics.Profile
    review: anomaly.Review
    savings_wan: float

    @property
    def totals(self):
        return {**self.profile.metrics, **self.review.metrics}

    @property
    def kpis(self):
        totals = self.totals
        return {
            **{k: totals[k] for k in ("total_MWh", "peak_kW", "peak_time", "load_factor",
                                      "annual_pf", "months_pf_below_std")},
            "interval_events": totals["anomaly"]["interval_events"],
        }


def source_path(root: Path, text: str) -> Path:
    """网页只读项目原始数据目录中的 CSV，不接受网络路径、目录穿越或链接跳转。"""
    candidate = Path(text.strip())
    folder = root.resolve() / "data" / "raw"
    path = root.resolve() / candidate
    if (candidate.suffix.lower() != ".csv" or ".." in candidate.parts
            or not path.is_relative_to(folder) or path.resolve() != path):
        raise ValueError("请将 UCI 格式的 CSV 放入 data/raw/，并填写该目录下的文件路径。")
    if not path.is_file():
        raise FileNotFoundError("未找到能耗 CSV")
    return path


def read_source(path: Path):
    data = io.read_uci(path)
    checks = quality.check_quality(data)
    io.ensure_unique(data)
    return data, checks


def upload_bytes(content: bytes, name: str) -> bytes:
    """文件名只用于检查扩展名，绝不拼接为落盘路径。表头和记录由引擎校验。"""
    if not name.lower().endswith(".csv"):
        raise InvalidUpload("请选择 CSV 文件。")
    if len(content) > MAX_UPLOAD:
        raise InvalidUpload("工况表超过 2 MB，请缩小文件后重试。")
    if not content.strip() or b"\x00" in content:
        raise InvalidUpload("工况表为空或含二进制内容，请使用 UTF-8 CSV。")
    return content


def analyze(data: io.EnergyData, *, prices=None, shift_percent=10, pf_std=metrics.PF_STANDARD,
            z_thresh=anomaly.Z_THRESHOLD, min_dev=anomaly.MIN_DEV_KWH,
            min_slots=anomaly.MIN_EVENT_SLOTS, exceptions: Path | bytes | None = None) -> Dashboard:
    """以原始精度计算移峰情景，所有筛查及补录前后统计均取自同一次 review。"""
    if prices is None:
        prices = metrics.DEFAULT_PRICES
    profile = metrics.build_profile(data, pf_std, prices)
    heavy = metrics.peak_heavy_kwh(data, profile.periods)
    savings = metrics.shift_savings(heavy, prices, shift_percent / 100)
    try:
        result = anomaly.review(data, z_thresh=z_thresh, min_dev=min_dev, min_slots=min_slots,
                                exceptions_csv=exceptions)
    except UnicodeDecodeError as exc:
        raise InvalidUpload("无法解码工况表，请另存为 UTF-8 CSV 后重试。") from exc
    except csv.Error as exc:
        raise InvalidUpload("工况表 CSV 格式无效，请检查引号、分隔符和单元格长度。") from exc
    except ValueError as exc:
        if exceptions is None:
            raise
        raise InvalidUpload(str(exc)) from exc
    return Dashboard(profile, result, savings)


def work_orders(review: anomaly.Review) -> bytes:
    """导出当前全部时段事件，保持与 CLI 的 anomaly_events.csv 字节一致。"""
    return io.csv_bytes(review.events, anomaly.EVENT_FIELDS)


def filter_days(review: anomaly.Review, kinds) -> list[dict]:
    return [row for row in review.daily.issues if not kinds or row["问题类型"] in kinds]


def monthly_diagnosis(profile: metrics.Profile) -> list[dict]:
    return [
        {"月份": f"{i + 1} 月", "月功率因数": profile.metrics["monthly_pf"][i],
         "诊断": ("低于参考线" if profile.below_standard[i] else "达到参考线")
         if np.isfinite(value) else "数据不足",
         "需削减滞后无功（Mvarh）": profile.metrics["monthly_kvarh_excess"][i]}
        for i, value in enumerate(profile.monthly_pf)
    ]
