# 智慧工厂工业能耗数据分析与异常用电复核工具（Smart Factory Energy Analytics）

夜里突然多用的电，应该先查设备还是先查排班？这套工具把电表读数整理成可以逐条复核的事件清单。以 2018 年 1 月 20 日为例，01:15 至 08:00 的 27 个时段共用电 1,935.5 kWh，同类日基准为 147.1 kWh。**差额 1,788.4 kWh 值得核查，仅凭电量还不能判断是否浪费。**

[在线演示（四项数据复核练习）](https://gyang510.github.io/smart-factory-analytics/demos/%E6%99%BA%E6%85%A7%E5%B7%A5%E5%8E%82%E6%95%B0%E6%8D%AE%E5%A4%8D%E6%A0%B8%E7%BB%83%E4%B9%A0.html) · [离线 HTML 源码](demos/智慧工厂数据复核练习.html) · [基线指标](data/processed/metrics.json) · [日历对账](data/processed/anomaly_days.csv) · [事件清单](data/processed/anomaly_events.csv) · [质量检查](data/processed/data_quality_checks.csv)

## 三种复核方式

| 入口 | 数据 | 适合回答的问题 |
| --- | --- | --- |
| 离线 HTML 口径沙盒 | 模拟数据，浏览器本地计算 | 终检次数和放行件数如何区分？停机减少是否一定提升 OEE？移峰能省多少电费？一条任务记录怎样中断连续超限？ |
| [Streamlit 交互看板](app/dashboard.py) | 复用同一套 Python 分析引擎 | 如何调整电价和参考线、查看全天负荷、补录工况并导出待复核工单？ |
| Python 分析引擎 | UCI 公开的 35,040 条真实工业记录 | 哪些日期与日历预期有出入？哪些 15 分钟时段偏离同类日基准？补录工况后，还剩多少事件？ |

**先试 1 分钟。** 直接打开 [在线演示（GitHub Pages）](https://gyang510.github.io/smart-factory-analytics/demos/%E6%99%BA%E6%85%A7%E5%B7%A5%E5%8E%82%E6%95%B0%E6%8D%AE%E5%A4%8D%E6%A0%B8%E7%BB%83%E4%B9%A0.html)（或下载后双击 [智慧工厂数据复核练习.html](demos/智慧工厂数据复核练习.html)），选择「04 空调用电复核」。初始有 1 起事件，差额 9.00 kWh。点击「初始数据 + 除湿任务」，20:45 的任务把连续三段拆成两个单段，事件数降为 0。再点「初始数据 + 任务与电量」，补齐 21:30 后出现一条新的 30 分钟事件，差额 7.00 kWh。

三个入口共用缺测中断、严格超限、工况排除三条规则。HTML 用模拟基准倍数演示单支路高值，Python 用滚动中位数和 MAD 筛查双向偏差。离线 HTML 导出模拟复核明细，看板导出真实数据的时段事件清单。工况例外表是独立的四列输入文件。

## 快速开始

在项目根目录运行，需 Python 3.10 或更高版本。核心运行依赖只有 NumPy 和 Matplotlib。若需绘图，系统应有微软雅黑、苹方或 Noto Sans CJK SC 等中文字体。

```bash
python -m venv .venv
```

Windows PowerShell 运行 `.\.venv\Scripts\Activate.ps1`，macOS / Linux 运行 `source .venv/bin/activate`。激活后执行以下命令。

```bash
python -m pip install -e ".[test]"
python data/raw/download_data.py
python -m ems_analytics analyze --out-dir runs/baseline --fig-dir runs/baseline/figures
python -m pytest -q
```

只运行分析可用 `python -m pip install -e .`。没有中文字体时可加 `--no-charts`。也可以只安装 `python -m pip install -r requirements.txt` 后使用兼容入口 `python src/energy_analysis.py`。该入口**无参数运行时会重新生成** `data/processed/` 和 `figures/` 中的同名文件。建议试验使用独立输出目录，保留原始基线。

### 启动智慧工厂工业能耗诊断与异常用电复核看板

看板使用 Python 3.11 或更高版本。项目根目录中激活虚拟环境后运行以下命令。若已有原始数据，下载脚本会校验并跳过已就绪的文件。

```bash
python -m pip install -e ".[app,test]"
python data/raw/download_data.py
python -m streamlit run app/dashboard.py --server.address 127.0.0.1
```

可用 `python -m pip install -r requirements-app.txt` 仅安装项目和看板依赖。打开终端显示的本机地址，通常为 [http://127.0.0.1:8501](http://127.0.0.1:8501)。按 Ctrl+C 结束服务。CLI 核心依赖保持独立。

| 标签页 | 使用方式 |
| --- | --- |
| 总览与数据核验 | 核对六项 KPI、月度用电量与最大需量、全年负荷热力图和九项质量检查。留意午夜标签、公休日和 CO₂ 单位。 |
| 负荷画像与分时电价模拟 | 对照典型日四分位区间与三类负荷占比。拖动峰、平、谷单价和 0%–30% 移峰比例，即时查看电费结构与年节费估算。 |
| 功率因数诊断 | 在 0.80–0.98 之间调整参考线，查看未达标月份、月度无功差额与分负荷功率因数。 |
| 异常用电复核工作台 | 调整双阈值与最少连续段数，勾选演示例外表或上传自定义 CSV。选择事件查看当日 96 点曲线，下载含 UTF-8 BOM 的待复核工单。下方日级对账支持问题类型多选。 |

**建议先做一次对照。** 在工作台保持默认阈值，启用演示例外表。确认事件从 166 起变为 159 起，同时原始总电量仍为 959,636.71 kWh。取消勾选即可回到未补录状态。演示用假设排班，非真实记录。

侧边栏只读取项目 `data/raw/` 下的 UCI 格式 CSV。数据读取与核验按路径、修改时间和文件大小缓存。自定义例外表限 2 MB、UTF-8 编码，可带 BOM。上传内容在内存中交给 CLI 共用的解析器校验，未通过时暂停计算和导出。日级筛选只作用于对账表。导出覆盖当前筛查参数和例外表下的全部时段事件，字段与 `anomaly_events.csv` 一致。

### 对比同一批读数

```bash
python -m ems_analytics analyze --out-dir runs/baseline --no-charts
python -m ems_analytics analyze --out-dir runs/night-shift --exceptions-csv data/examples/sample_exceptions.csv --no-charts
```

[示例例外表](data/examples/sample_exceptions.csv) 为**演示用假设排班，非真实工厂记录**。它将 2018-01-18 至 2018-01-26 每天 00:00–08:00 单独标为计划夜班。九个窗口合计覆盖 288 段，其中原本可判的有 256 段。1 月 21 日属于部分生产日，原本就不参加时段筛查。

| 指标 | 未补录 | 补录演示工况 | 补录后减补录前 |
| --- | ---: | ---: | ---: |
| 原始用电量（kWh） | 959,636.71 | 959,636.71 | 0 |
| 事件总数 | 166 | 159 | −7 |
| 偏高 / 偏低事件数 | 142 / 24 | 135 / 24 | −7 / 0 |
| 偏高事件偏差（kWh） | 30,548.5 | 22,655.0 | −7,893.5 |
| 偏低事件偏差（kWh） | −1,751.1 | −1,751.1 | 0 |
| 有符号净偏差（kWh） | 28,797.4 | 20,903.9 | −7,893.5 |
| 事件偏差绝对值之和（kWh） | 32,299.6 | 24,406.1 | −7,893.5 |

带例外表的运行会在输出目录多写一份 `exception_review_comparison.json`。其中 `before`、`after` 和 `delta` 由同一次运行、同一组阈值得到，按事件 CSV 的一位小数偏差逐行汇总。**7,893.5 kWh 是移出待复核清单的偏差量，没有发生实际节电。**

工况表使用 UTF-8，可带 BOM 和以 `#` 开头的注释。下列为模拟任务。

```csv
start_time,end_time,category,note
2018-01-18 00:00,2018-01-18 08:00,计划夜班,模拟排班
2018-01-19 23:45,2018-01-20 00:30,设备检修,模拟工单
```

按工厂本地时间填写，时段起点满足 `start_time <= t < end_time` 即被排除。区间可跨日，重叠部分只算一次。每行要给出类别，备注可留空。请勿将真实工单或人员信息写入公开示例文件。

### 参数和输出

用 `python -m ems_analytics analyze --help` 查看参数。以下示例更改假设电价、功率因数参考值和筛查灵敏度。

```bash
python -m ems_analytics analyze --input data/raw/Steel_industry_data.csv --out-dir runs/custom --pf-std 0.95 --z-thresh 4.5 --min-dev 12 --min-slots 3 --tou-peak 1.10 --tou-flat 0.65 --tou-valley 0.40
```

| 参数 | 默认值与含义 |
| --- | --- |
| `--input` | `data/raw/Steel_industry_data.csv`，按单个自然年读取 UCI 格式 |
| `--out-dir` / `--fig-dir` | 常规输出到 `runs/default`，传例外表时为 `runs/reviewed`。图表默认写入输出目录下的 `figures/` |
| `--pf-std` | 0.90，月度功率因数参考值 |
| `--z-thresh` / `--min-dev` / `--min-slots` | 4.0 / 10 kWh / 2 段。两项偏差都须严格超限，连续时长至少 30 分钟 |
| `--tou-peak` / `--tou-flat` / `--tou-valley` | 峰、平、谷假设单价分别为 1.00、0.65、0.30 元/kWh |
| `--exceptions-csv` / `--no-charts` | 默认不排除任何工况、生成八张 200 DPI PNG。两项可独立使用 |

每次生成 `metrics.json`、`anomaly_days.csv`、`anomaly_events.csv`、`data_quality_checks.csv` 和 `clean_15min.csv`。事件按绝对偏差降序排列，结束时间为 00:00 时表示次日零点。清洗表保留实际读数，按校正后的时段起点排序。缺测读数留空。

## 从全年画像到现场复核

### 负荷何时出现

全年用电 **959.6 MWh**，平均功率 109.5 kW。最高 15 分钟平均功率为 **628.7 kW**，出现在 11 月 22 日 09:30。热力图中 1 月下旬的凌晨高负荷值得优先对照夜班计划。58 个推定停产日的日电量中位数为 299.9 kWh，可进一步核对保温、通风和待机支路。

![E2 全年 15 分钟平均负荷热力图](figures/e2_heatmap.png)

### 哪些月份需要复查无功

全年功率因数为 **0.903**，但 5–11 月共 **7 个月**低于 0.90，10 月最低，为 0.863。按月汇总有功电量 P 和滞后无功电量 Q，再算 `PF = P / √(P² + Q²)`。建议先核对补偿设备投切记录和轻载时段，再评估改善方案。

![E5 月度功率因数与 0.90 参考值](figures/e5_power_factor.png)

### 哪些事件需要工单解释

276 个正常生产日、31 个部分生产日、58 个停产日中，日历对账共列出 41 条，其中 7 条为符合预期的公休日停产。时段筛查覆盖 31,872 段，1,052 段超过双阈值，经连续性过滤后形成 **166 起**事件。建议按偏差量优先核对排班、检修单、分表和设备反馈，再记录处置结论。

![E8 正常生产日偏高、停产日偏高与正常生产日偏低事件](figures/e8_event_examples.png)

### 移峰能省多少电费

假设峰段为 08:00–11:00、13:00–19:00，谷段为 22:00–次日 08:00，其余为平段。基线估算电量电费 82.85 万元。峰段重载电量为 323.1 MWh，若其中 10% 能等量转移到谷段，价差约 **2.26 万元**。实施前应核实工艺约束、需量费用和额外排班成本。

## 复核方法与数据质量

1. **时间轴与质量。** 原始标签表示时段终点。日期 D 的 00:00 属于 D 日 23:45 至次日 00:00。纠正 365 个午夜标签后，全年 35,040 条记录无重复、无缺口。九项检查覆盖记录数、NSM、午夜归属、连续性、缺失与负值、功率因数复算、CO₂ 分辨率、星期和公休日标记。
2. **运行状态与日历。** 日用电量低于 500 kWh 判为停产，达到 1,500 kWh 判为正常生产，其余为部分生产。原始 `WeekStatus` 把 15 个工作日公休日标为 Weekday。对账另用 2018 年韩国公休日参考表，周日和公休日预期停产，普通周六不预设状态。
3. **时段筛查。** 正常生产日取前后各 14 天、停产日取前后各 35 天内的同类日，排除当天。相同时段至少有 3 个有效参考值才计算中位数 M 与绝对中位差 MAD。令 `dev = 用电量 − M`，`z = dev / max(1.4826 × MAD, 0.10 × M, 2 kWh)`。
4. **事件合并。** 仅当 `|z| > z_thresh` 且 `|dev| > min_dev` 才计数。缺测不补零，压线、缺测、工况排除和跨日均中断连续计数。只保留达到最小段数的连续区间，按区间净偏差判高低。例外表不改变日分类、参考样本、原始电量、功率因数或电费。

## 数据来源与许可

Sathishkumar V E、Changsun Shin、Yongyun Cho（2021），[Steel Industry Energy Consumption](https://archive.ics.uci.edu/dataset/851/steel+industry+energy+consumption)，UCI Machine Learning Repository，ID 851，[DOI 10.24432/C52G8C](https://doi.org/10.24432/C52G8C)。数据来自韩国光阳 DAEWOO Steel 的公开记录。原项目下载日期为 2026-12-18。

数据许可为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。本项目校正了时段日期归属，计算了汇总指标、筛查清单和图表。复用数据时请保留来源、许可链接并说明修改。该数据许可仅说明数据集的授权范围。

[下载脚本](data/raw/download_data.py) 校验 ZIP 和 CSV，已有两份有效文件时跳过下载与解压。若本地 CSV 与原始哈希不符，脚本停止并保留现场。ZIP 的 SHA-256 为 `D82D28B33780FF1582507FCF08AE764FF648AF459D58234370C551E62AADEAEF`。

## 目录与测试

```text
app/                         Streamlit 看板与 Plotly 交互图
.streamlit/config.toml       看板配色和上传大小配置
data/
  raw/download_data.py       获取和校验原始数据
  examples/                  模拟工况例外表
  processed/                 固定回归基线与质量核验表
demos/                       单文件离线模拟练习
figures/                     E1–E8 中文图表
src/
  energy_analysis.py         原命令兼容入口
  ems_analytics/             核心计算、CLI、图表和 dashboard_data 数据接口
tests/                       数据获取、口径边界、真实数据回归和看板无头测试
runs/                        本地分析输出，不随仓库发布
```

下载真实数据后运行 `python -m pytest -q`，或在已安装包的环境中运行 `python -m unittest discover -s tests`。回归测试使用独立临时目录，对照原始文件及固定 SHA-256 验证 JSON 和 CSV，包含换行、BOM、排序和舍入。无可用中文字体时跳过绘图测试。原始 ZIP、原始 CSV 和清洗大表在本地重建。

核心环境也能运行看板数据接口测试。安装 `.[app,test]` 后可用 `python -m pytest -q tests/test_dashboard.py tests/test_dashboard_app.py` 单独检查 KPI、工单字节、例外对比、非法上传、缺文件引导及 Streamlit AppTest 交互。

## 分析局限性与合规边界声明

- 项目使用公开工业数据和明确标注的模拟数据。企业名称只用于注明数据来源。没有现场排班、产量和工单证据，运行状态与异常原因均需人工复核。
- 筛查使用前后双向窗口，适合历史复盘。部分生产日不做时段判断。缺测日不做完整日电量对账，只有已知读数合计达到正常生产阈值时才保留时段筛查资格。
- 日历和阈值为本案例的分析假设。移峰结果不代表实际节电或已实现收益。功率因数参考值不代表当地结算规则，无功电量差额不能直接作为设备选型容量。
- UCI 字段名为 `CO2(tCO2)`，官网变量表单位却标为 ppm。基线沿用列名按吨汇总。全年只有 8 个离散取值，单位尚需确认，不用于单时段排放判断或正式碳核算。

## English Summary

The Streamlit dashboard and CLI share one Python engine for 35,040 quarter-hour readings from the UCI steel industry dataset. A separate offline simulation illustrates the review rules. A **hypothetical** night-shift schedule reduces the review list from 166 to 159 events while metered energy stays at 959,636.71 kWh. After installing the app dependencies and downloading the data, run `python -m streamlit run app/dashboard.py`.
