"""智慧工厂工业能耗诊断与异常用电复核看板。"""

import csv
from pathlib import Path

import streamlit as st

from ems_analytics import anomaly, dashboard_data as dd, metrics

try:
    from app import plots
except ModuleNotFoundError as exc:
    if exc.name != "app":
        raise
    import plots  # 直接通过 streamlit run 启动时，脚本目录位于模块搜索路径。

ROOT = Path(__file__).resolve().parents[1]
TITLE = "智慧工厂工业能耗诊断与异常用电复核看板"
TABS = ["总览与数据核验", "负荷画像与分时电价模拟", "功率因数诊断", "异常用电复核工作台"]
SCHEMA = "start_time,end_time,category,note"
STYLE = """
<style>
.stMainBlockContainer {max-width:1580px;padding:3.1rem 2.2rem 2rem}
[data-testid="stSidebar"] {border-right:1px solid #d9e5e3}
[data-testid="stSidebarContent"] .stSidebarUserContent {padding-top:2.1rem}
[data-testid="stHeader"] {background:transparent}
[class*="st-key-panel_"] {background:white;border-radius:13px}
.st-key-kpis [data-testid="stColumn"] {min-width:0!important;width:100%!important}
.st-key-kpis [data-testid="stHorizontalBlock"] {display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:.7rem}
@media(max-width:1240px){.st-key-kpis [data-testid="stHorizontalBlock"] {grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:600px){.st-key-kpis [data-testid="stHorizontalBlock"] {grid-template-columns:repeat(2,minmax(0,1fr))}}
[data-testid="stMetricValue"] {font-size:1.65rem;font-weight:650;color:#086F65;letter-spacing:-.035em}
[data-testid="stMetricLabel"] p {color:#435f68;font-size:.83rem}
[data-testid="stMetric"] {background:#fff}
[data-testid="stCaptionContainer"] p {line-height:1.55;color:#546f77}
[data-testid="stTabs"] [role="tab"] {padding:.55rem .2rem}
[data-testid="stTabs"] [role="tab"] p {font-size:.94rem;font-weight:600}
[data-testid="stTabs"] [role="tablist"] {gap:1.55rem}
[data-testid="stTabs"] [role="tabpanel"] {padding-top:1.05rem}
h1 {font-size:clamp(1.4rem,2vw,2rem)!important;letter-spacing:-.035em;padding:0!important}
h3 {font-size:1.06rem!important;padding:0!important}
.mast {font-weight:700;color:#086f65;display:flex;align-items:center;gap:.65rem;
       margin-bottom:.4rem;letter-spacing:.06em}
.mast::before {content:"";display:inline-block;width:32px;height:32px;border-radius:8px;
    background:linear-gradient(white,white) 7px 17px/4px 8px no-repeat,
               linear-gradient(white,white) 14px 12px/4px 13px no-repeat,
               linear-gradient(white,white) 21px 7px/4px 18px no-repeat,#076d65}
.source {background:#e9f5f1;color:#16584f;border-radius:10px;padding:1rem;line-height:1.7}
.source b {font-size:1.45rem;font-variant-numeric:tabular-nums}
.source small {display:block;color:#426b68}
.section {display:flex;align-items:center;gap:.6rem;font-weight:650;font-size:1.03rem}
.section span {color:#08766D;background:#e9f5f2;border-radius:6px;padding:3px 7px;font-size:.76rem}
.notice {padding:.7rem 1rem;background:#fff2e9;border-left:3px solid #b95032;color:#88391f;
         border-radius:0 8px 8px 0;font-size:.91rem;line-height:1.65}
.st-key-kpis [data-testid="stMetric"] {padding:0;min-height:120px}
.st-key-kpis [data-testid="stMetric"] > div {padding:1rem .75rem}
.st-key-kpis [data-testid="stMetricValue"] {font-size:1.52rem}
.st-key-kpis .stMarkdownEllipsis {white-space:normal;overflow:visible}
.st-key-panel_checks table {table-layout:fixed;width:100%}
.st-key-panel_checks td,.st-key-panel_checks th {font-size:.85rem;line-height:1.6;white-space:normal;
    overflow-wrap:anywhere;padding:.6rem .7rem}
.st-key-panel_checks th {background:#eaf4f2;color:#205d55}
.st-key-panel_checks th:first-child {width:25%}
.st-key-panel_checks th:nth-child(2) {width:41%}
.st-key-kpis [data-testid="stMetric"] [data-testid="stMetricDelta"] {padding:0;background:none;color:#60787d;font-size:.75rem}
[data-testid="stFileUploaderDropzoneInstructions"] span,
[data-testid="stFileUploaderDropzoneInstructions"] small {display:none}
[data-testid="stFileUploaderDropzoneInstructions"]::after {content:"拖入 CSV 文件（上限 2 MB）";font-size:.83rem}
[data-testid="stFileUploaderDropzone"] button {font-size:0}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] {display:none}
[data-testid="stFileUploaderDropzone"] button::after {content:"选择文件";font-size:.84rem}
@media(max-width:800px){.stMainBlockContainer {padding:3rem 1rem 1.5rem}
[data-testid="stTabs"] [role="tablist"] {gap:.75rem}}
</style>"""


