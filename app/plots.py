"""交互图只负责排版。负荷、统计区间和异常点均由分析引擎提供。"""

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from ems_analytics import anomaly, metrics
from ems_analytics.dashboard_data import SLOT_LABELS

TEAL = "#08786E"
INK = "#193B44"
RUST = "#B95032"
GREY = "#87A1AD"
GRID = "#E2ECEB"
MONTHS = [f"{month}月" for month in range(1, 13)]


def finish(fig, height=310, legend=True):
    fig.update_layout(
        height=height, template="none", paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=8, r=10, t=12, b=5),
        font=dict(family="Microsoft YaHei, PingFang SC, sans-serif", size=12, color="#526A73"),
        hoverlabel=dict(bgcolor=INK, font_color="white"), showlegend=legend,
        legend=dict(orientation="h", x=0, y=1.04, xanchor="left", yanchor="bottom",
                    font=dict(size=12), itemclick=False, itemdoubleclick=False),
        bargap=0.38, dragmode=False,
    )
    fig.update_xaxes(showgrid=False, fixedrange=True, automargin=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, fixedrange=True, automargin=True)
    return fig


def monthly(profile):
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=MONTHS, y=profile.monthly_mwh, name="月用电量 · MWh", marker_color=TEAL,
                hovertemplate="%{x}　%{y:.1f} MWh<extra></extra>")
    fig.add_scatter(x=MONTHS, y=profile.monthly_peak, name="最大需量 · kW", secondary_y=True,
                    mode="lines+markers", line=dict(color=RUST, width=2.6),
                    marker=dict(size=8, line=dict(color="white", width=1.4)),
                    hovertemplate="%{x}　%{y:.1f} kW<extra></extra>")
    fig.update_yaxes(rangemode="tozero", tickfont_color=TEAL, secondary_y=False)
    fig.update_yaxes(rangemode="tozero", showgrid=False, tickfont_color=RUST, secondary_y=True,
                     tickmode="auto", nticks=6)
    fig.update_xaxes(tickangle=0, tickfont_size=10)
    fig.update_layout(hovermode="x unified")
    return finish(fig, 320)


def heatmap(daily):
    fig = go.Figure(go.Heatmap(
        x=[day.isoformat() for day in daily.days], y=SLOT_LABELS, z=daily.power_kw.T,
        colorscale=[[0, "#EDF6F4"], [0.23, "#9AD6C7"], [0.53, TEAL], [1, "#0D3749"]],
        zmin=0, colorbar=dict(thickness=10, title="kW", outlinewidth=0, len=1, xpad=3),
        hoverongaps=False, hovertemplate="%{x|%Y-%m-%d}　%{y}<br>%{z:.1f} kW<extra></extra>",
    ))
    fig.update_xaxes(type="date", dtick="M1", tickformat="%m月", ticklabelmode="period",
                     tickangle=0, tickfont_size=10)
    fig.update_yaxes(type="category", tickvals=SLOT_LABELS[::16], showgrid=False)
    return finish(fig, 320, False)


def _band(fig, low, high, label, fill):
    fig.add_scatter(x=SLOT_LABELS, y=low, mode="lines", line_width=0, hoverinfo="skip",
                    showlegend=False)
    fig.add_scatter(x=SLOT_LABELS, y=high, mode="lines", line_width=0, fill="tonexty",
                    fillcolor=fill, name=label, hoverinfo="skip", showlegend=bool(label))


def _time_axis(fig, height):
    fig.update_xaxes(type="category", tickvals=SLOT_LABELS[::16],
                     categoryorder="array", categoryarray=SLOT_LABELS)
    fig.update_yaxes(title="平均功率（kW）", rangemode="tozero")
    return finish(fig, height)


