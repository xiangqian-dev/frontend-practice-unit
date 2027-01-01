# Frontend & Python Practice Unit

这是我使用 HTML、CSS、JavaScript、Python 标准库以及 pandas 完成的前端与量化回测练习项目集合。

## 项目结构

- `calculator/`：简易计算器
- `lunch-wheel/`：午餐转盘（自定义菜单 + localStorage）
- `my-first-code/`：待办事项 Todo（单页切换、学习笔记、localStorage）
- `pomodoro-dashboard/`：番茄专注仪表盘（SVG 进度、状态切换、Web Audio）
- `quote-card/`：编程灵感卡片（fetch、收藏、剪贴板）
- `csv-backtest-practice/`：纯标准库 CSV 双均线回测工作流
  - `01-需求/`：任务说明与原始 CSV（只读）
  - `02-草稿/`：AI 与实验工作区
  - `03-结果/`：回测报告、批量参数对比、单元测试与进度记录
- `pandas-backtest-practice/`：pandas + 真实日线数据双均线回测工作流
  - `01-需求/`：任务说明与真实行情 CSV（只读）
    - `000001_2023_2024.csv`：平安银行 2023–2024 前复权日线
  - `02-草稿/`：数据抓取与回测实验
  - `03-结果/`：单次回测报告、Pandas 批量参数对比、独立 `pandas_batch_runs/` 与进度记录
- `python-practice/`：早期均线策略练习
- `index.html`：作品集首页
- `.venv/`：本地虚拟环境（已忽略提交）

## 技术栈

- HTML5 / CSS3（Flexbox、Grid、响应式、动画）
- JavaScript（DOM、事件、fetch、localStorage、Clipboard、Web Audio）
- Python 标准库（csv、argparse、unittest、HTML 报告生成）
- pandas / akshare（真实行情数据抓取与回测）
- ECharts（本地离线引入）
- Git / GitHub / GitHub Pages

## 真实数据说明

`pandas-backtest-practice` 使用 `akshare` 腾讯接口 `stock_zh_a_hist_tx` 抓取平安银行 `sz000001` 2023-01-01 至 2024-12-31 前复权日线，保存为本地只读素材：

`pandas-backtest-practice/01-需求/000001_2023_2024.csv`

- pandas 回测支持 `--out` 独立输出目录，不同参数结果互不覆盖。

## 机器学习量化实验

### 单股择时（已收尾）

- 数据：平安银行 `000001`，2023–2024 前复权日线，484 个交易日
- 特征：`ret_5 / ret_10 / ret_20 / ma5_dev / ma20_dev / vol_20 / volume_change`
- 标签：未来 5 日收益率 `close.shift(-5)/close - 1`
- 验证：walk-forward，训练窗口 250、测试窗口 60、步长 60、embargo 5
- 模型：LinearRegression、Ridge、Lasso、LogisticRegression、RandomForestRegressor、RandomForestClassifier
- 结论：
  - 线性/Ridge/Lasso 样本外 IC 多为负，策略平均跑输基准；
  - LogisticRegression 相对稳定，平均 IC +0.051、RankIC +0.144，但仍跑输买入持有；
  - RandomForestRegressor 小样本下相对最好（平均 IC +0.084、RankIC +0.129、方向准确率 56%），但 Fold 2 IC -0.400，折间不稳定；
  - 阈值模式与三档分位数仓位均验证过，仍未能稳定跑赢买入持有；
  - 单股 5 日择时小样本下信号弱，已收尾，不再继续调参。

### 多股截面选股（进行中）

- 数据：5 只股票（平安银行、五粮液、美的集团、海康威视、贵州茅台），2023–2024 前复权日线，共同交易日 459 天
- 规则：每 5 日按预测排序，选前 2 名等权持有，基准为等权持有全部股票
- walk-forward：训练窗口 250、测试窗口 60、步长 60、embargo 5，共 4 folds
- 当前结果：
  - LogisticRegression：平均 RankIC +0.027，IC>0 比例 49.4%，平均组合收益 +4.97%，平均基准 +4.54%，平均超额 +0.43%，最大回撤 12.95%；
  - RandomForestRegressor：平均 RankIC -0.045，平均超额 -1.45%，最大回撤 9.85%；
  - RandomForestClassifier：平均 RankIC -0.037，平均超额 -0.50%，最大回撤 13.60%；
  - Fold 2 下跌行情三个模型均跑赢基准；Fold 3 上涨行情仅 LogisticRegression 跑赢；Fold 4 所有模型 RankIC 显著为负，样本仅 29 天；
  - 平均 RankIC 接近 0，折间符号不稳定，当前 5 只股票、2 年数据不足以证明稳定截面选股能力。
- 下一步：扩股票数量到 10～15 只、延长数据区间，再重做 walk-forward。