@st.cache_data(show_spinner=False, max_entries=3)
def cached_source(path: Path, modified_ns: int, size: int):
    """文件时间和长度均计入缓存键。调价、筛查和切换工单不重复解析 CSV。"""
    return dd.read_source(path)


def read_sidebar():
    with st.sidebar:
        st.html('<div class="mast">智慧工厂　/　能源管理</div>')
        st.subheader("数据源")
        text = st.text_input("能耗数据路径", dd.DEFAULT_INPUT, key="source",
                             help="读取项目 data/raw/ 下的 UCI 格式 CSV。按回车应用路径。")
        try:
            path = dd.source_path(ROOT, text)
            stat = path.stat()
            with st.spinner("正在读取电表记录并核验数据…"):
                data, checks = cached_source(path, stat.st_mtime_ns, stat.st_size)
        except FileNotFoundError:
            st.warning("未找到能耗 CSV。请在项目根目录运行以下命令后刷新页面。")
            st.code("python data/raw/download_data.py", language="bash")
            st.stop()
        except (OSError, csv.Error, UnicodeError, RuntimeError):
            st.error("无法读取能耗文件，请核对路径、读取权限和 UTF-8 编码。")
            st.stop()
        except ValueError as exc:
            st.error(f"数据源无法使用。{exc}")
            st.stop()
        st.html(f"""<div class="source"><small>已加载 · 15 分钟记录</small>
            <b>{len(data.starts):,}</b> 条
            <small>{data.starts[0]:%Y-%m-%d} 至 {data.starts[-1]:%Y-%m-%d}</small></div>""")
        st.caption("数据来源 · UCI 851 钢铁行业能耗数据" if text == dd.DEFAULT_INPUT else "数据来源 · 本地 UCI 格式文件")
        st.divider()
        st.subheader("当前分析口径")
        context = st.container()
        st.divider()
        st.caption("先核查读数，再对照班次和工单。\n\n偏差量不能直接认定为浪费或节电量。")
    return data, checks, context


def heading(number, text):
    st.html(f'<div class="section"><span>{number}</span>{text}</div>')


def notice(text):
    st.html(f'<div class="notice">{text}</div>')


def chart(fig, key):
    st.plotly_chart(fig, key=key, theme=None, width="stretch",
                    config={"displayModeBar": False, "scrollZoom": False, "doubleClick": False})


def set_standard(value):
    st.session_state.pf = value


def price_controls():
    notice("演示用假设电价，未扣减人工、需量及启停成本，移峰不等于节电")
    with st.container(border=True, key="panel_prices"):
        st.subheader("分时电价与移峰比例")
        cols = st.columns(4)
        prices = {}
        for col, (name, value) in zip(cols, metrics.DEFAULT_PRICES.items()):
            prices[name] = col.slider(f"{name}段电价（元/kWh）", 0.0, 3.0, value, 0.01, key=f"price_{name}")
        ratio = cols[-1].slider("峰段重载可转移比例", 0, 30, 10, 1, format="%d%%", key="shift")
    return prices, ratio


