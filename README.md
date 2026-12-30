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

```text
pandas-backtest-practice/01-需求/000001_2023_2024.csv
- pandas 回测支持 --out 独立输出目录，不同参数结果互不覆盖。
