# 双均线参数批量对比（纯 Python 标准库）

import argparse
import csv
import json
import os
import sys

# 复用 03-结果/backtest.py 的单组回测能力
RESULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "03-结果")
RESULT_DIR = os.path.abspath(RESULT_DIR)
if RESULT_DIR not in sys.path:
    sys.path.insert(0, RESULT_DIR)

import backtest  # noqa: E402

DEFAULT_CSV = os.path.join(os.path.dirname(RESULT_DIR), "01-需求", "sample_prices.csv")
DEFAULT_OUT = RESULT_DIR
DEFAULT_PAIRS = "5-10,5-20,10-20,10-30"


def parse_args():
    p = argparse.ArgumentParser(description="双均线参数批量对比")
    p.add_argument("--csv", default=DEFAULT_CSV)
    p.add_argument("--cash", type=float, default=100000.0)
    p.add_argument("--pairs", default=DEFAULT_PAIRS)
    p.add_argument("--out", default=DEFAULT_OUT)
    a = p.parse_args()
    if not (a.cash > 0):
        print("错误：--cash 必须大于 0")
        raise SystemExit(1)
    return a


def parse_pairs(pairs_str):
    pairs = []
    for token in pairs_str.split(","):
        token = token.strip()
        if not token:
            continue
        parts = token.split("-")
        if len(parts) != 2:
            print(f"警告：参数组合 '{token}' 格式非法，跳过")
            continue
        try:
            short = int(parts[0])
            long = int(parts[1])
        except ValueError:
            print(f"警告：参数组合 '{token}' 非数字，跳过")
            continue
        if short >= long:
            print(f"警告：{short}-{long} 短均线必须小于长均线，已跳过")
            continue
        pairs.append((short, long))
    return pairs


def run_one(prices, short, long, cash, out_dir):
    data = backtest.run_backtest(prices, short, long, cash)
    backtest.write_csv_and_json(data, out_dir)
    backtest.write_html_report(data, out_dir)
    return data["metrics"]


def write_summary_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "短均线", "长均线", "最终总值", "总收益率", "年化收益率", "最大回撤", "最大回撤区间",
            "成交笔数", "完成回合", "盈利次数", "亏损次数", "平局次数", "胜率", "盈亏比",
        ])
        for r in rows:
            pl = "—（无亏损交易）" if r["loss_count"] == 0 else str(r["profit_loss_ratio"])
            w.writerow([
                r["short"], r["long"], r["final_value"], r["total_return"], r["annual_return"],
                r["max_drawdown"], f"第{r['max_dd_start']}天 ~ 第{r['max_dd_end']}天",
                r["trade_count"], r["sell_count"], r["win_count"], r["loss_count"],
                r["draw_count"], r["win_rate"], pl,
            ])


def write_summary_html(rows, path):
    # 风格与现有回测报告一致，纯本地，无 CDN
    header = (
        '<tr>'
        '<th>短均线</th><th>长均线</th><th class="right">最终总值</th>'
        '<th class="right">总收益率</th><th class="right">年化收益率</th>'
        '<th class="right">最大回撤</th><th class="center">最大回撤区间</th>'
        '<th class="center">成交笔数</th><th class="center">完成回合</th>'
        '<th class="center">盈利次数</th><th class="center">亏损次数</th>'
        '<th class="center">平局次数</th><th class="right">胜率</th>'
        '<th class="right">盈亏比</th>'
        '</tr>'
    )
    body = ""
    for r in rows:
        pl = "—（无亏损交易）" if r["loss_count"] == 0 else str(r["profit_loss_ratio"])
        body += (
            '<tr>'
            f'<td class="center">{r["short"]}</td>'
            f'<td class="center">{r["long"]}</td>'
            f'<td class="right">{r["final_value"]:.2f}</td>'
            f'<td class="right">{r["total_return"]:.2f}%</td>'
            f'<td class="right">{r["annual_return"]:.2f}%</td>'
            f'<td class="right">{r["max_drawdown"]:.2f}%</td>'
            f'<td class="center">第{r["max_dd_start"]}天 ~ 第{r["max_dd_end"]}天</td>'
            f'<td class="center">{r["trade_count"]}</td>'
            f'<td class="center">{r["sell_count"]}</td>'
            f'<td class="center">{r["win_count"]}</td>'
            f'<td class="center">{r["loss_count"]}</td>'
            f'<td class="center">{r["draw_count"]}</td>'
            f'<td class="right">{r["win_rate"]:.2f}%</td>'
            f'<td class="right">{pl}</td>'
            '</tr>'
        )
    # 高亮：收益最高、回撤最小
    best_return = max(rows, key=lambda r: r["total_return"])
    min_dd = min(rows, key=lambda r: r["max_drawdown"])

    def cls(r):
        c = []
        if r is best_return:
            c.append("highlight")
        if r is min_dd:
            c.append("highlight")
        return ' class="highlight"' if c else ""

    body = ""
    for r in rows:
        pl = "—（无亏损交易）" if r["loss_count"] == 0 else str(r["profit_loss_ratio"])
        c = cls(r)
        body += (
            '<tr' + c + '>'
            f'<td class="center">{r["short"]}</td>'
            f'<td class="center">{r["long"]}</td>'
            f'<td class="right">{r["final_value"]:.2f}</td>'
            f'<td class="right">{r["total_return"]:.2f}%</td>'
            f'<td class="right">{r["annual_return"]:.2f}%</td>'
            f'<td class="right">{r["max_drawdown"]:.2f}%</td>'
            f'<td class="center">第{r["max_dd_start"]}天 ~ 第{r["max_dd_end"]}天</td>'
            f'<td class="center">{r["trade_count"]}</td>'
            f'<td class="center">{r["sell_count"]}</td>'
            f'<td class="center">{r["win_count"]}</td>'
            f'<td class="center">{r["loss_count"]}</td>'
            f'<td class="center">{r["draw_count"]}</td>'
            f'<td class="right">{r["win_rate"]:.2f}%</td>'
            f'<td class="right">{pl}</td>'
            '</tr>'
        )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>双均线参数对比汇总</title>
