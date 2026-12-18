"""命令行参数和分析流程。导入本模块不触发读写或绘图。"""

import argparse
import csv
import json
import math
from pathlib import Path

from . import TITLE, anomaly, io, metrics, quality


def finite_nonnegative(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("请输入非负有限数")
    return number


def parser_for(root: Path, legacy: bool) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python src/energy_analysis.py" if legacy else "python -m ems_analytics",
                                     description=TITLE)
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("analyze", help="分析 UCI 851 能耗数据", description=TITLE,
                         formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    cmd.add_argument("--input", type=Path, default=root / "data/raw/Steel_industry_data.csv", help="UCI CSV")
    cmd.add_argument("--out-dir", type=Path, help="表格和指标目录，默认 runs/default，带例外表时为 runs/reviewed")
    cmd.add_argument("--fig-dir", type=Path, help="图表目录，默认使用输出目录下的 figures")
    cmd.add_argument("--pf-std", type=float, default=metrics.PF_STANDARD, help="功率因数参考值 (0, 1]")
    cmd.add_argument("--z-thresh", type=finite_nonnegative, default=anomaly.Z_THRESHOLD, help="稳健 z 绝对值下限")
    cmd.add_argument("--min-dev", type=finite_nonnegative, default=anomaly.MIN_DEV_KWH, help="每段绝对偏差下限 (kWh)")
    cmd.add_argument("--min-slots", type=int, default=anomaly.MIN_EVENT_SLOTS, help="每日最少连续时段数 (1–96)")
    for option, label in (("peak", "峰"), ("flat", "平"), ("valley", "谷")):
        cmd.add_argument(f"--tou-{option}", type=finite_nonnegative, default=metrics.DEFAULT_PRICES[label],
                         help=f"假设{label}段电价 (元/kWh)")
    cmd.add_argument("--exceptions-csv", type=Path, help="可选工况例外表，按时段起点匹配左闭右开区间")
    cmd.add_argument("--no-charts", action="store_true", help="仅输出表格和指标，跳过绘图")
    return parser


def analyze(args):
    data = io.read_uci(args.input)
    checks = quality.check_quality(data)
    io.ensure_unique(data)
    prices = {"峰": args.tou_peak, "平": args.tou_flat, "谷": args.tou_valley}
    profile = metrics.build_profile(data, args.pf_std, prices)
    review = anomaly.review(data, z_thresh=args.z_thresh, min_dev=args.min_dev,
                            min_slots=args.min_slots, exceptions_csv=args.exceptions_csv)
    totals = {**profile.metrics, **review.metrics}
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    io.write_csv(out / "anomaly_days.csv", review.daily.issues, anomaly.DAY_FIELDS)
    io.write_csv(out / "anomaly_events.csv", review.events, anomaly.EVENT_FIELDS)
    io.write_csv(out / "data_quality_checks.csv", checks, ["检查项", "结果", "结论"])
    io.write_clean(out / "clean_15min.csv", data, profile.periods)
    io.write_json(out / "metrics.json", totals)
    if review.comparison is not None:
        io.write_json(out / "exception_review_comparison.json", review.comparison)
    if not args.no_charts:
        from .charts import draw_charts

        draw_charts(args.fig_dir or out / "figures", profile, review, args.pf_std, prices, args.z_thresh)
    print(json.dumps(totals, ensure_ascii=False, indent=2))
    if review.comparison is not None:
        print(json.dumps(review.comparison, ensure_ascii=False, indent=2))
    print(f"已完成 {len(checks)} 项核验，{len(review.daily.issues)} 条日级对账，"
          f"{len(review.events)} 起时段事件。输出目录 {out}")


def main(argv=None, *, legacy_root=None):
    parser = parser_for(legacy_root or Path("."), legacy_root is not None)
    args = parser.parse_args(argv)
    if legacy_root is not None and not argv[1:]:
        args.out_dir = legacy_root / "data/processed"
        args.fig_dir = legacy_root / "figures"
    elif args.out_dir is None:
        args.out_dir = Path("runs/reviewed" if args.exceptions_csv else "runs/default")
    if not 0 < args.pf_std <= 1:
        parser.error("--pf-std 必须大于 0 且不超过 1")
    if not 1 <= args.min_slots <= io.SLOTS_PER_DAY:
        parser.error("--min-slots 必须为 1 至 96 之间的整数")
    if not args.input.is_file():
        parser.error(f"未找到 {args.input}，可先运行 python data/raw/download_data.py")
    try:
        analyze(args)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    return 0