def typical(daily):
    fig = go.Figure()
    for name, color in (("峰", "#FCEDE6"), ("谷", "#E4F2F2")):
        for start, end in metrics.TOU_HOURS[name]:
            # 以类别格的边缘标出计价窗口，整点读数归入新时段。
            fig.add_vrect(x0=start * 4 - 0.5, x1=end * 4 - 0.5, layer="below",
                          fillcolor=color, line_width=0)
    for state, label, color, fill in (
        ("生产", "正常生产日", TEAL, "rgba(8,120,110,0.18)"),
        ("停产", "停产日", RUST, "rgba(185,80,50,0.22)"),
    ):
        quantiles = metrics.daily_quantiles(daily.values, daily.mode, state)
        if quantiles is None:
            continue
        low, median, high = quantiles
        _band(fig, low, high, "", fill)
        fig.add_scatter(x=SLOT_LABELS, y=median, name=label, mode="lines",
                        line=dict(color=color, width=2.2), customdata=list(zip(low, high)),
                        hovertemplate=("%{x}　%{y:.1f} kW<br>四分位区间 %{customdata[0]:.1f}"
                                       " – %{customdata[1]:.1f} kW"))
    return _time_axis(fig, 310)


def load_shares(profile):
    groups = profile.metrics["load_type"]
    fig = go.Figure()
    for field, label, color in [("time_share", "时间占比", GREY), ("energy_share", "电量占比", TEAL)]:
        fig.add_bar(x=list(metrics.LOAD_NAMES.values()), y=[groups[k][field] for k in metrics.LOAD_NAMES],
                    name=label, marker_color=color, texttemplate="%{y:.1%}", textposition="outside",
                    hovertemplate="%{x}　%{y:.1%}")
    fig.update_yaxes(tickformat=".0%", rangemode="tozero")
    fig.update_layout(barmode="group", bargap=0.26, bargroupgap=0.08)
    return finish(fig, 310)


def pf_monthly(profile, reference):
    fig = go.Figure(go.Bar(
        x=MONTHS, y=profile.monthly_pf,
        marker_color=[RUST if below else TEAL for below in profile.below_standard],
        texttemplate="%{y:.3f}", textposition="inside", textfont_size=11, textangle=0,
        textfont_color="white", insidetextanchor="end",
        hovertemplate="%{x}　功率因数 %{y:.4f}<extra></extra>",
    ))
    fig.add_hline(y=reference, line_color=INK, line_dash="dash", line_width=1.3, layer="below")
    finite = [v for v in profile.metrics["monthly_pf"] if v is not None]
    fig.update_yaxes(range=[max(0, min([reference, *finite]) - 0.045), 1.035], tickformat=".2f")
    fig.update_layout(bargap=0.28)
    return finish(fig, 295, False)


def pf_by_load(profile, reference):
    pf = profile.metrics["pf_by_load_type"]
    fig = go.Figure(go.Bar(
        y=list(metrics.LOAD_NAMES.values()), x=[pf[k] for k in metrics.LOAD_NAMES],
        orientation="h", marker_color=TEAL, width=0.55,
        texttemplate="%{x:.3f}", textposition="inside", insidetextanchor="start",
        textfont_color="white", hovertemplate="%{y}　功率因数 %{x:.3f}<extra></extra>",
    ))
    fig.add_vline(x=reference, line_color=RUST, line_dash="dash", line_width=2)
    fig.update_xaxes(range=[0, 1.02], tickformat=".1f")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return finish(fig, 295, False)


def event_day(review, event, z_thresh):
    actual, base, low, high, selected = anomaly.event_curve(review, event, z_thresh)
    fig = go.Figure()
    _band(fig, low, high, "正常波动区间", "rgba(120,151,164,0.21)")
    for y, color, name, dash in [(base, INK, "基准中位数", "dash"), (actual, TEAL, "实际负荷", "solid")]:
        fig.add_scatter(x=SLOT_LABELS, y=y, name=name, mode="lines",
                        line=dict(color=color, width=2, dash=dash), hovertemplate="%{x}　%{y:.1f} kW")
    fig.add_scatter(x=SLOT_LABELS[selected], y=actual[selected], mode="markers", name="选中异常时段",
                    marker=dict(size=8, color="#CF3927", line=dict(color="white", width=0.8)),
                    hovertemplate="%{x}　%{y:.1f} kW")
    return _time_axis(fig, 335)
