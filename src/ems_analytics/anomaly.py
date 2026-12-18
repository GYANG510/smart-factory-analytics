"""日历对账与同类日滚动筛查，工况例外仅影响时段是否可判。"""

import csv
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time
from io import StringIO
from pathlib import Path

import numpy as np

from .calendar import KR_HOLIDAYS_2018, WD_CN
from .io import SLOT, SLOTS_PER_DAY, EnergyData

STOP_DAY_KWH = 500
FULL_DAY_KWH = 1500
WINDOW_DAYS = {"生产": 14, "停产": 35}
MIN_REF_DAYS = 3
Z_THRESHOLD = 4.0
MIN_DEV_KWH = 10.0
MIN_EVENT_SLOTS = 2
DAY_FIELDS = ["日期", "星期", "日电量kWh", "实际状态", "日历预期", "问题类型", "复核结论"]
EVENT_FIELDS = ["日期", "星期", "当日状态", "开始", "结束", "时段数", "实际电量kWh",
                "基准电量kWh", "偏差kWh", "最大z", "类型"]


@dataclass(frozen=True)
class DailyReview:
    days: list[date]
    values: np.ndarray
    daily: np.ndarray
    mode: np.ndarray
    issues: list[dict]

    @property
    def power_kw(self):
        return self.values * 4


@dataclass(frozen=True)
class Review:
    daily: DailyReview
    base: np.ndarray
    scale: np.ndarray
    flag: np.ndarray
    events: list[dict]
    metrics: dict
    comparison: dict | None


def expected_mode(day):
    if day in KR_HOLIDAYS_2018 or day.weekday() == 6:
        return "停产"
    return "不确定" if day.weekday() == 5 else "生产"


def classify_days(values: np.ndarray):
    # 缺测不补零。仅在已知电量足以确认正常生产时保留缺测日的筛查资格。
    totals = values.sum(axis=1)
    mode = np.select(
        [np.nansum(values, axis=1) >= FULL_DAY_KWH, totals < STOP_DAY_KWH, totals < FULL_DAY_KWH],
        ["生产", "停产", "部分生产"], default="数据不足",
    )
    return totals, mode


def review_days(data: EnergyData) -> DailyReview:
    days, values = data.day_matrix()
    daily, mode = classify_days(values)
    issues = []
    for day, amount, actual in zip(days, daily, mode):
        if not np.isfinite(amount):
            continue
        expected = expected_mode(day)
        holiday = KR_HOLIDAYS_2018.get(day)
        judge = "待核实：未匹配到公休日，需确认停机原因（检修/缺单/故障）"
        if expected == "生产" and actual == "停产":
            issue = "工作日停产"
            if (day.month, day.day) == (5, 1):
                judge = "基本解释：韩国劳动节（非法定公休日，但多数企业放假）"
            elif (day.month, day.day) == (12, 31):
                judge = "待核实：疑为年末停产"
        elif expected == "生产" and actual == "部分生产":
            issue = "工作日生产时间不足"
        elif expected == "停产" and actual != "停产":
            issue = "周日/公休日有生产"
            judge = "待核实：是否为计划加班" + (f"（当日为{holiday}）" if holiday else "")
        elif expected == "停产" and holiday and day.weekday() < 5:
            issue = "公休日停产（符合预期）"
            judge = f"已解释：{holiday}"
        else:
            continue
        issues.append({
            "日期": day.isoformat(), "星期": WD_CN[day.weekday()], "日电量kWh": round(float(amount), 1),
            "实际状态": actual, "日历预期": expected, "问题类型": issue, "复核结论": judge,
        })
    return DailyReview(days, values, daily, mode, issues)


def rolling_reference(values: np.ndarray, mode: np.ndarray):
    """按同类日、相同时段计算中位数与 MAD，不含当天。每列单独核实样本数。"""
    base = np.full(values.shape, np.nan)
    scale = np.full(values.shape, np.nan)
    for i, state in enumerate(mode):
        if state not in WINDOW_DAYS:
            continue
        radius = WINDOW_DAYS[state]
        indices = range(max(0, i - radius), min(len(mode), i + radius + 1))
        ref = [j for j in indices if j != i and mode[j] == state]
        if len(ref) < MIN_REF_DAYS:
            continue
        samples = values[ref]
        valid = np.isfinite(samples).sum(axis=0) >= MIN_REF_DAYS
        if not valid.any():
            continue
        samples = samples[:, valid]
        med = np.nanmedian(samples, axis=0)
        mad = np.nanmedian(np.abs(samples - med), axis=0)
        base[i, valid] = med
        scale[i, valid] = np.maximum(np.maximum(1.4826 * mad, 0.10 * med), 2.0)
    return base, scale


