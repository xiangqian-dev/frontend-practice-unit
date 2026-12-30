# 双均线 CSV 回测（pandas + 真实日线数据）

import argparse
import csv
import json
import os
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DEFAULT_CSV = os.path.join(ROOT, "01-需求", "000001_2023_2024.csv")
DEFAULT_OUT = os.path.join(ROOT, "03-结果")


def parse_args():
    p = argparse.ArgumentParser(description="本地 CSV 双均线回测（pandas）")
    p.add_argument("--csv", default=DEFAULT_CSV)
    p.add_argument("--short", type=int, default=5)
    p.add_argument("--long", type=int, default=20)
    p.add_argument("--cash", type=float, default=100000.0)
    p.add_argument("--out", default=DEFAULT_OUT)
    a = p.parse_args()
    if not (a.short < a.long):
        print("错误：--short 必须小于 --long", flush=True)
        raise SystemExit(1)
    if not (a.cash > 0):
        print("错误：--cash 必须大于 0", flush=True)
        raise SystemExit(1)
    return a


def load_prices(csv_path):
    """使用 pandas 读取 CSV，返回 (prices_list, trading_days_count)。"""
    if not os.path.exists(csv_path):
        print(f"错误：找不到文件 {csv_path}", flush=True)
        raise SystemExit(1)
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        print(f"错误：读取 CSV 失败：{e}", flush=True)
        raise SystemExit(1)

    if "date" not in df.columns or "close" not in df.columns:
        print("错误：CSV 必须包含 date 和 close 列", flush=True)
        raise SystemExit(1)

    # date 转 datetime 并排序
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    df = df.sort_values("date").reset_index(drop=True)

    # close 转数值，跳过空值/非法行
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["close"])

    if df.empty:
        print("错误：没有有效行情数据")
        raise SystemExit(1)

    # 实际返回 (day_index, close) 列表，day 使用序号（1-based）
    prices = [(i + 1, float(row["close"])) for i, (_, row) in enumerate(df.iterrows())]
    return prices


def calc_ma(closes, window):
    """计算简单移动平均线。返回从第 window-1 个点开始的 MA 序列。"""
    if window <= 0:
        raise ValueError("MA 窗口必须大于 0")
    if window > len(closes):
        return []
    return [sum(closes[i - window + 1:i + 1]) / window for i in range(window - 1, len(closes))]


def calc_buy_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_sell_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_stamp_tax(amount):
    return amount * 0.001


