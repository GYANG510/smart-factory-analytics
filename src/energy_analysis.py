"""智慧工厂工业能耗数据分析与异常用电复核工具（Smart Factory Energy Analytics）

兼容 python src/energy_analysis.py，沿用项目内 data/processed 与 figures 目录。
"""

import sys
from pathlib import Path

from ems_analytics.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["analyze", *sys.argv[1:]], legacy_root=Path(__file__).resolve().parents[1]))
