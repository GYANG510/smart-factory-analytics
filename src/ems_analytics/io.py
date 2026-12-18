"""UCI 851 的时段起点、数值列与稳定的 CSV / JSON 输出格式。"""

import csv
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

import numpy as np

from .calendar import WD_CN

SLOT = timedelta(minutes=15)
SLOTS_PER_DAY = 96
NUMERIC = (
    "Usage_kWh", "Lagging_Current_Reactive.Power_kVarh",
    "Leading_Current_Reactive_Power_kVarh", "CO2(tCO2)", "Lagging_Current_Power_Factor",
)
LABELS = ("Load_Type", "WeekStatus", "Day_of_week")


@dataclass(frozen=True)
class EnergyData:
    starts: list[datetime]
    kwh: np.ndarray
    kvarh_lag: np.ndarray
    kvarh_lead: np.ndarray
    co2: np.ndarray
    pf_lag: np.ndarray
    load_type: np.ndarray
    week_status: np.ndarray
    dow_label: np.ndarray
    nsm_bad: int
    midnights: int

    def day_matrix(self):
        """每一列固定对应一个时刻。整行缺报、整天缺报也保留 NaN。"""
        first = self.starts[0].date()
        count = (self.starts[-1].date() - first).days + 1
        days = [first + timedelta(days=i) for i in range(count)]
        values = np.full((count, SLOTS_PER_DAY), np.nan)
        for start, energy in zip(self.starts, self.kwh):
            values[(start.date() - first).days, start.hour * 4 + start.minute // 15] = energy
        return days, values


def interval_start(label: datetime) -> datetime:
    """00:00 沿用上一时段所属日期，表示该日 24:00 结束。"""
    if label.minute % 15 or label.second or label.microsecond:
        raise ValueError(f"未对齐到 15 分钟边界的时间戳 {label}")
    if label.hour == 0 and label.minute == 0:
        label += timedelta(days=1)
    return label - SLOT


def read_uci(path: Path) -> EnergyData:
    records = []
    nsm_bad = midnights = 0
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = {"date", "NSM", *NUMERIC, *LABELS} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"缺少 UCI 列 {sorted(missing)}")
        for line, row in enumerate(reader, 2):
            try:
                label = datetime.strptime(row["date"], "%d/%m/%Y %H:%M")
                seconds = label.hour * 3600 + label.minute * 60
                # 日期归属由时间字符串决定。NSM 错误单独记录，不得移动读数。
                nsm_bad += int(row["NSM"]) != seconds
                midnights += seconds == 0
                numbers = [float((row[k] or "").strip() or "nan") for k in NUMERIC]
                if any(np.isinf(numbers)):
                    raise ValueError("数值列含无穷大")
                records.append((interval_start(label), numbers, [row[k] or "" for k in LABELS]))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"UCI 文件第 {line} 行无效，{exc}") from exc
    if not records:
        raise ValueError("UCI 文件没有数据行")
    records.sort(key=lambda rec: rec[0])
    times, numbers, labels = zip(*records)
    if times[0].year != times[-1].year:
        raise ValueError("请按自然年分别分析数据")
    kwh, lag, lead, co2, pf = np.array(numbers).T
    load_type, status, dow = np.array(labels).T
    return EnergyData(list(times), kwh, lag, lead, co2, pf / 100,
                      load_type, status, dow, nsm_bad, midnights)


def ensure_unique(data: EnergyData) -> None:
    if len(set(data.starts)) != len(data.starts):
        raise ValueError("存在重复的时段起点，请核实重复读数后再汇总")


def csv_bytes(records: list[dict], fields) -> bytes:
    """供 CLI 和浏览器下载共用，空清单也保留表头。"""
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(records)
    return stream.getvalue().encode("utf-8-sig")


def write_csv(path: Path, records: list[dict], fields) -> None:
    path.write_bytes(csv_bytes(records, fields))


def write_clean(path: Path, data: EnergyData, periods: np.ndarray) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["interval_start", "kWh", "kW", "kVarh_lag", "kVarh_lead",
                         "pf_lag", "co2_t", "load_type", "weekday", "tou_period"])
        for i, start in enumerate(data.starts):
            values = [data.kwh[i], round(data.kwh[i] * 4, 2), data.kvarh_lag[i],
                      data.kvarh_lead[i], round(data.pf_lag[i], 4), data.co2[i]]
            writer.writerow([start.strftime("%Y-%m-%d %H:%M"),
                             *("" if np.isnan(x) else x for x in values),
                             data.load_type[i], WD_CN[start.weekday()], periods[i]])


def write_json(path: Path, values: dict) -> None:
    # 与原始 Windows 基线保持相同的 CRLF，跨平台零字节差异。
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(values, stream, ensure_ascii=False, indent=2, allow_nan=False)
