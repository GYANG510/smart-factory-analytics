"""用非交互后端生成八张 200 DPI 图表。图例和来源放在绘图区外。"""

from datetime import date
from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from .anomaly import FULL_DAY_KWH, STOP_DAY_KWH, Review, event_curve
from .metrics import LOAD_NAMES, TOU_HOURS, Profile, daily_quantiles

INK, TEAL, BLUE = "#17394A", "#087969", "#2768A0"
ORANGE, RED, GREY = "#BF6413", "#BE422E", "#809AA7"
MONTHS = [f"{m}月" for m in range(1, 13)]
HOURS = np.arange(96) / 4
FONTS = ("Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC",
         "SimHei", "WenQuanYi Zen Hei", "Microsoft JhengHei", "Arial Unicode MS")


def _figure(title, subtitle, width=10, height=4.8, *, ncols=1, bottom=0.21):
    fig = Figure(figsize=(width, height), facecolor="white")
    FigureCanvasAgg(fig)
    fig.text(0.04, 0.92, title, color=INK, fontsize=14, weight="bold")
    fig.text(0.04, 0.85, subtitle, color="#455E6C", fontsize=9)
    fig.text(0.975, 0.04, "数据来源  UCI · Steel Industry Energy Consumption（2018）",
             fontsize=8, color="#59727F", ha="right")
    axes = fig.subplots(1, ncols, squeeze=False)[0]
    fig.subplots_adjust(left=0.09, right=0.973, bottom=bottom, top=0.77, wspace=0.25)
    for ax in axes:
        ax.grid(axis="y", color="#DFE8EB", lw=0.6)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=6)
    return fig, axes


def _legend(fig, handles):
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.075),
               ncol=len(handles), frameon=False, fontsize=8.5)


def _monthly(profile):
    fig, (left, right) = _figure("E1   月度用电量与最大需量", "每月最大需量取该月最高的 15 分钟平均功率。",
                                  width=12, ncols=2)
    for ax, values, unit, color in (
        (left, profile.monthly_mwh, "月用电量 / MWh", BLUE),
        (right, profile.monthly_peak, "最大需量 / kW", ORANGE),
    ):
        ax.bar(np.arange(12), values, color=color, width=0.65)
        ax.set_xticks(range(12), range(1, 13))
        ax.set_xlabel("月份")
        ax.set_ylabel(unit)
        ax.margins(y=0.16, x=0.025)
        for i, value in enumerate(values):
            if np.isfinite(value):
                ax.annotate(f"{value:.0f}", (i, value), xytext=(0, 4),
                            textcoords="offset points", ha="center", fontsize=8)
    return fig


def _month_axis(ax, days):
    starts = [(i, MONTHS[d.month - 1]) for i, d in enumerate(days) if i == 0 or d.day == 1]
    ax.set_xticks([i for i, _ in starts], [name for _, name in starts])
    ax.set_xlim(-0.5, len(days) - 0.5)


def _heatmap(daily):
    fig, (ax,) = _figure("E2   全年负荷热力图", "每列代表一天，每格代表 15 分钟平均功率。颜色越深，功率越高。",
                         width=11, height=5.1, bottom=0.16)
    cmap = LinearSegmentedColormap.from_list("load", ["#F1F8F5", "#80CCAD", BLUE, "#132552"])
    ax.grid(False)
    im = ax.imshow(daily.power_kw.T, aspect="auto", origin="lower", cmap=cmap,
                   interpolation="nearest", vmin=0, extent=(-0.5, len(daily.days) - 0.5, 0, 24))
    ax.set_yticks(range(0, 25, 4), [f"{h:02d}:00" for h in range(0, 25, 4)])
    _month_axis(ax, daily.days)
    fig.colorbar(im, ax=ax, pad=0.018, aspect=25, fraction=0.045, label="平均功率 / kW")
    return fig


def _profiles(daily):
    fig, (ax,) = _figure("E3   典型日负荷曲线", "实线为中位数，色带覆盖第 25 至 75 百分位数。背景表示假设的峰谷时段。",
                         bottom=0.29)
    handles = []
    for state, color, label in [("生产", BLUE, "正常生产日"), ("停产", ORANGE, "停产日")]:
        quantiles = daily_quantiles(daily.values, daily.mode, state)
        if quantiles is None:
            continue
        q25, median, q75 = quantiles
        handles.extend(ax.plot(HOURS, median, color=color, lw=1.8, label=label))
        ax.fill_between(HOURS, q25, q75, color=color, alpha=0.2)
    for name, color in [("峰", "#FCE6DE"), ("谷", "#E6F0F9")]:
        for a, b in TOU_HOURS[name]:
            ax.axvspan(a, b, color=color, zorder=0)
        handles.append(Patch(color=color, label=f"假设{name}段"))
    ax.set(xticks=range(0, 25, 2), xlim=(0, 24), xlabel="时刻 / h", ylabel="平均功率 / kW")
    _legend(fig, handles)
    return fig