def pf_controls():
    with st.container(border=True, key="panel_reference"):
        slider, presets = st.columns([3, 2], vertical_alignment="center")
        pf = slider.slider("功率因数参考考核线", 0.80, 0.98, metrics.PF_STANDARD, 0.01, key="pf")
        with presets:
            st.caption("快速设定参考线")
            for col, value in zip(st.columns(3), [0.85, 0.90, 0.95]):
                col.button(f"{value:.2f}", key=f"pf_{value:.2f}", on_click=set_standard,
                           args=(value,), width="stretch")
    return pf


def review_controls():
    with st.container(border=True, key="panel_thresholds"):
        st.subheader("时段筛查条件")
        a, b, c = st.columns(3)
        z = a.number_input("稳健 z 阈值", min_value=0.0, value=anomaly.Z_THRESHOLD, step=0.5, key="z")
        dev = b.number_input("最小绝对偏差（kWh）", min_value=0.0, value=anomaly.MIN_DEV_KWH,
                             step=1.0, key="dev")
        slots = c.number_input("最少连续时段数", 1, 96, anomaly.MIN_EVENT_SLOTS, 1, key="slots")
        st.caption("两项阈值均须严格超过。压线、缺测、工况排除和跨日均中断连续计数。")
    with st.container(border=True, key="panel_exceptions"):
        st.subheader("工况例外表")
        left, right = st.columns([1, 1.25])
        with left:
            demo = st.checkbox("启用演示例外表", key="demo")
            notice("演示用假设排班，非真实记录")
            st.caption("2018 年 1 月 18 至 26 日，每天 00:00–08:00 按计划夜班处理。")
        with right:
            if demo:
                st.markdown("**已使用示例文件**")
                st.code(dd.SAMPLE, language=None)
                st.caption("取消左侧勾选后可上传自定义文件。")
                upload = None
            else:
                upload = st.file_uploader("上传自定义例外表（UTF-8 CSV）", type=["csv"], key="upload")
                st.caption(f"表头 `{SCHEMA}`。时间采用 YYYY-MM-DD HH:MM，含起点、不含终点。")
        return z, dev, slots, demo, upload


def show_overview(result, data, checks, pf):
    k = result.kpis
    annual_pf = "—" if k["annual_pf"] is None else f"{k['annual_pf']:.3f}"
    cards = [
        ("全年用电量", f"{k['total_MWh']:,.1f}", "MWh"),
        ("最大 15 分钟需量", f"{k['peak_kW']:,.1f} kW", k["peak_time"]),
        ("年负荷率", f"{k['load_factor']:.1%}", "平均与峰值之比"),
        ("全年功率因数", annual_pf, "滞后无功口径"),
        ("低于参考线", f"{k['months_pf_below_std']} 个月", f"参考值 {pf:.2f}"),
        ("检出异常事件", f"{k['interval_events']} 起", "已补录工况" if result.review.comparison else "未补录工况"),
    ]
    with st.container(key="kpis"):
        for col, (name, value, note) in zip(st.columns(6), cards):
            col.metric(name, value, note, delta_color="off", delta_arrow="off", border=True)
    left, right = st.columns([1, 1.15])
    with left.container(border=True, key="panel_monthly"):
        heading("01", "月度用电量与最大需量")
        chart(plots.monthly(result.profile), "monthly")
        st.caption("左轴为月用电量，右轴为月内最高的 15 分钟平均功率。")
    with right.container(border=True, key="panel_heat"):
        heading("02", "全年负荷热力图")
        chart(plots.heatmap(result.review.daily), "heatmap")
        st.caption("每列代表一天。悬停查看时段起点和平均功率。")
    with st.container(border=True, key="panel_checks"):
        heading("03", f"数据质量核验 · {len(checks)} 项")
        st.markdown(f"**午夜归属**　{data.midnights} 条 00:00 标签已归到当日 23:45 开始的时段。"
                    f"　　**公休日**　{checks[-1]['结果']}。")
        notice("CO2(tCO2) 列名指向吨，UCI 变量表标为 ppm。基线沿用列名汇总，单位未核实，不用于正式碳核算。")
        st.table(checks, hide_index=True, border="horizontal")