def exception_mask(path: Path | bytes, days: list[date]) -> np.ndarray:
    """按时段起点匹配 [start_time, end_time)，重叠区间取并集，允许跨日。"""
    mask = np.zeros(len(days) * SLOTS_PER_DAY, dtype=bool)
    origin = datetime.combine(days[0], time.min)

    def index(stamp):
        # 向上取整到第一个不早于 stamp 的时段起点，裁剪至观测范围。
        return min(mask.size, max(0, -((origin - stamp) // SLOT)))

    # 上传内容直接在内存中读，路径和字节流走完全相同的表头、时间与区间校验。
    stream = (StringIO(path.decode("utf-8-sig"), newline="") if isinstance(path, bytes)
              else open(path, encoding="utf-8-sig", newline=""))
    with stream:
        rows = csv.DictReader((line for line in stream if not line.lstrip().startswith("#")), strict=True)
        fields = ["start_time", "end_time", "category", "note"]
        if sorted(rows.fieldnames or []) != sorted(fields):
            raise ValueError("例外表须有四列 start_time,end_time,category,note")
        number = 0
        for number, row in enumerate(rows, 1):
            if None in row or None in row.values() or not row["category"].strip():
                raise ValueError(f"例外表第 {number} 条字段不完整")
            try:
                start, end = (datetime.strptime(row[key].strip(), "%Y-%m-%d %H:%M") for key in fields[:2])
            except ValueError as exc:
                raise ValueError(f"例外表第 {number} 条时间须为 YYYY-MM-DD HH:MM") from exc
            if end <= start:
                raise ValueError(f"例外表第 {number} 条结束时间须晚于开始时间")
            mask[index(start):index(end)] = True
        if not number:
            raise ValueError("例外表至少需要一条工况记录")
    return mask.reshape(len(days), SLOTS_PER_DAY)


def screen_slots(values, base, scale, z_thresh=Z_THRESHOLD, min_dev=MIN_DEV_KWH, excluded=None):
    """返回超限标志、原始 z 分数和可判时段，均与日矩阵同形。"""
    dev = values - base
    with np.errstate(invalid="ignore", divide="ignore"):
        z = dev / scale
    # (a) 缺测值保持 NaN，对应标志为 False，合并时自动断开连续计数。
    eligible = np.isfinite(z) & np.isfinite(dev)
    # (c) 工况例外仅排除筛查资格，不改原始电量、运行分类、滚动基准或相邻时段。
    if excluded is not None:
        eligible &= ~excluded
    # (b) 两个阈值都要严格超过，先比较原值，任一压线都中断计数。
    flag = eligible & (np.abs(z) > z_thresh) & (np.abs(dev) > min_dev)
    return flag, z, eligible


def slot_label(slot):
    return f"{slot // 4 % 24:02d}:{slot % 4 * 15:02d}"


def merge_events(daily: DailyReview, base, flag, z, min_slots=MIN_EVENT_SLOTS) -> list[dict]:
    """逐日划分连续真值区间，再按最小段数过滤。午夜结束显示为 00:00。"""
    if min_slots < 1:
        raise ValueError("最少连续段数必须为正整数")
    events = []
    for i, day in enumerate(daily.days):
        edges = np.flatnonzero(np.diff(flag[i], prepend=False, append=False))
        for start, end in edges.reshape(-1, 2):
            if end - start < min_slots:
                continue
            seg = slice(start, end)
            actual, expected = daily.values[i, seg], base[i, seg]
            dev = float((actual - expected).sum())
            scores = z[i, seg]
            events.append({
                "日期": day.isoformat(), "星期": WD_CN[day.weekday()], "当日状态": daily.mode[i] + "日",
                "开始": slot_label(start), "结束": slot_label(end), "时段数": int(end - start),
                "实际电量kWh": round(float(actual.sum()), 1), "基准电量kWh": round(float(expected.sum()), 1),
                "偏差kWh": round(dev, 1), "最大z": round(float(scores[np.argmax(np.abs(scores))]), 1),
                "类型": "偏高" if dev > 0 else "偏低",
            })
    return sorted(events, key=lambda e: -abs(e["偏差kWh"]))


def compare_events(before, after, covered, newly_excluded):
    """直接汇总事件 CSV 中的一位小数，读者可按行复算。差值均为补录后减补录前。"""
    def summary(events):
        high = [e["偏差kWh"] for e in events if e["类型"] == "偏高"]
        low = [e["偏差kWh"] for e in events if e["类型"] == "偏低"]
        return {
            "interval_events": len(events), "events_high": len(high), "events_low": len(low),
            "high_deviation_kWh": round(sum(high), 1), "low_deviation_kWh": round(sum(low), 1),
            "net_deviation_kWh": round(sum(high) + sum(low), 1),
            "absolute_deviation_kWh": round(sum(high) - sum(low), 1),
        }

    first, last = summary(before), summary(after)
    return {
        "covered_intervals": int(covered), "excluded_judged_intervals": int(newly_excluded),
        "before": first, "after": last,
        "delta": {key: round(last[key] - first[key], 1) for key in first},
    }


def _summarize(daily, events, flag, eligible):
    mode, totals = daily.mode, daily.daily
    sat = np.array([day.weekday() == 5 for day in daily.days])
    holiday = np.array([day in KR_HOLIDAYS_2018 and day.weekday() < 5 for day in daily.days])
    stopped = mode == "停产"
    production = (mode == "生产") & np.isfinite(totals)
    idle = float(np.median(totals[stopped])) if stopped.any() else None
    high = [e for e in events if e["类型"] == "偏高"]
    excess = sum(e["偏差kWh"] for e in high)
    starts = [int(e["开始"][:2]) for e in events]
    counts = {k: int((mode == k).sum()) for k in ("生产", "部分生产", "停产")}
    if (mode == "数据不足").any():
        counts["数据不足"] = int((mode == "数据不足").sum())
    return {
        "day_mode": counts,
        "saturday_production": f"{(sat & np.isin(mode, ['生产', '部分生产'])).sum()}/{sat.sum()}",
        "stop_day_median_kWh": round(idle, 1) if idle is not None else None,
        "stop_day_mean_kW": round(idle / 24, 1) if idle is not None else None,
        "stop_days_energy_MWh": round(float(totals[stopped].sum()) / 1000, 1),
        "production_day_median_kWh": round(float(np.median(totals[production])), 1) if production.any() else None,
        "anomaly": {
            "day_issue_counts": dict(Counter(e["问题类型"] for e in daily.issues)),
            "weekday_holidays": int(holiday.sum()),
            "weekday_holidays_stopped": int((holiday & stopped).sum()),
            "flagged_intervals": int(flag.sum()), "judged_intervals": int(eligible.sum()),
            "interval_events": len(events), "events_high": len(high), "events_low": len(events) - len(high),
            "events_on_stop_days": sum(e["当日状态"] == "停产日" for e in events),
            "events_by_period": {
                "夜间0-8点": sum(h < 8 for h in starts),
                "白班8-18点": sum(8 <= h < 18 for h in starts),
                "晚间18-24点": sum(h >= 18 for h in starts),
            },
            # 保持原报告口径，按绝对偏差排序后取前十条的有符号偏差。
            "top10_dev_share": round(sum(e["偏差kWh"] for e in events[:10]) / excess, 3) if excess else 0.0,
            "event_dev_MWh_high": round(excess / 1000, 1),
        },
    }


def event_curve(result: Review, event: dict, threshold: float):
    """与 E8 共用的当日实际、基准、稳健波动上下界（kW）及选中区间。"""
    day = (date.fromisoformat(event["日期"]) - result.daily.days[0]).days
    base, margin = result.base[day], threshold * result.scale[day]
    h, m = map(int, event["开始"].split(":"))
    start = h * 4 + m // 15
    return (result.daily.values[day] * 4, base * 4, (base - margin).clip(0) * 4,
            (base + margin) * 4, slice(start, start + event["时段数"]))


def review(data: EnergyData, *, z_thresh=Z_THRESHOLD, min_dev=MIN_DEV_KWH,
           min_slots=MIN_EVENT_SLOTS, exceptions_csv: Path | bytes | None = None) -> Review:
    daily = review_days(data)
    base, scale = rolling_reference(daily.values, daily.mode)
    flag, z, eligible = screen_slots(daily.values, base, scale, z_thresh, min_dev)
    events = merge_events(daily, base, flag, z, min_slots)
    comparison = None
    if exceptions_csv is not None:
        mask = exception_mask(exceptions_csv, daily.days)
        before = events
        newly_excluded = (mask & eligible).sum()
        flag, z, eligible = screen_slots(daily.values, base, scale, z_thresh, min_dev, mask)
        events = merge_events(daily, base, flag, z, min_slots)
        comparison = compare_events(before, events, mask.sum(), newly_excluded)
    metrics = _summarize(daily, events, flag, eligible)
    return Review(daily, base, scale, flag, events, metrics, comparison)
