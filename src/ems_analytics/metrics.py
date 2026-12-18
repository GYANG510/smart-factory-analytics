"""按有效读数计算用能画像、月度功率因数与假设分时情景。"""

from dataclasses import dataclass

import numpy as np

from .io import EnergyData
from .quality import power_factor

LOAD_NAMES = {"Light_Load": "轻载", "Medium_Load": "中载", "Maximum_Load": "重载"}
TOU_HOURS = {"峰": [(8, 11), (13, 19)], "平": [(11, 13), (19, 22)], "谷": [(22, 24), (0, 8)]}
DEFAULT_PRICES = {"峰": 1.00, "平": 0.65, "谷": 0.30}
PF_STANDARD = 0.90


@dataclass(frozen=True)
class Profile:
    metrics: dict
    periods: np.ndarray
    monthly_mwh: np.ndarray
    monthly_pf: np.ndarray
    monthly_peak: np.ndarray
    total_kwh: float
    below_standard: np.ndarray


def daily_quantiles(values, mode, state):
    """同类日 96 点负荷的四分位数，单位 kW。"""
    selected = values[mode == state]
    if not selected.size:
        return None
    result = np.full((3, values.shape[1]), np.nan)
    valid = np.isfinite(selected).any(axis=0)
    if valid.any():
        result[:, valid] = np.nanpercentile(selected[:, valid] * 4, [25, 50, 75], axis=0)
    return result


def tou_period(hour: int) -> str:
    for name, spans in TOU_HOURS.items():
        if any(start <= hour < end for start, end in spans):
            return name
    raise ValueError(f"无效小时 {hour}")


def peak_heavy_kwh(data: EnergyData, periods: np.ndarray):
    return np.nansum(data.kwh[(periods == "峰") & (data.load_type == "Maximum_Load")])


def shift_savings(heavy_kwh, prices: dict, rate: float):
    """按未舍入的峰段重载电量计算年电费差额（万元），rate 为转移比例。"""
    return round(heavy_kwh * rate * (prices["峰"] - prices["谷"]) / 1e4, 2)


def tariff_scenarios(data: EnergyData, prices: dict, periods: np.ndarray) -> dict:
    total = np.nansum(data.kwh)
    breakdown = {}
    for name in TOU_HOURS:
        amount = np.nansum(data.kwh[periods == name])
        breakdown[name] = {
            "MWh": round(amount / 1000, 1),
            "share": round(amount / total, 3),
            "cost_wan": round(amount * prices[name] / 1e4, 2),
        }
    # 沿用基线的账单口径，先将各时段费用舍入至 0.01 万元再合计。
    cost = sum(item["cost_wan"] for item in breakdown.values())
    heavy = peak_heavy_kwh(data, periods)
    return {
        "tou": breakdown,
        "tou_total_cost_wan": round(cost, 2),
        "tou_avg_price": round(cost * 1e4 / total, 3),
        "peak_heavy_MWh": round(heavy / 1000, 1),
        "shift_scenarios": {
            f"{int(rate * 100)}%": shift_savings(heavy, prices, rate)
            for rate in (0.05, 0.10, 0.20)
        },
    }


def _rounded(value, digits):
    return round(value, digits) if np.isfinite(value) else None


def _aggregate_pf(data, mask):
    paired = mask & np.isfinite(data.kwh) & np.isfinite(data.kvarh_lag)
    return float(power_factor(data.kwh[paired].sum(), data.kvarh_lag[paired].sum()))


def _excess(data, mask, target):
    """在相同读数集合上估算无功削减量，单位 Mvarh。"""
    paired = mask & np.isfinite(data.kwh) & np.isfinite(data.kvarh_lag)
    if not paired.any():
        return None
    allowed = data.kwh[paired].sum() * np.tan(np.arccos(target))
    return round(max(0.0, data.kvarh_lag[paired].sum() - allowed) / 1000, 1)