def show_prices(result, ratio):
    totals = result.profile.metrics
    a, b, c = st.columns(3)
    a.metric("全年电量电费（万元）", f"{totals['tou_total_cost_wan']:,.2f}", border=True)
    b.metric("峰段重载电量（MWh）", f"{totals['peak_heavy_MWh']:,.1f}", border=True)
    c.metric(f"移峰 {ratio}% 年节费估算（万元）", f"{result.savings_wan:,.2f}", border=True)
    if result.savings_wan < 0:
        st.warning("当前谷价高于峰价，移峰会增加电费。")
    with st.container(border=True, key="panel_cost"):
        heading("04", "分时电费结构")
        rows = [{"时段": name + "段", "计价窗口": "、".join(f"{a:02d}:00–{b:02d}:00"
                 for a, b in metrics.TOU_HOURS[name]), "电量（MWh）": item["MWh"],
                 "电量占比": f"{item['share']:.1%}", "电费（万元）": item["cost_wan"]}
                for name, item in totals["tou"].items()]
        st.dataframe(rows, hide_index=True, width="stretch",
                     column_config={"电费（万元）": st.column_config.ProgressColumn(
                         min_value=0, max_value=max(1, totals["tou_total_cost_wan"]), format="%.2f")})
    a, b = st.columns([1.35, 1])
    with a.container(border=True, key="panel_profile"):
        heading("05", "典型日负荷曲线")
        chart(plots.typical(result.review.daily), "typical")
        st.caption("实线为中位数，色带为 25%–75% 区间。浅橙背景为峰段，浅青为谷段。")
    with b.container(border=True, key="panel_shares"):
        heading("06", "各负荷状态的时间与电量占比")
        chart(plots.load_shares(result.profile), "shares")
        st.caption("轻载、中载、重载分组沿用源数据的负荷标签。")


def show_pf(profile, pf):
    count = profile.metrics["months_pf_below_std"]
    st.markdown(f"**{count} 个月低于 {pf:.2f} 参考线**　按未舍入的月度功率因数判断。")
    a, b = st.columns([1.8, 1])
    with a.container(border=True, key="panel_month_pf"):
        heading("07", "月度功率因数")
        chart(plots.pf_monthly(profile, pf), "monthly_pf")
        st.caption("铁锈色表示低于参考线。空白月份缺少有效记录。")
    with b.container(border=True, key="panel_load_pf"):
        heading("08", "分负荷功率因数")
        chart(plots.pf_by_load(profile, pf), "group_pf")
        st.caption("虚线为当前参考值，仅用于分组对照。")
    with st.container(border=True, key="panel_excess"):
        st.subheader("逐月无功差额")
        notice("无功差额按月累计，单位为 Mvarh，不能直接作为电容柜选型容量。")
        rows = dd.monthly_diagnosis(profile)
        only = st.checkbox("仅显示低于参考线的月份", value=True, key="only_below")
        visible = [row for row, below in zip(rows, profile.below_standard) if below or not only]
        if visible:
            st.dataframe(visible, width="stretch", hide_index=True,
                         column_config={"月功率因数": st.column_config.NumberColumn(format="%.3f")})
        else:
            st.info("当前参考线下没有检出不达标月份。")


def show_comparison(result):
    comp = result.review.comparison
    before, after, delta = comp["before"], comp["after"], comp["delta"]
    st.subheader("补录前与补录后")
    a, b, c = st.columns(3)
    a.metric("事件数（起）", f"{before['interval_events']} → {after['interval_events']}",
             f"{delta['interval_events']:+d} 起", delta_color="off", border=True)
    b.metric("偏高偏差（kWh）", f"{before['high_deviation_kWh']:,.1f} → {after['high_deviation_kWh']:,.1f}",
             f"{delta['high_deviation_kWh']:+,.1f} kWh", delta_color="off", border=True)
    c.metric("补录前后原始总电量（kWh）", f"{result.profile.total_kwh:,.2f}",
             "保持不变", delta_color="off", delta_arrow="off", border=True)
    st.caption(f"覆盖 {comp['covered_intervals']} 个时段，其中 {comp['excluded_judged_intervals']} 个原本可判。"
               "两次筛查使用相同的原始电量与基准，差额变化不代表实际节电。")
    if not comp["covered_intervals"]:
        st.warning("例外表与当前数据日期范围没有交集。")


