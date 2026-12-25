# 均线金叉/死叉策略 —— 聚宽风格回测报告（纯 Python 标准库）

import csv
import json
import os
import random
import statistics

SECURITY = "000001.XSHE"
SHORT_WINDOW = 5
LONG_WINDOW = 20
INITIAL_CASH = 100000.0
COMMISSION_RATE = 0.0003
COMMISSION_MIN = 5.0
STAMP_TAX_RATE = 0.001
TRADING_DAYS = 300

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EQUITY_CSV = os.path.join(BASE_DIR, "backtest_equity.csv")
TRADES_CSV = os.path.join(BASE_DIR, "backtest_trades.csv")
DATA_JSON = os.path.join(BASE_DIR, "backtest_data.json")
REPORT_HTML = os.path.join(BASE_DIR, "backtest_report.html")


def generate_sample_prices(n=TRADING_DAYS, seed=42):
    rng = random.Random(seed)
    prices = []
    phases = [
        (0, 30, 10.0, 7.0),
        (30, 60, 7.0, 13.0),
        (60, 90, 13.0, 9.0),
        (90, 120, 9.0, 15.0),
        (120, 150, 15.0, 11.0),
        (150, 180, 11.0, 14.0),
        (180, 210, 14.0, 10.0),
        (210, 240, 10.0, 16.0),
        (240, 270, 16.0, 12.0),
        (270, 300, 12.0, 15.0),
    ]
    for start, end, p0, p1 in phases:
        for j in range(start, end):
            t = (j - start) / max(end - start - 1, 1)
            base = p0 + (p1 - p0) * t
            noise = rng.uniform(-0.35, 0.35)
            prices.append(round(base + noise, 2))
    return prices[:n]


def mean(values):
    return sum(values) / len(values) if values else 0.0


def calc_commission(amount):
    return max(amount * COMMISSION_RATE, COMMISSION_MIN)