def _loads(stats):
    fig, (ax,) = _figure("E4   负荷状态与电量分布", "分组沿用 UCI 原始负荷标签，括号内为该组平均功率。", bottom=0.23)
    ax.grid(False)
    ax.set_yticks(range(3), list(LOAD_NAMES.values()))
    handles = []
    max_share = 0
    for field, offset, color, label in (("time_share", 0.19, GREY, "时间占比"),
                                        ("energy_share", -0.19, TEAL, "电量占比")):
        shares = np.array([stats[k][field] * 100 for k in LOAD_NAMES])
        ax.barh(np.arange(3) + offset, shares, height=0.34, color=color)
        handles.append(Patch(color=color, label=label))
        for i, (k, share) in enumerate(zip(LOAD_NAMES, shares)):
            mean = stats[k]["mean_kW"]
            extra = f"（均值 {mean:.0f} kW）" if offset < 0 and mean is not None else ""
            ax.text(share + 1, i + offset, f"{share:.1f}%{extra}", va="center", fontsize=9)
        max_share = max(max_share, max(shares))
    ax.set_xlim(0, max(70, max_share * 1.42))
    ax.set_xticks(range(0, min(101, int(max_share + 11)), 10), labels=[
        f"{n}%" for n in range(0, min(101, int(max_share + 11)), 10)])
    _legend(fig, handles)
    return fig


def _pf(values, standard):
    fig, (ax,) = _figure("E5   月度功率因数诊断",
                         f"由月有功与滞后无功电量复算。虚线为参考值 {standard:.3f}，红色月份低于参考值。",
                         bottom=0.17)
    low = min(standard, min(values[np.isfinite(values)], default=standard))
    high = max(standard, max(values[np.isfinite(values)], default=standard))
    ax.set_ylim(max(0, low - 0.08), max(1.0, high + 0.035))
    ax.set_yticks([tick for tick in ax.get_yticks() if ax.get_ylim()[0] <= tick <= 1.0])
    ax.bar(MONTHS, values, color=[RED if v < standard else TEAL for v in values], width=0.61)
    ax.axhline(standard, color=INK, ls="--", lw=1)
    for i, v in enumerate(values):
        if np.isfinite(v):
            anchor = standard if 0 < standard - v < 0.1 * np.ptp(ax.get_ylim()) else v
            ax.annotate(f"{v:.3f}", (i, anchor), xytext=(0, 5), textcoords="offset points",
                        ha="center", fontsize=8.5, bbox=dict(fc="white", ec="none", pad=0.7))
    ax.set_ylabel("月度功率因数")
    return fig


def _tariff(metrics, prices):
    detail = "  /  ".join(f"{name} {rate:.2f}" for name, rate in prices.items())
    cost = metrics["tou_total_cost_wan"]
    fig, (ax,) = _figure("E6   分时电量与电费结构",
                         f"假设电价（元/kWh）  {detail}     ·     合计电费约 {cost:.2f} 万元", bottom=0.24)
    ax.grid(False)
    periods = metrics["tou"]
    handles = []
    for i, (name, color) in enumerate(zip(prices, [RED, GREY, BLUE])):
        item = periods[name]
        shares = [item["share"] * 100, item["cost_wan"] / cost * 100 if cost else 0]
        x = np.arange(2) + (i - 1) * 0.22
        ax.bar(x, shares, color=color, width=0.195)
        for pos, value in zip(x, shares):
            ax.text(pos, value + 2.5, f"{value:.1f}%" if cost or pos < 0.5 else "无电费", ha="center")
        handles.append(Patch(color=color, label=f"{name}段"))
    ax.set_xticks([0, 1], ["电量占比", "电费占比"])
    ax.set(ylim=(0, 115), ylabel="占比 / %")
    _legend(fig, handles)
    return fig