def show_workbench(result, z):
    review = result.review
    if review.comparison is not None:
        show_comparison(result)
    with st.container(border=True, key="panel_events"):
        heading("09", f"时段事件 · {len(review.events)} 起")
        if review.events:
            def label(index):
                e = review.events[index]
                return (f"{e['日期']}　{e['开始']}–{e['结束']}　{e['当日状态']}　"
                        f"{e['类型']} {abs(e['偏差kWh']):,.1f} kWh")

            index = st.selectbox("选择事件，按绝对偏差降序排列", range(len(review.events)),
                                 format_func=label)
            event = review.events[index]
            st.caption(f"实际 {event['实际电量kWh']:,.1f} kWh　 ·　基准 {event['基准电量kWh']:,.1f} kWh"
                       f"　 ·　连续 {event['时段数']} 段　 ·　最大 z {event['最大z']:.1f}")
            chart(plots.event_day(review, event, z), "event_day")
            st.caption(f"全天 96 点。灰带表示基准上下 {z:g} 倍稳健尺度，红点只标出选中事件。")
        else:
            st.info("当前筛查条件下没有待复核的时段事件，可调整阈值或检查参考日数量。")
        st.download_button("导出当前待复核事件工单（CSV，UTF-8 BOM）", dd.work_orders(review),
                           file_name="待复核事件工单.csv", mime="text/csv", type="primary", on_click="ignore")
        if review.events:
            st.dataframe(review.events, hide_index=True, width="stretch", height=250)
    with st.container(border=True, key="panel_days"):
        heading("10", "日级运行状态对账")
        kinds = list(review.metrics["anomaly"]["day_issue_counts"])
        chosen = st.multiselect("按问题类型筛选日级记录", kinds, placeholder="全部问题类型", key="issues")
        rows = dd.filter_days(review, chosen)
        st.caption(f"显示 {len(rows)} / {len(review.daily.issues)} 条。日级筛选不会改变时段工单。")
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        else:
            st.info("当前没有符合条件的日级记录。")


def main():
    st.set_page_config(page_title=TITLE, layout="wide", initial_sidebar_state="expanded")
    st.html(STYLE)
    st.title(TITLE)
    data, checks, context = read_sidebar()
    overview, tariff, diagnosis, workbench = st.tabs(TABS)
    with tariff:
        prices, ratio = price_controls()
    with diagnosis:
        pf = pf_controls()
    with workbench:
        z, dev, slots, demo, upload = review_controls()
    try:
        source = ROOT / dd.SAMPLE if demo else None
        if upload is not None:
            source = dd.upload_bytes(upload.getvalue(), upload.name)
        result = dd.analyze(data, prices=prices, pf_std=pf, shift_percent=ratio, z_thresh=z,
                            min_dev=dev, min_slots=slots, exceptions=source)
    except dd.InvalidUpload as exc:
        workbench.error(f"未应用例外表。{exc} 请修正或移除文件。")
        st.error("例外表未通过校验，本次计算与导出已暂停。请在异常用电复核工作台检查文件。")
        st.stop()
    except OSError:
        st.error("无法读取演示例外表，请确认 data/examples/sample_exceptions.csv 存在且可读。")
        st.stop()
    except ValueError as exc:
        st.error(f"无法计算。{exc}")
        st.stop()
    with context:
        st.caption(f"功率因数参考线　{pf:.2f}\n\n稳健 z 阈值　{z:g}\n\n最小偏差　{dev:g} kWh"
                   f"\n\n最少连续　{slots} 段")
        status = "演示假设排班" if demo else ("自定义工况" if upload is not None else "未启用例外表")
        st.markdown(f"**{status}**")
    with overview:
        show_overview(result, data, checks, pf)
    with tariff:
        show_prices(result, ratio)
    with diagnosis:
        show_pf(result.profile, pf)
    with workbench:
        show_workbench(result, z)


if __name__ == "__main__":
    main()