def round_lot(shares):
    return (shares // 100) * 100


def run_backtest(prices):
    cash = INITIAL_CASH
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

    peak = INITIAL_CASH
    max_drawdown = 0.0
    max_dd_start = 0
    max_dd_end = 0
    cur_peak_day = 0

    for i in range(LONG_WINDOW, len(prices)):
        window = prices[i - LONG_WINDOW + 1: i + 1]
        ma_short = mean(window[-SHORT_WINDOW:])
        ma_long = mean(window)
        current_price = prices[i]
        day = i + 1
        prev_equity = cash + shares * (prices[i - 1] if i > 0 else current_price)

        if ma_short > ma_long and not buy_triggered and shares == 0:
            invest = cash * 0.95
            raw_shares = int(invest / current_price)
            buy_shares = round_lot(raw_shares)
            if buy_shares >= 100:
                amount = buy_shares * current_price
                fee = calc_commission(amount)
                cash -= amount + fee
                shares = buy_shares
                buy_cost_basis = amount + fee
                buy_triggered = True
                trade_count += 1
                buy_markers.append(day)
                trades.append({"day": day, "direction": "BUY", "price": current_price, "shares": buy_shares, "fee": round(fee, 2), "profit": None})
                print(f"[第{day}天] 买入(金叉): 价格 {current_price:.2f}，股数 {buy_shares}")

        elif ma_short < ma_long and shares > 0:
            amount = shares * current_price
            commission = calc_commission(amount)
            stamp_tax = amount * STAMP_TAX_RATE
            fee = commission + stamp_tax
            cash += amount - fee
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
            print(f"[第{day}天] 卖出(死叉): 价格 {current_price:.2f}，股数 {shares}，盈亏 {profit:.2f}")
            shares = 0
            buy_triggered = False
            buy_cost_basis = 0.0

        portfolio_value = cash + shares * current_price
        equity_curve.append({"day": day, "equity": round(portfolio_value, 2)})
        pnl = portfolio_value - prev_equity
        daily_pnl.append({"day": day, "pnl": round(pnl, 2)})
        daily_positions.append({"day": day, "price": current_price, "cash": round(cash, 2), "shares": shares, "market_value": round(shares * current_price, 2), "total": round(portfolio_value, 2)})

        if portfolio_value > peak:
            peak = portfolio_value
            cur_peak_day = day
        dd = (peak - portfolio_value) / peak if peak else 0.0
        if dd > max_drawdown:
            max_drawdown = dd
            max_dd_start = cur_peak_day
            max_dd_end = day

    final_value = cash + shares * prices[-1]
    total_return = (final_value / INITIAL_CASH - 1) * 100
    days = len(equity_curve)
    annual_return = ((final_value / INITIAL_CASH) ** (252 / days) - 1) * 100 if days > 0 else 0.0

    returns = []
    for idx in range(1, len(equity_curve)):
        r = equity_curve[idx]["equity"] / equity_curve[idx - 1]["equity"] - 1
        returns.append(r)
    vol = statistics.pstdev(returns) * (252 ** 0.5) * 100 if returns else 0.0
    sharpe = (annual_return / 100) / (vol / 100) if vol else 0.0

    rng = random.Random(7)
    benchmark_prices = [10.0]
    for _ in range(TRADING_DAYS - 1):
        benchmark_prices.append(round(benchmark_prices[-1] * (1 + rng.uniform(-0.015, 0.018)), 2))
    bench_equity = [INITIAL_CASH * (p / benchmark_prices[0]) for p in benchmark_prices]
    bench_aligned = bench_equity[LONG_WINDOW - 1:]
    benchmark_return = (bench_aligned[-1] / bench_aligned[0] - 1) * 100 if bench_aligned else 0.0
    bench_returns = [bench_aligned[i] / bench_aligned[i - 1] - 1 for i in range(1, len(bench_aligned))]
    bench_vol = (statistics.pstdev(bench_returns) * (252 ** 0.5) * 100) if bench_returns else 0.0
    excess_return = total_return - benchmark_return

    win_rate = (win_count / sell_count * 100) if sell_count else 0.0
    profit_loss_ratio = (profit_sum / loss_sum) if loss_sum else 0.0

    with open(EQUITY_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["day", "equity"])
        for e in equity_curve:
            w.writerow([e["day"], e["equity"]])
    with open(TRADES_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["day", "direction", "price", "shares", "fee", "profit"])
        w.writeheader()
        for t in trades:
            w.writerow(t)

    data = {
        "security": SECURITY,
        "initial_cash": INITIAL_CASH,
        "trading_days": TRADING_DAYS,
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
            "profit_loss_ratio": round(profit_loss_ratio, 2),
            "win_count": win_count,
            "loss_count": loss_count,
            "trade_count": trade_count,
            "volatility": round(vol, 2),
            "bench_volatility": round(bench_vol, 2),
            "sharpe": round(sharpe, 2),
        },
    }
    with open(DATA_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return data["metrics"], trades, data


def generate_report_html(data):
    html = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>均线策略回测报告</title>
<script src="lib/echarts.min.js"></script>
<style>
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
const data = DATA_PH;
const m = data.metrics;
function metricCard(container, items){
  const c = document.getElementById(container);
  items.forEach(([l,v]) => {
    const d = document.createElement('div');
    d.className='mcard';
    d.innerHTML = '<div class="l">'+l+'</div><div class="v">'+v+'</div>';
    c.appendChild(d);
  });
}
metricCard('m1', [
  ["策略收益", m.total_return+"%"],
  ["策略年化", m.annual_return+"%"],
  ["基准收益", m.benchmark_return+"%"],
  ["超额收益", m.excess_return+"%"],
  ["最大回撤", m.max_drawdown+"%"],
  ["胜率", m.win_rate+"%"],
  ["盈亏比", (m.loss_count===0?"— (无亏损交易)":m.profit_loss_ratio)],
  ["交易次数", m.trade_count],
  ["盈利次数", m.win_count],
  ["亏损次数", m.loss_count],
  ["波动率", m.volatility+"%"],
  ["夏普比率", m.sharpe],
]);
metricCard('m2', [
  ["最大回撤", m.max_drawdown+"%"],
  ["最大回撤区间", "D"+m.max_dd_start+"~D"+m.max_dd_end],
  ["策略波动率", m.volatility+"%"],
  ["夏普比率", m.sharpe],
  ["基准收益率", m.benchmark_return+"%"],
  ["基准波动率", m.bench_volatility+"%"],
]);

const tt = document.getElementById('tradeTable');
let h = '<thead><tr><th>天数</th><th>方向</th><th class="right">价格</th><th class="right">股数</th><th class="right">成交额</th><th class="right">费用</th><th class="right">盈亏</th></tr></thead><tbody>';
data.trades.forEach(t => {
  const amt = (t.price*t.shares).toFixed(2);
  const profit = t.profit===null ? '—' : t.profit.toFixed(2);
  const pcolor = t.profit>0?'#dc2626':(t.profit<0?'#16a34a':'#9ca3af');
  h += '<tr><td class="center">'+t.day+'</td><td class="center"><span class="badge '+(t.direction==='BUY'?'buy':'sell')+'">'+t.direction+'</span></td><td class="right">'+t.price.toFixed(2)+'</td><td class="right">'+t.shares+'</td><td class="right">'+amt+'</td><td class="right">'+t.fee.toFixed(2)+'</td><td class="right" style="color:'+pcolor+';font-weight:600;">'+profit+'</td></tr>';
});
h += '</tbody>';
tt.innerHTML = h;

const pt = document.getElementById('posTable');
let ph = '<thead><tr><th>天数</th><th class="right">收盘价</th><th class="right">现金</th><th class="right">持仓股数</th><th class="right">持仓市值</th><th class="right">组合总值</th></tr></thead><tbody>';
data.daily_positions.forEach(p => {
  ph += '<tr><td class="center">'+p.day+'</td><td class="right">'+p.price.toFixed(2)+'</td><td class="right">'+p.cash.toFixed(2)+'</td><td class="right">'+p.shares+'</td><td class="right">'+p.market_value.toFixed(2)+'</td><td class="right">'+p.total.toFixed(2)+'</td></tr>';
});
ph += '</tbody>';
pt.innerHTML = ph;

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
    html = html.replace("SECURITY_PH", data["security"])
    html = html.replace("DAYS_PH", str(data["trading_days"]))
    html = html.replace("CASH_PH", f"{data['initial_cash']:.0f}")
    html = html.replace("DATA_PH", json.dumps(data, ensure_ascii=False))
    with open(REPORT_HTML, "w", encoding="utf-8") as f:
        f.write(html)
    return REPORT_HTML


def main():
    prices = generate_sample_prices()
    print(f"加载 {len(prices)} 条模拟收盘价\n")
    summary, trades, data = run_backtest(prices)
    print("\n========== 回测摘要 ==========")
    for k, v in summary.items():
        print(f"{k}: {v}")
    print("==============================")
    report_path = generate_report_html(data)
    print(f"HTML 报告已生成: {report_path}")


if __name__ == "__main__":
    main()