<style>
  body {{ margin:0; font-family:"Segoe UI",Arial,sans-serif; background:#f5f7fa; color:#1f2937; }}
  .topbar {{ background:#fff; border-bottom:1px solid #e5e7eb; padding:10px 20px; font-size:13px; }}
  .container {{ max-width: 1100px; margin: 0 auto; padding: 24px; }}
  h1 {{ color:#1d4ed8; margin: 0 0 8px 0; }}
  .subtitle {{ color:#6b7280; font-size:13px; margin-bottom:20px; }}
  .tbl-wrap {{ background:#fff; border:1px solid #e5e7eb; border-radius:8px; overflow:auto; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ padding:10px 12px; border-bottom:1px solid #e5e7eb; }}
  th {{ background:#eef4ff; color:#1d4ed8; position:sticky; top:0; }}
  .right {{ text-align:right; }}
  .center {{ text-align:center; }}
  .highlight {{ background:#fffbeb; }}
  .note {{ font-size:12px; color:#9ca3af; margin-top:12px; }}
</style>
</head>
<body>
<div class="topbar">
  <div><b>双均线参数对比汇总</b></div>
  <div>标的：sample_prices.csv · 初始资金：100000 · 参数对比</div>
</div>
<div class="container">
  <div class="subtitle">共运行 {len(rows)} 组有效参数，已高亮收益最高与回撤最小的行</div>
  <div class="tbl-wrap">
    <table>
      <thead>{header}</thead>
      <tbody>{body}</tbody>
    </table>
  </div>
  <div class="note">说明：每组回测结果已分别写入 03-结果/batch_runs/MA{{short}}_MA{{long}}/ 目录，未覆盖根目录下单次报告。</div>
</div>
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    args = parse_args()
    prices = backtest.load_prices(args.csv)
    pairs = parse_pairs(args.pairs)
    if not pairs:
        print("错误：没有有效参数组合可运行")
        raise SystemExit(1)

    os.makedirs(args.out, exist_ok=True)
    batch_root = os.path.join(args.out, "batch_runs")
    os.makedirs(batch_root, exist_ok=True)

    rows = []
    for short, long in pairs:
        run_dir = os.path.join(batch_root, f"MA{short}_MA{long}")
        try:
            m = run_one(prices, short, long, args.cash, run_dir)
        except SystemExit as e:
            print(f"警告：{short}-{long} 运行失败，已跳过：{e}")
            continue
        rows.append({
            "short": short,
            "long": long,
            "final_value": m["final_value"],
            "total_return": m["total_return"],
            "annual_return": m["annual_return"],
            "max_drawdown": m["max_drawdown"],
            "max_dd_start": m["max_dd_start"],
            "max_dd_end": m["max_dd_end"],
            "trade_count": m["trade_count"],
            "sell_count": m["sell_count"],
            "win_count": m["win_count"],
            "loss_count": m["loss_count"],
            "draw_count": m["draw_count"],
            "win_rate": m["win_rate"],
            "profit_loss_ratio": m["profit_loss_ratio"],
        })
        print(
            f"MA{short}/MA{long}: 总值 {m['final_value']:.2f} | 收益 {m['total_return']:.2f}% | "
            f"年化 {m['annual_return']:.2f}% | 回撤 {m['max_drawdown']:.2f}% | "
            f"笔数 {m['trade_count']} | 胜率 {m['win_rate']:.2f}%"
        )

    csv_path = os.path.join(args.out, "参数对比汇总.csv")
    html_path = os.path.join(args.out, "参数对比汇总.html")
    write_summary_csv(rows, csv_path)
    write_summary_html(rows, html_path)

    print("========== 参数对比汇总 ==========")
    for r in rows:
        pl = "—（无亏损交易）" if r["loss_count"] == 0 else str(r["profit_loss_ratio"])
        print(
            f"MA{r['short']}/MA{r['long']}: 总值 {r['final_value']:.2f} | 收益 {r['total_return']:.2f}% | "
            f"年化 {r['annual_return']:.2f}% | 回撤 {r['max_drawdown']:.2f}% (第{r['max_dd_start']}~{r['max_dd_end']}) | "
            f"笔数 {r['trade_count']} | 胜率 {r['win_rate']:.2f}% | 盈亏比 {pl}"
        )
    print(f"汇总CSV: {csv_path}")
    print(f"汇总HTML: {html_path}")
    print("==============================")


if __name__ == "__main__":
    main()
