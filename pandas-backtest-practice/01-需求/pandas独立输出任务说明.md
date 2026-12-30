# 任务：Pandas 回测独立输出目录

## 目标

1. `pandas_backtest.py` 支持 `--out` 指定独立输出目录，避免覆盖根目录单次报告。
2. `pandas_batch_compare.py` 每组参数输出到独立目录，并在汇总页提供各组报告入口。
3. 独立目录中的报告仍能离线打开，ECharts 正常显示。

## 单次回测

支持：

```powershell
.\.venv\Scripts\python.exe pandas-backtest-practice\03-结果\pandas_backtest.py --out pandas-backtest-practice\03-结果\ma5_ma20