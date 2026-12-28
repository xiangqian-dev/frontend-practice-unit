# Frontend & Python Practice Unit

这是我使用 HTML、CSS、JavaScript 和 Python 标准库完成的前端与量化回测练习项目集合。

## 项目结构

- `calculator/`：简易计算器
- `lunch-wheel/`：午餐转盘（自定义菜单 + localStorage）
- `my-first-code/`：待办事项 Todo（单页切换、学习笔记、localStorage）
- `pomodoro-dashboard/`：番茄专注仪表盘（SVG 进度、状态切换、Web Audio）
- `quote-card/`：编程灵感卡片（fetch、收藏、剪贴板）
- `csv-backtest-practice/`：CSV 行情双均线回测工作流
  - `01-需求/`：任务说明与原始数据（只读）
  - `02-草稿/`：AI 与实验工作区
  - `03-结果/`：最终脚本、HTML 报告、批量参数对比、单元测试与进度记录
- `python-practice/`：早期均线策略练习

## 技术栈

- HTML5 / CSS3（Flexbox、Grid、响应式、动画）
- JavaScript（DOM、事件、fetch、localStorage、Clipboard、Web Audio）
- Python 标准库（csv、argparse、unittest、HTML 报告生成）
- ECharts（本地离线引入）
- Git / GitHub / GitHub Pages

## 本地运行

- 前端项目：浏览器打开各自 `index.html`，或 VS Code Live Server
- 单次回测：
  ```powershell
  cd csv-backtest-practice
  python 03-结果/backtest.py