def build_profile(data: EnergyData, pf_std: float, prices: dict) -> Profile:
    kwh = data.kwh
    valid = np.isfinite(kwh)
    total = kwh[valid].sum()
    if not valid.any() or total <= 0:
        raise ValueError("无法计算用能占比，请提供总电量为正的有效读数")
    kw = kwh * 4  # 每段为 1/4 小时，得到时段平均功率。
    peak = int(np.nanargmax(kw))
    hours = np.array([t.hour for t in data.starts])
    nights = (hours >= 22) | (hours < 6)
    weekends = np.array([t.weekday() >= 5 for t in data.starts])
    carbon = data.co2[np.isfinite(data.co2)]
    co2 = carbon.sum() if carbon.size else np.nan
    metrics = {
        "total_MWh": round(total / 1000, 1),
        "mean_kW": round(kw[valid].mean(), 1),
        "peak_kW": round(kw[peak], 1),
        "peak_time": data.starts[peak].strftime("%Y-%m-%d %H:%M"),
        "load_factor": round(kw[valid].mean() / kw[peak], 3),
        "base_load_kW_p5": round(np.percentile(kw[valid], 5), 1),
        "median_kW": round(np.median(kw[valid]), 1),
        "weekend_energy_share": round(kwh[valid & weekends].sum() / total, 3),
        "weekend_time_share": round(weekends[valid].mean(), 3),
        "night_energy_share": round(kwh[valid & nights].sum() / total, 3),
        "co2_t": _rounded(co2, 1),
        "co2_intensity_t_per_MWh": _rounded(co2 / (total / 1000), 3),
    }
    groups = {key: (data.load_type == key) & valid for key in LOAD_NAMES}
    metrics["load_type"] = {
        key: {
            "time_share": round(mask[valid].mean(), 3),
            "energy_share": round(kwh[mask].sum() / total, 3),
            "mean_kW": round(kw[mask].mean(), 1) if mask.any() else None,
        } for key, mask in groups.items()
    }

    months = np.array([t.month for t in data.starts])
    masks = [valid & (months == m) for m in range(1, 13)]
    monthly_mwh = np.array([kwh[m].sum() / 1000 if m.any() else np.nan for m in masks])
    monthly_pf = np.array([_aggregate_pf(data, m) for m in masks])
    monthly_peak = np.array([kw[m].max() if m.any() else np.nan for m in masks])
    metrics["monthly_MWh"] = [_rounded(x, 1) for x in monthly_mwh]
    metrics["monthly_pf"] = [_rounded(x, 3) for x in monthly_pf]
    metrics["monthly_peak_kW"] = [_rounded(x, 1) for x in monthly_peak]
    metrics["annual_pf"] = _rounded(_aggregate_pf(data, valid), 3)
    below_standard = monthly_pf < pf_std
    metrics["months_pf_below_std"] = int(below_standard.sum())
    metrics["monthly_kvarh_excess"] = [_excess(data, m, pf_std) for m in masks]
    loaded = valid & (data.load_type != "Light_Load")
    reactive = data.kvarh_lag[loaded & np.isfinite(data.kvarh_lag)]
    metrics["mean_kvar_loaded"] = round(float(reactive.mean() * 4), 1) if reactive.size else None
    metrics["mean_kW_loaded"] = round(float(kw[loaded].mean()), 1) if loaded.any() else None
    metrics["pf_by_load_type"] = {key: _rounded(_aggregate_pf(data, m), 3) for key, m in groups.items()}
    for target in (0.90, 0.95):
        metrics[f"kvarh_reduce_to_{int(target * 100)}"] = _excess(data, valid, target)
    lag = data.kvarh_lag[np.isfinite(data.kvarh_lag)]
    metrics["kvarh_lag_total_Mvarh"] = round(lag.sum() / 1000, 1) if lag.size else None
    periods = np.array([tou_period(h) for h in hours])
    metrics.update(tariff_scenarios(data, prices, periods))
    return Profile(metrics, periods, monthly_mwh, monthly_pf, monthly_peak, float(total), below_standard)