def calc_buy(money, price):
    invest = money * 0.95
    raw_shares = int(invest / price)
    shares = (raw_shares // 100) * 100
    if shares < 100:
        return None
    amount = shares * price
    fee = calc_buy_fee(amount)
    return {"shares": shares, "amount": amount, "fee": fee, "total_cost": amount + fee}


def calc_sell(shares, price, buy_cost_basis):
    amount = shares * price
    commission = calc_sell_fee(amount)
    stamp_tax = calc_stamp_tax(amount)
    fee = commission + stamp_tax
    money_added = amount - fee
    profit = money_added - buy_cost_basis
    return {"amount": amount, "fee": fee, "money_added": money_added, "profit": profit}


def calc_max_drawdown(equity_curve, initial_cash=0.0, initial_day=0):
    if not equity_curve:
        return 0.0, initial_day, initial_day, float(initial_cash), float(initial_cash)
    peak = None
    cur_peak_day = initial_day
    max_dd = 0.0
    start_day = initial_day
    end_day = initial_day
    peak_value = float(initial_cash)
    valley_value = float(initial_cash)
    for day, eq in equity_curve:
        eq = float(eq)
        if peak is None:
            peak = eq
            cur_peak_day = day
            peak_value = eq
            valley_value = eq
            start_day = day
            end_day = day
        else:
            if eq > peak:
                peak = eq
                cur_peak_day = day
            dd = (peak - eq) / peak if peak else 0.0
            if dd > max_dd:
                max_dd = dd
                start_day = cur_peak_day
                end_day = day
                peak_value = peak
                valley_value = eq
    return max_dd, start_day, end_day, peak_value, valley_value


def calc_ma_rolling(closes, window):
    """使用 pandas rolling 计算移动平均线。返回 pandas Series，数据不足窗口时为 NaN。"""
    s = pd.Series(closes, dtype=float)
    return s.rolling(window=window).mean()


def validate_params(short, long, cash, num_prices):
    """校验回测参数，返回 None 或抛出 ValueError（中文消息）。"""
    if not (short < long):
        raise ValueError("错误：--short 必须小于 --long")
    if not (cash > 0):
        raise ValueError("错误：--cash 必须大于 0")
    if num_prices <= long:
        raise ValueError(f"错误：数据天数 {num_prices} 必须大于 long 窗口 {long}")
    return True


def run_backtest(prices, short, long, cash, security="000001_2023_2024.csv"):
    money = cash
    shares = 0
    buy_cost_basis = 0.0
    buy_triggered = False
    trade_count = 0
    sell_count = 0
    win_count = 0
    loss_count = 0
    draw_count = 0
    profit_sum = 0.0
    loss_sum = 0.0
    trades = []
    equity_curve = []
    daily_pnl = []
    daily_positions = []
    buy_markers = []
    sell_markers = []
    logs = []

    peak = None
    cur_peak_day = None
    max_dd = 0.0
    max_dd_start = 0
    max_dd_end = 0
    max_dd_peak_value = 0.0
    max_dd_valley_value = 0.0

    closes = [p[1] for p in prices]

    # 使用 pandas rolling 计算均线
    short_ma_series = calc_ma_rolling(closes, short)
    long_ma_series = calc_ma_rolling(closes, long)

    for i in range(long, len(prices)):
        ma_short = short_ma_series.iloc[i]
        ma_long = long_ma_series.iloc[i]
        if pd.isna(ma_short) or pd.isna(ma_long):
            continue
        ma_short = float(ma_short)
        ma_long = float(ma_long)

        current_price = closes[i]
        day = prices[i][0]
        prev_equity = money + shares * closes[i - 1]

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
                logs.append(f"[第{day}天] 买入(金叉): 价格 {current_price:.2f}，股数 {buy_shares}，费用 {fee:.2f}")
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
            elif profit < 0:
                loss_count += 1
                loss_sum += abs(profit)
            else:
                draw_count += 1
            sell_markers.append(day)
            logs.append(f"[第{day}天] 卖出(死叉): 价格 {current_price:.2f}，股数 {shares}，费用 {fee:.2f}，盈亏 {profit:.2f}")
            trades.append({"day": day, "direction": "SELL", "price": current_price, "shares": shares, "fee": round(fee, 2), "profit": round(profit, 2)})
            shares = 0
            buy_triggered = False
            buy_cost_basis = 0.0

        portfolio_value = money + shares * current_price
        equity_curve.append({"day": day, "equity": round(portfolio_value, 2)})
        pnl = portfolio_value - prev_equity
        daily_pnl.append({"day": day, "pnl": round(pnl, 2)})
        daily_positions.append({"day": day, "price": current_price, "cash": round(money, 2), "shares": shares, "market_value": round(shares * current_price, 2), "total": round(portfolio_value, 2)})

        if peak is None:
            peak = portfolio_value
            cur_peak_day = day
            max_dd_peak_value = portfolio_value
            max_dd_valley_value = portfolio_value
            max_dd_start = day
            max_dd_end = day
        else:
            if portfolio_value > peak:
                peak = portfolio_value
                cur_peak_day = day
            dd = (peak - portfolio_value) / peak if peak else 0.0
            if dd > max_dd:
                max_dd = dd
                max_dd_start = cur_peak_day
                max_dd_end = day
                max_dd_peak_value = peak
                max_dd_valley_value = portfolio_value

    final_value = money + shares * closes[-1]
    total_return = (final_value / cash - 1) * 100
    days_n = len(equity_curve)
    annual_return = ((final_value / cash) ** (252 / days_n) - 1) * 100 if days_n > 0 else 0.0

    returns = [equity_curve[i]["equity"] / equity_curve[i - 1]["equity"] - 1 for i in range(1, len(equity_curve))]
    vol = (sum((r - (sum(returns) / len(returns))) ** 2 for r in returns) / len(returns)) ** 0.5 * (252 ** 0.5) * 100 if returns else 0.0
    # 使用 statistics 更准确
    import statistics
    vol = statistics.pstdev(returns) * (252 ** 0.5) * 100 if returns else 0.0
    sharpe = (annual_return / 100) / (vol / 100) if vol else 0.0

    bench_equity = [cash * (c / closes[0]) for c in closes]
    bench_aligned = bench_equity[long - 1:]  # 对齐：从 long-1 开始（rolling 首个有效值）
    # 但 equity_curve 从 index long 开始，bench 需要对齐到 equity_curve 的长度
    # equity_curve 有 len(prices) - long 个点 (indices long..len-1)
    # bench_aligned 应该对应 indices long..len-1，即 bench_equity[long:]
    bench_aligned = bench_equity[long - 1:]
    benchmark_return = (bench_aligned[-1] / bench_aligned[0] - 1) * 100 if bench_aligned else 0.0
    bench_returns = [bench_aligned[i] / bench_aligned[i - 1] - 1 for i in range(1, len(bench_aligned))]
    bench_vol = (statistics.pstdev(bench_returns) * (252 ** 0.5) * 100) if bench_returns else 0.0
    excess_return = total_return - benchmark_return

    win_rate = (win_count / sell_count * 100) if sell_count else 0.0
    profit_loss_ratio = (profit_sum / win_count) / (loss_sum / loss_count) if (loss_count and win_count) else None

    data = {
        "security": security,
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
        "logs": logs,
        "metrics": {
            "final_value": round(final_value, 2),
            "total_return": round(total_return, 2),
            "annual_return": round(annual_return, 2),
            "max_drawdown": round(max_dd * 100, 2),
            "max_dd_start": max_dd_start,
            "max_dd_end": max_dd_end,
            "max_dd_peak_value": round(max_dd_peak_value, 2),
            "max_dd_valley_value": round(max_dd_valley_value, 2),
            "benchmark_return": round(benchmark_return, 2),
            "excess_return": round(excess_return, 2),
            "win_rate": round(win_rate, 2),
            "profit_loss_ratio": (round(profit_loss_ratio, 2) if profit_loss_ratio is not None else None),
            "win_count": win_count,
            "loss_count": loss_count,
            "draw_count": draw_count,
            "trade_count": trade_count,
            "sell_count": sell_count,
            "volatility": round(vol, 2),
            "bench_volatility": round(bench_vol, 2),
            "sharpe": round(sharpe, 2),
        },
    }
    return data


def write_csv_and_json(data, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    eq_path = os.path.join(out_dir, "backtest_equity.csv")
    tr_path = os.path.join(out_dir, "backtest_trades.csv")
    json_path = os.path.join(out_dir, "backtest_data.json")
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


def write_html_report(data, out_dir):
    # 复用 csv-backtest-practice 的 HTML 模板
    lib_dir = os.path.join(out_dir, "lib")
    os.makedirs(lib_dir, exist_ok=True)
    src_lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "csv-backtest-practice", "03-结果", "lib", "echarts.min.js")
    src_lib = os.path.abspath(src_lib)
    dst_lib = os.path.join(lib_dir, "echarts.min.js")
    if os.path.exists(src_lib) and not os.path.exists(dst_lib):
        import shutil
        shutil.copyfile(src_lib, dst_lib)

    html_path = os.path.join(out_dir, "backtest_report.html")
    m = data["metrics"]
    pl = "—（无亏损交易）" if m["loss_count"] == 0 else str(m["profit_loss_ratio"])

    # 读取 csv-backtest-practice 的 HTML 模板（如果存在）
    template_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "csv-backtest-practice", "03-结果", "backtest_report.html")
    template_path = os.path.abspath(template_path)

    # 为了自包含，直接生成 HTML（基于 csv-backtest-practice 模板结构）
    logs_js = "const lb = document.getElementById('logBox'); lb.textContent = (data.logs || []).join(String.fromCharCode(10));"
    html = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>双均线回测报告 (pandas)</title>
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
  <div><b>双均线回测 (pandas)</b></div>
  <div>标的：SECURITY_PH</div>
  <div>区间：第1日 ~ 第DAYS_PH日</div>
  <div>初始资金：CASH_PH</div>
  <div>参数：MA_SHORT/MA_LONG</div>
  <div>频率：日线</div>
  <div>基准：标的买入持有</div>
  <div class="status">回测完成</div>
