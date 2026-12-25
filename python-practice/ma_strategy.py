# 均线金叉/死叉策略 —— 聚宽风格回测报告（纯 Python 标准库）

import argparse
import csv
import json
import os
import random
import statistics

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def generate_prices(days, seed):
    rng = random.Random(seed)
    phases = []
    seg = days // 10
    for k in range(10):
        start = k * seg
        end = (k + 1) * seg if k < 9 else days
        p0 = 10.0 + (k % 3) * 2.0
        p1 = p0 + (3.0 if k % 2 == 0 else -3.0)
        phases.append((start, end, float(p0), float(p1)))
    prices = []
    for start, end, p0, p1 in phases:
        for j in range(start, end):
            t = (j - start) / max(end - start - 1, 1)
            base = p0 + (p1 - p0) * t
            noise = rng.uniform(-0.35, 0.35)
            prices.append(round(base + noise, 2))
    return prices[:days]


def run_backtest(prices, short, long, cash):
    money = cash
    shares = 0
    buy_cost_basis = 0.0
    buy_triggered = False
    trade_count = 0
    sell_count = 0
    win_count = 0
    loss_count = 0
    profit_sum = 0.0
    loss_sum = 0.0
    trades = []
    equity_curve = []
    daily_pnl = []
    daily_positions = []
    buy_markers = []
    sell_markers = []

    peak = cash
    max_drawdown = 0.0
    max_dd_start = 0
    max_dd_end = 0
    cur_peak_day = 0

    for i in range(long, len(prices)):
        window = prices[i - long + 1: i + 1]
        ma_short = sum(window[-short:]) / short
        ma_long = sum(window) / long
        current_price = prices[i]
        day = i + 1
        prev_equity = money + shares * (prices[i - 1] if i > 0 else current_price)

        if ma_short > ma_long and not buy_triggered and shares == 0:
            invest = money * 0.95
            raw_shares = int(invest / current_price)
            buy_shares = (raw_shares // 100) * 100
            if buy_shares >= 100:
                amount = buy_shares * current_price
                fee = max(amount * 0.0003, 5.0)
                money -= amount + fee
                shares = buy_shares
                buy_cost_basis = amount + fee
                buy_triggered = True
                trade_count += 1
                buy_markers.append(day)
                trades.append({"day": day, "direction": "BUY", "price": current_price, "shares": buy_shares, "fee": round(fee, 2), "profit": None})
        elif ma_short < ma_long and shares > 0:
            amount = shares * current_price
            commission = max(amount * 0.0003, 5.0)
            stamp_tax = amount * 0.001
            fee = commission + stamp_tax
            money += amount - fee
            profit = (amount - fee) - buy_cost_basis
            trade_count += 1
            sell_count += 1
            if profit > 0:
                win_count += 1
                profit_sum += profit
            else:
                loss_count += 1
                loss_sum += abs(profit)
            sell_markers.append(day)
            trades.append({"day": day, "direction": "SELL", "price": current_price, "shares": shares, "fee": round(fee, 2), "profit": round(profit, 2)})
            shares = 0
            buy_triggered = False
            buy_cost_basis = 0.0

        portfolio_value = money + shares * current_price
        equity_curve.append({"day": day, "equity": round(portfolio_value, 2)})
        pnl = portfolio_value - prev_equity
        daily_pnl.append({"day": day, "pnl": round(pnl, 2)})
        daily_positions.append({"day": day, "price": current_price, "cash": round(money, 2), "shares": shares, "market_value": round(shares * current_price, 2), "total": round(portfolio_value, 2)})

        if portfolio_value > peak:
            peak = portfolio_value
            cur_peak_day = day
        dd = (peak - portfolio_value) / peak if peak else 0.0
        if dd > max_drawdown:
            max_drawdown = dd
            max_dd_start = cur_peak_day
            max_dd_end = day

    final_value = money + shares * prices[-1]
    total_return = (final_value / cash - 1) * 100
    days_n = len(equity_curve)
    annual_return = ((final_value / cash) ** (252 / days_n) - 1) * 100 if days_n > 0 else 0.0

    returns = [equity_curve[i]["equity"] / equity_curve[i - 1]["equity"] - 1 for i in range(1, len(equity_curve))]
    vol = statistics.pstdev(returns) * (252 ** 0.5) * 100 if returns else 0.0
    sharpe = (annual_return / 100) / (vol / 100) if vol else 0.0

    rng = random.Random(7)
    bp = [10.0]
    for _ in range(len(prices) - 1):
        bp.append(round(bp[-1] * (1 + rng.uniform(-0.015, 0.018)), 2))
    be = [cash * (p / bp[0]) for p in bp]
    bench_aligned = be[long - 1:]
    benchmark_return = (bench_aligned[-1] / bench_aligned[0] - 1) * 100 if bench_aligned else 0.0
    bench_returns = [bench_aligned[i] / bench_aligned[i - 1] - 1 for i in range(1, len(bench_aligned))]
    bench_vol = (statistics.pstdev(bench_returns) * (252 ** 0.5) * 100) if bench_returns else 0.0
    excess_return = total_return - benchmark_return

    win_rate = (win_count / sell_count * 100) if sell_count else 0.0
    profit_loss_ratio = (profit_sum / win_count) / (loss_sum / loss_count) if (loss_count and win_count) else None

    data = {
        "security": "000001.XSHE",
        "short": short,
        "long": long,
        "initial_cash": cash,
        "trading_days": len(prices),
        "equity_curve": equity_curve,
        "daily_pnl": daily_pnl,
        "daily_positions": daily_positions,
        "bench_equity": [{"day": equity_curve[i]["day"], "equity": round(bench_aligned[i], 2)} for i in range(len(equity_curve))],
        "buy_markers": buy_markers,
        "sell_markers": sell_markers,
        "trades": trades,
        "metrics": {
            "final_value": round(final_value, 2),
            "total_return": round(total_return, 2),
            "annual_return": round(annual_return, 2),
            "max_drawdown": round(max_drawdown * 100, 2),
            "max_dd_start": max_dd_start,
            "max_dd_end": max_dd_end,
            "benchmark_return": round(benchmark_return, 2),
            "excess_return": round(excess_return, 2),
            "win_rate": round(win_rate, 2),
            "profit_loss_ratio": (round(profit_loss_ratio, 2) if profit_loss_ratio is not None else None),
            "win_count": win_count,
            "loss_count": loss_count,
            "trade_count": trade_count,
            "sell_count": sell_count,
            "volatility": round(vol, 2),
            "bench_volatility": round(bench_vol, 2),
            "sharpe": round(sharpe, 2),
        },
    }
    return data


def write_outputs(data):
    eq_path = os.path.join(BASE_DIR, "backtest_equity.csv")
    tr_path = os.path.join(BASE_DIR, "backtest_trades.csv")
    json_path = os.path.join(BASE_DIR, "backtest_data.json")
    with open(eq_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["day", "equity"])
        for e in data["equity_curve"]:
            w.writerow([e["day"], e["equity"]])
    with open(tr_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["day", "direction", "price", "shares", "fee", "profit"])
        w.writeheader()
        for t in data["trades"]:
            w.writerow(t)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return eq_path, tr_path, json_path


CSS = """
  body { margin:0; font-family:"Segoe UI",Arial,sans-serif; background:#f5f7fa; color:#1f2937; }
  .topbar { background:#fff; border-bottom:1px solid #e5e7eb; padding:10px 20px; display:flex; gap:20px; font-size:13px; flex-wrap:wrap; }
  .topbar .status { color:#16a34a; font-weight:600; }
  .layout { display:flex; min-height:calc(100vh - 44px); }
  .sidebar { width:180px; background:#fff; border-right:1px solid #e5e7eb; padding:16px; }
  .sidebar a { display:block; padding:8px 10px; color:#374151; text-decoration:none; border-radius:6px; margin-bottom:4px; font-size:13px; cursor:pointer; }
  .sidebar a.active { background:#eef4ff; color:#1d4ed8; font-weight:600; }
  .main { flex:1; padding:16px 20px; }
  .panel { display:none; }
  .panel.active { display:block; }
  .metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin-bottom:16px; }
  .mcard { background:#fff; border:1px solid #e5e7eb; border-radius:8px; padding:10px 12px; }
  .mcard .l { font-size:11px; color:#6b7280; }
  .mcard .v { font-size:16px; font-weight:700; color:#1d4ed8; margin-top:2px; }
  .chart { background:#fff; border:1px solid #e5e7eb; border-radius:8px; padding:12px; height:620px; }
  .tbl-wrap { max-height:420px; overflow:auto; background:#fff; border:1px solid #e5e7eb; border-radius:8px; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th,td { padding:8px 10px; border-bottom:1px solid #e5e7eb; }
  th { background:#eef4ff; color:#1d4ed8; position:sticky; top:0; }
  .badge { padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; }
  .buy { color:#16a34a; background:#dcfce7; }
  .sell { color:#dc2626; background:#fee2e2; }
  .right { text-align:right; }
  .center { text-align:center; }
  .note { font-size:12px; color:#9ca3af; margin-top:8px; }
"""

HTML_HEADER = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>均线策略回测报告</title>
<script src="lib/echarts.min.js"></script>
<style>
{css_block}
</style>
</head>
<body>
<div class="topbar">
  <div><b>均线策略回测</b></div>
  <div>标的：SECURITY_PH</div>
  <div>区间：第1日 ~ 第DAYS_PH日</div>
  <div>初始资金：CASH_PH</div>
  <div>频率：日线</div>
  <div class="status">回测完成</div>
</div>
<div class="layout">
  <div class="sidebar">
    <a class="active" data-tab="overview">收益概述</a>
    <a data-tab="trades">交易详情</a>
    <a data-tab="positions">每日持仓&收益</a>
    <a data-tab="risk">风险分析</a>
  </div>
  <div class="main">
    <div id="overview" class="panel active">
      <div class="metrics" id="m1"></div>
      <div class="chart" id="chart1"></div>
    </div>
    <div id="trades" class="panel">
      <div class="tbl-wrap"><table id="tradeTable"></table></div>
    </div>
    <div id="positions" class="panel">
      <div class="tbl-wrap"><table id="posTable"></table></div>
    </div>
    <div id="risk" class="panel">
      <div class="metrics" id="m2"></div>
      <div class="chart" id="chart2" style="height:360px;"></div>
    </div>
  </div>
</div>
<script>
const data = DATA_JSON_PH;
"""

HTML_FOOTER = """
const dates = data.equity_curve.map(e => 'D'+e.day);
const strat = data.equity_curve.map(e => ((e.equity/100000)-1)*100);
const bench = data.bench_equity.map(e => ((e.equity/100000)-1)*100);
const pnl = data.daily_pnl.map(e => e.pnl);
const tradeVol = data.daily_pnl.map(e => 0);
data.trades.forEach(t => {
  const idx = data.daily_pnl.findIndex(d => d.day === t.day);
  if (idx >= 0) tradeVol[idx] = t.direction==='BUY' ? t.shares : -t.shares;
});

const c1 = echarts.init(document.getElementById('chart1'));
c1.setOption({
  tooltip: { trigger:'axis' },
  legend: { data:['策略收益率','基准收益率','每日盈亏','成交'], top:4 },
  grid: [
    { left:60, right:20, top:40, height:'45%' },
    { left:60, right:20, top:'55%', height:'18%' },
    { left:60, right:20, top:'78%', height:'15%' },
  ],
  xAxis: [
    { type:'category', data:dates, gridIndex:0, boundaryGap:false, axisLabel:{ formatter:v=>'第'+v.slice(1)+'天' } },
    { type:'category', data:dates, gridIndex:1, boundaryGap:false, show:false },
    { type:'category', data:dates, gridIndex:2, boundaryGap:false, show:false },
  ],
  yAxis: [
    { type:'value', gridIndex:0, axisLabel:{ formatter:'{value}%' } },
    { type:'value', gridIndex:1 },
    { type:'value', gridIndex:2 },
  ],
  dataZoom: [ { type:'slider', xAxisIndex:[0,1,2], bottom:8 } ],
  series: [
    { name:'策略收益率', type:'line', xAxisIndex:0, yAxisIndex:0, data:strat, smooth:true, areaStyle:{ color:'rgba(29,78,216,0.12)' }, lineStyle:{ color:'#1d4ed8', width:2 } },
    { name:'基准收益率', type:'line', xAxisIndex:0, yAxisIndex:0, data:bench, lineStyle:{ color:'#e5534b', width:2 } },
    { name:'每日盈亏', type:'bar', xAxisIndex:1, yAxisIndex:1, data:pnl },
    { name:'成交', type:'bar', xAxisIndex:2, yAxisIndex:2, data:tradeVol },
  ]
});

let peak=100000;
const ddSeries = data.equity_curve.map(e => {
  if (e.equity > peak) peak = e.equity;
  return -((peak - e.equity)/peak*100);
});
const c2 = echarts.init(document.getElementById('chart2'));
c2.setOption({
  tooltip: { trigger:'axis' },
  grid: { left:60, right:20, top:30, bottom:40 },
  xAxis: { type:'category', data:dates, boundaryGap:false, axisLabel:{ formatter:v=>'第'+v.slice(1)+'天' } },
  yAxis: { type:'value', axisLabel:{ formatter:'{value}%' } },
  series: [{ name:'回撤', type:'line', data:ddSeries, areaStyle:{ color:'rgba(220,38,38,0.25)' }, lineStyle:{ color:'#dc2626', width:1.5 }, smooth:true }]
});

document.querySelectorAll('.sidebar a').forEach(a => {
  a.addEventListener('click', function(){
    document.querySelectorAll('.sidebar a').forEach(x=>x.classList.remove('active'));
    this.classList.add('active');
    const tab = this.getAttribute('data-tab');
    document.querySelectorAll('.panel').forEach(p=>p.classList.remove('active'));
    document.getElementById(tab).classList.add('active');
    setTimeout(()=>{ c1.resize(); c2.resize(); }, 50);
  });
});
</script>
</body>
</html>
"""


def _items_js(container, items):
    lines = [f"metricCard('{container}', ["]
    for label, value in items:
        lines.append(f"  ['{label}', '{value}'],")
    lines.append("]);")
    return "\n".join(lines)


def generate_report_html(data):
    m = data["metrics"]
    if m["loss_count"] == 0:
        pl_ratio_text = "— (无亏损交易)"
    else:
        pl_ratio_text = str(m["profit_loss_ratio"])

    header = HTML_HEADER.replace("{css_block}", CSS.strip())
    header = header.replace("SECURITY_PH", data["security"])
    header = header.replace("DAYS_PH", str(data["trading_days"]))
    header = header.replace("CASH_PH", f"{data['initial_cash']:.0f}")
    header = header.replace("DATA_JSON_PH", json.dumps(data, ensure_ascii=False))

    m1 = _items_js("m1", [
        ("策略收益", f"{m['total_return']}%"),
        ("策略年化", f"{m['annual_return']}%"),
        ("基准收益", f"{m['benchmark_return']}%"),
        ("超额收益", f"{m['excess_return']}%"),
        ("最大回撤", f"{m['max_drawdown']}%"),
        ("胜率", f"{m['win_rate']}%"),
        ("盈亏比", pl_ratio_text),
        ("交易次数", str(m["trade_count"])),
        ("盈利次数", str(m["win_count"])),
        ("亏损次数", str(m["loss_count"])),
        ("波动率", f"{m['volatility']}%"),
        ("夏普比率", str(m["sharpe"])),
    ])
    m2 = _items_js("m2", [
        ("最大回撤", f"{m['max_drawdown']}%"),
        ("最大回撤区间", f"D{m['max_dd_start']}~D{m['max_dd_end']}"),
        ("策略波动率", f"{m['volatility']}%"),
        ("夏普比率", str(m["sharpe"])),
        ("基准收益率", f"{m['benchmark_return']}%"),
        ("基准波动率", f"{m['bench_volatility']}%"),
    ])

    trade_js_lines = [
        "const tt = document.getElementById('tradeTable');",
        "let h = '<thead><tr><th>天数</th><th>方向</th><th class=\"right\">价格</th><th class=\"right\">股数</th><th class=\"right\">成交额</th><th class=\"right\">费用</th><th class=\"right\">盈亏</th></tr></thead><tbody>';",
        "data.trades.forEach(t => {",
        "  const amt = (t.price*t.shares).toFixed(2);",
        "  const profit = t.profit===null ? '—' : t.profit.toFixed(2);",
        "  const pcolor = t.profit>0?'#dc2626':(t.profit<0?'#16a34a':'#9ca3af');",
        "  h += '<tr><td class=\"center\">'+t.day+'</td><td class=\"center\"><span class=\"badge '+(t.direction==='BUY'?'buy':'sell')+'\">'+t.direction+'</span></td><td class=\"right\">'+t.price.toFixed(2)+'</td><td class=\"right\">'+t.shares+'</td><td class=\"right\">'+amt+'</td><td class=\"right\">'+t.fee.toFixed(2)+'</td><td class=\"right\" style=\"color:'+pcolor+';font-weight:600;\">'+profit+'</td></tr>';",
        "});",
        "h += '</tbody>';",
        "tt.innerHTML = h;",
    ]
    pos_js_lines = [
        "const pt = document.getElementById('posTable');",
        "let ph = '<thead><tr><th>天数</th><th class=\"right\">收盘价</th><th class=\"right\">现金</th><th class=\"right\">持仓股数</th><th class=\"right\">持仓市值</th><th class=\"right\">组合总值</th></tr></thead><tbody>';",
        "data.daily_positions.forEach(p => {",
        "  ph += '<tr><td class=\"center\">'+p.day+'</td><td class=\"right\">'+p.price.toFixed(2)+'</td><td class=\"right\">'+p.cash.toFixed(2)+'</td><td class=\"right\">'+p.shares+'</td><td class=\"right\">'+p.market_value.toFixed(2)+'</td><td class=\"right\">'+p.total.toFixed(2)+'</td></tr>';",
        "});",
        "ph += '</tbody>';",
        "pt.innerHTML = ph;",
    ]

    extra_js = "\n".join([
        "function metricCard(container, items){",
        "  const c = document.getElementById(container);",
        "  items.forEach(([l,v]) => {",
        "    const d = document.createElement('div');",
        "    d.className='mcard';",
        "    d.innerHTML = '<div class=\"l\">'+l+'</div><div class=\"v\">'+v+'</div>';",
        "    c.appendChild(d);",
        "  });",
        "}",
        m1,
        m2,
        "\n".join(trade_js_lines),
        "\n".join(pos_js_lines),
    ])

    html = header + extra_js + HTML_FOOTER
    html_path = os.path.join(BASE_DIR, "backtest_report.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    return html_path


def main():
    parser = argparse.ArgumentParser(description="均线策略本地回测（纯标准库）")
    parser.add_argument("--short", type=int, default=5)
    parser.add_argument("--long", type=int, default=20)
    parser.add_argument("--cash", type=float, default=100000.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--days", type=int, default=300)
    args = parser.parse_args()

    prices = generate_prices(args.days, args.seed)
    data = run_backtest(prices, args.short, args.long, args.cash)
    write_outputs(data)
    report_path = generate_report_html(data)
    m = data["metrics"]
    print("========== 回测摘要 ==========")
    print(f"成交笔数: {m['trade_count']}")
    print(f"完成交易回合: {m['sell_count']}")
    print(f"胜率: {m['win_rate']}%")
    print(f"盈亏比: {m['profit_loss_ratio'] if m['profit_loss_ratio'] is not None else '— (无亏损交易)'}")
    print(f"最大回撤区间: D{m['max_dd_start']} ~ D{m['max_dd_end']}")
    print(f"最终总值: {m['final_value']:.2f}")
    print(f"总收益率: {m['total_return']:.2f}%")
    print(f"基准收益率: {m['benchmark_return']:.2f}%")
    print(f"超额收益: {m['excess_return']:.2f}%")
    print(f"最大回撤: {m['max_drawdown']:.2f}%")
    print(f"报告: {report_path}")
    print("==============================")


if __name__ == "__main__":
    main()