def _daily(daily):
    fig, (ax,) = _figure("E7   日用电量与运行状态", "虚线为日分类阈值 0.5 和 1.5 MWh。红色标记提示需要核对日历与排班。",
                         width=11, bottom=0.24)
    colors = {"生产": BLUE, "部分生产": TEAL, "停产": GREY}
    amounts = daily.daily / 1000
    ax.bar(np.arange(len(amounts)), amounts, color=[colors.get(s, GREY) for s in daily.mode], width=1)
    for point in (STOP_DAY_KWH, FULL_DAY_KWH):
        ax.axhline(point / 1000, color=INK, ls=":", lw=0.9)
    for issue in daily.issues:
        if issue["问题类型"] != "公休日停产（符合预期）":
            i = (date.fromisoformat(issue["日期"]) - daily.days[0]).days
            ax.scatter(i, amounts[i] + 0.25, marker="v", color=RED, s=17, zorder=3)
    handles = [Patch(color=c, label=("正常生产" if k == "生产" else k) + "日") for k, c in colors.items()]
    handles.append(Line2D([], [], marker="v", color=RED, ls="", label="需核对日期"))
    ax.margins(y=0.13)
    _month_axis(ax, daily.days)
    ax.set_ylabel("日用电量 / MWh")
    _legend(fig, handles)
    return fig


def _events(review, threshold):
    picks = []
    for state, kind in [("生产日", "偏高"), ("停产日", "偏高"), ("生产日", "偏低")]:
        group = [e for e in review.events if e["当日状态"] == state and e["类型"] == kind]
        if group:
            picks.append(group[0])
    if not picks:
        picks = review.events[:1]
    fig, axes = _figure("E8   时段级异常事件示例",
                        f"各类选取绝对偏差较大的事件。灰带表示基准 ± {threshold:g} 倍稳健尺度，红点只标出所选事件。",
                        width=13.5, height=5.2, ncols=max(1, len(picks)), bottom=0.285)
    if not picks:
        axes[0].set_axis_off()
        axes[0].text(0.5, 0.5, "当前筛查条件下没有满足连续段数要求的事件", ha="center")
        return fig
    fig.subplots_adjust(left=0.06, top=0.67, wspace=0.26)
    for ax, event in zip(axes, picks):
        actual, base, low, high, selected = event_curve(review, event, threshold)
        band = ax.fill_between(HOURS, low, high,
                               color=GREY, alpha=0.23, label="稳健尺度区间")
        ref, = ax.plot(HOURS, base, color=INK, ls="--", lw=1, label="同类日基准")
        line, = ax.plot(HOURS, actual, color=BLUE, lw=1.25, label="实际功率")
        dots = ax.scatter(HOURS[selected], actual[selected], color=RED, s=11, zorder=3, label="事件时段")
        ax.set_title(f"{event['日期']}  {event['星期']} · {event['当日状态']}\n"
                     f"{event['开始']}–{event['结束']}  {event['类型']}  {abs(event['偏差kWh']):,.1f} kWh",
                     fontsize=9.5, pad=9)
        ax.set(xlim=(0, 24), xticks=range(0, 25, 4), xlabel="时刻 / h", ylabel="kW")
    _legend(fig, [band, ref, line, dots])
    return fig


def draw_charts(directory: Path, profile: Profile, review: Review, pf_std, prices, z_thresh):
    directory.mkdir(parents=True, exist_ok=True)
    installed = {f.name for f in font_manager.fontManager.ttflist}
    fonts = [font for font in FONTS if font in installed]
    if not fonts:
        raise ValueError("请先安装中文字体（如 Noto Sans CJK SC），或使用 --no-charts")
    style = {
        "font.sans-serif": fonts + ["DejaVu Sans"], "font.size": 9.5, "axes.unicode_minus": False,
        "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#BDCBCD",
        "axes.labelcolor": INK, "text.color": INK, "xtick.color": INK, "ytick.color": INK,
    }
    charts = {
        "e1_monthly": (_monthly, profile),
        "e2_heatmap": (_heatmap, review.daily),
        "e3_daily_profile": (_profiles, review.daily),
        "e4_load_type": (_loads, profile.metrics["load_type"]),
        "e5_power_factor": (_pf, profile.monthly_pf, pf_std),
        "e6_tou": (_tariff, profile.metrics, prices),
        "e7_daily_anomaly": (_daily, review.daily),
        "e8_event_examples": (_events, review, z_thresh),
    }
    with mpl.rc_context(style):
        for name, (draw, *args) in charts.items():
            figure = draw(*args)
            figure.savefig(directory / f"{name}.png", dpi=200)
            figure.clear()