</div>
<div class="note" style="margin:8px 0;font-size:12px;color:#9ca3af;">说明：基准收益 = 标的买入持有收益，非沪深300等指数。</div>
<div class="layout">
  <div class="sidebar">
    <a class="active" data-tab="overview">收益概述</a>
    <a data-tab="trades">交易详情</a>
    <a data-tab="positions">每日持仓&收益</a>
    <a data-tab="risk">风险分析</a>
    <a data-tab="logs">日志输出</a>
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
    <div id="logs" class="panel">
      <div class="tbl-wrap" style="max-height:520px;"><pre id="logBox" style="padding:12px;margin:0;font-family:Consolas,monospace;font-size:12px;line-height:1.6;"></pre></div>
    </div>
  </div>
</div>
<script>
const data = DATA_JSON_PH;
function metricCard(container, items){ const c=document.getElementById(container); items.forEach(([l,v])=>{const d=document.createElement('div');d.className='mcard';d.innerHTML='<div class="l">'+l+'</div><div class="v">'+v+'</div>';c.appendChild(d);}); }
metricCard('m1', [
  ['策略收益', 'TR_PH%'],
  ['策略年化', 'AR_PH%'],
  ['基准收益', 'BR_PH%'],
  ['超额收益', 'ER_PH%'],
  ['最大回撤', 'MD_PH%'],
  ['胜率', 'WR_PH%'],
  ['盈亏比', 'PL_PH'],
  ['成交笔数（买+卖）', 'TC_PH'],
  ['完成回合（卖出）', 'SC_PH'],
  ['盈利次数', 'WC_PH'],
  ['亏损次数', 'LC_PH'],
  ['平局次数', 'DC_PH'],
  ['波动率', 'VOL_PH%'],
  ['夏普比率', 'SH_PH'],
]);
metricCard('m2', [
  ['最大回撤', 'MD_PH%'],
  ['最大回撤区间', '第SD_PH天 ~ 第ED_PH天（DSD_PH~DED_PH）'],
  ['峰值日', 'DSD_PH'],
  ['峰值净值', 'PV_PH'],
  ['谷值日', 'DED_PH'],
  ['谷值净值', 'VV_PH'],
  ['策略波动率', 'VOL_PH%'],
  ['夏普比率', 'SH_PH'],
  ['基准收益率', 'BR_PH%'],
  ['基准波动率', 'BV_PH%'],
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
LOGS_JS_PH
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
    html = html.replace("SECURITY_PH", data.get("security", "000001_2023_2024.csv"))
    html = html.replace("DAYS_PH", str(data["trading_days"]))
    html = html.replace("CASH_PH", f"{data['initial_cash']:.0f}")
    html = html.replace("MA_SHORT/MA_LONG", f"MA{data['short']}/MA{data['long']}")
    html = html.replace("DATA_JSON_PH", json.dumps(data, ensure_ascii=False))
    html = html.replace("TR_PH", str(m["total_return"]))
    html = html.replace("AR_PH", str(m["annual_return"]))
    html = html.replace("BR_PH", str(m["benchmark_return"]))
    html = html.replace("ER_PH", str(m["excess_return"]))
    html = html.replace("MD_PH", str(m["max_drawdown"]))
    html = html.replace("WR_PH", str(m["win_rate"]))
    html = html.replace("PL_PH", pl)
    html = html.replace("TC_PH", str(m["trade_count"]))
    html = html.replace("SC_PH", str(m["sell_count"]))
    html = html.replace("WC_PH", str(m["win_count"]))
    html = html.replace("LC_PH", str(m["loss_count"]))
    html = html.replace("DC_PH", str(m["draw_count"]))
    html = html.replace("VOL_PH", str(m["volatility"]))
    html = html.replace("SH_PH", str(m["sharpe"]))
    html = html.replace("SD_PH", str(m["max_dd_start"]))
    html = html.replace("ED_PH", str(m["max_dd_end"]))
    html = html.replace("DSD_PH", str(m["max_dd_start"]))
    html = html.replace("DED_PH", str(m["max_dd_end"]))
    html = html.replace("PV_PH", str(m["max_dd_peak_value"]))
    html = html.replace("VV_PH", str(m["max_dd_valley_value"]))
    html = html.replace("BV_PH", str(m["bench_volatility"]))
    html = html.replace("LOGS_JS_PH", logs_js)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    return html_path


def main():
    args = parse_args()
    prices = load_prices(args.csv)
    try:
        validate_params(args.short, args.long, args.cash, len(prices))
    except ValueError as e:
        print(str(e), flush=True)
        raise SystemExit(1)
    data = run_backtest(prices, args.short, args.long, args.cash, os.path.basename(args.csv))
    write_csv_and_json(data, args.out)
    report_path = write_html_report(data, args.out)
    m = data["metrics"]
    print(f"MA{args.short}/MA{args.long} | 初始资金 {args.cash:.0f} | 交易天数 {len(prices)} | csv {args.csv}")
    print("========== 回测摘要 ==========")
    print(f"最终总值: {m['final_value']:.2f}")
    print(f"总收益率: {m['total_return']:.2f}%")
    print(f"年化收益率: {m['annual_return']:.2f}%")
    print(f"最大回撤: {m['max_drawdown']:.2f}% (第{m['max_dd_start']}天 ~ 第{m['max_dd_end']}天)")
    print(f"峰值日: 第{m['max_dd_start']}天, 峰值净值: {m['max_dd_peak_value']:.2f}")
    print(f"谷值日: 第{m['max_dd_end']}天, 谷值净值: {m['max_dd_valley_value']:.2f}")
    print(f"成交笔数: {m['trade_count']}")
    print(f"完成回合: {m['sell_count']}")
    print(f"盈利次数: {m['win_count']}")
    print(f"亏损次数: {m['loss_count']}")
    print(f"平局次数: {m['draw_count']}")
    print(f"胜率: {m['win_rate']}%")
    pl = "—（无亏损交易）" if m["loss_count"] == 0 else str(m["profit_loss_ratio"])
    print(f"盈亏比: {pl}")
    print(f"报告: {report_path}")
    print("==============================")


if __name__ == "__main__":
    main()
