"""逐项核对时间、电量、物理关系、碳字段和日历标签。"""

import numpy as np

from .calendar import KR_HOLIDAYS_2018
from .io import EnergyData

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def power_factor(active, reactive):
    """同一时间范围的有功与滞后无功电量复算 PF，零视在电量无定义。"""
    apparent = np.hypot(active, reactive)
    return np.divide(active, apparent, out=np.full_like(apparent, np.nan), where=apparent > 0)


def check_quality(data: EnergyData) -> list[dict]:
    checks = []

    def add(name, result, verdict):
        checks.append({"检查项": name, "结果": result, "结论": verdict})

    times = data.starts
    n = len(times)
    add("记录条数", f"{n} 条（全年 365 天 × 96 个时段 = 35040）",
        "完整" if n == 35040 else "不完整")
    add("NSM（午夜起秒数）与时间字符串一致性", f"不一致 {data.nsm_bad} 条",
        "一致" if not data.nsm_bad else "存在不一致")
    add("00:00 时间戳的日期归属",
        f"{data.midnights} 条 00:00 记录沿用当日日期，实为次日 00:00（时段结束时刻）",
        "已校正：统一按“时段起始时刻”重建时间轴")
    diffs = np.diff(np.array(times, dtype="datetime64[m]")).astype(int)
    dup, gaps = (diffs == 0).sum(), (diffs > 15).sum()
    add("时间轴连续性（校正后）",
        f"重复 {dup} 处，缺口 {gaps} 处；范围 {times[0]:%Y-%m-%d %H:%M} 至 {times[-1]:%Y-%m-%d %H:%M}",
        "连续完整" if not (dup or gaps) else "需处理")

    kwh = data.kwh
    missing = np.isnan([kwh, data.kvarh_lag, data.kvarh_lead, data.co2, data.pf_lag]).any(axis=0)
    missing |= (data.load_type == "") | (data.week_status == "") | (data.dow_label == "")
    negatives = (kwh < 0).sum()
    add("缺失值 / 负值", f"缺失 {missing.sum()} 条；负值 {negatives} 条；电量为 0 的记录 {(kwh == 0).sum()} 条",
        "需处理" if missing.any() or negatives else "可用")

    pf = power_factor(kwh, data.kvarh_lag)
    valid = (kwh > 0) & np.isfinite(pf) & np.isfinite(data.pf_lag)
    error = np.max(np.abs(pf[valid] - data.pf_lag[valid])) if valid.any() else None
    add("功率因数字段复算（由有功、滞后无功电量计算）",
        f"最大偏差 {error * 100:.3f} 个百分点" if error is not None else "无有效值",
        "字段间逻辑一致，数据可信" if error is not None and error <= 0.00005 else "需核对功率因数")

    levels = np.unique(data.co2[np.isfinite(data.co2)])
    positive = levels[levels > 0]
    resolution = np.min(np.diff(levels)) if len(levels) > 1 else None
    add("CO2 字段分辨率",
        f"仅 {len(levels)} 个取值，最小非零值 {positive.min():.2f} t" if positive.size else "无正值",
        "精度为 0.01 t，只适合汇总统计，不适合单时段分析"
        if resolution is not None and np.isclose(resolution, 0.01) else "需核对字段分辨率")

    dow_mis = sum(WEEKDAYS[t.weekday()] != label for t, label in zip(times, data.dow_label))
    add("星期字段与时段起始日期一致性", f"不一致 {dow_mis} 条",
        "一致（说明星期字段按时段起始日期标注，与校正后的时间轴吻合）" if not dow_mis else "以实际日期为准")
    unmarked = {t.date() for t, status in zip(times, data.week_status)
                if t.date() in KR_HOLIDAYS_2018 and t.weekday() < 5 and status == "Weekday"}
    add("WeekStatus 是否区分节假日", f"{len(unmarked)} 个法定公休日落在工作日且被标记为 Weekday",
        "原字段未考虑节假日，分析中单独标注" if unmarked else "未发现工作日公休日被标为 Weekday")
    return checks
