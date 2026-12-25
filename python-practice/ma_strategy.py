# 均线金叉/死叉策略 —— 本地可运行版（纯 Python 标准库）
# 保留 5/20 均线金叉买入、死叉卖出逻辑与模拟行情；增加 A 股交易规则与成本。

import csv
import os
import random


# ---------- 策略参数 ----------
SECURITY = "000001.XSHE"   # 示例标的：平安银行
SHORT_WINDOW = 5
LONG_WINDOW = 20
INITIAL_CASH = 100000.0
COMMISSION_RATE = 0.0003
COMMISSION_MIN = 5.0
STAMP_TAX_RATE = 0.001

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EQUITY_CSV = os.path.join(BASE_DIR, "backtest_equity.csv")
TRADES_CSV = os.path.join(BASE_DIR, "backtest_trades.csv")


def generate_sample_prices(n=60, seed=42):
    """生成一段明显先跌后涨（再跌）的模拟收盘价序列，确保触发金叉买入与死叉卖出。"""
    rng = random.Random(seed)
    prices = []
    phases = [
        (0, 20, 10.0, 7.0),   # 下跌
        (20, 40, 7.0, 12.0),  # 上涨
        (40, 60, 12.0, 9.0),  # 下跌
    ]
    for start, end, p0, p1 in phases:
        for j in range(start, end):
            t = (j - start) / (end - start - 1) if end - start > 1 else 0
            base = p0 + (p1 - p0) * t
            noise = rng.uniform(-0.15, 0.15)
            prices.append(round(base + noise, 2))
    return prices[:n]


def mean(values):
    return sum(values) / len(values) if values else 0.0


def calc_commission(amount):
    return max(amount * COMMISSION_RATE, COMMISSION_MIN)


def round_lot(shares):
    """A 股按 100 股整数倍取整。"""
    return (shares // 100) * 100


def run_backtest(prices):
    cash = INITIAL_CASH
    shares = 0
    buy_cost_basis = 0.0  # 买入总成本（含费用），用于计算盈亏
    buy_triggered = False
    trade_count = 0
    sell_count = 0
    win_count = 0
    trades = []
    equity_curve = []

    peak = INITIAL_CASH
    max_drawdown = 0.0

    for i in range(LONG_WINDOW, len(prices)):
        window = prices[i - LONG_WINDOW + 1: i + 1]
        ma_short = mean(window[-SHORT_WINDOW:])
        ma_long = mean(window)
        current_price = prices[i]
        day = i + 1

        # 金叉买入（无持仓时）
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
                trades.append({
                    "day": day,
                    "direction": "BUY",
                    "price": current_price,
                    "shares": buy_shares,
                    "fee": round(fee, 2),
                    "profit": "",
                })
                print(f"[第{day}天] 买入(金叉): 价格 {current_price:.2f}，股数 {buy_shares}，费用 {fee:.2f}")

        # 死叉卖出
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
            trades.append({
                "day": day,
                "direction": "SELL",
                "price": current_price,
                "shares": shares,
                "fee": round(fee, 2),
                "profit": round(profit, 2),
            })
            print(f"[第{day}天] 卖出(死叉): 价格 {current_price:.2f}，股数 {shares}，费用 {fee:.2f}，本次盈亏 {profit:.2f}")
            shares = 0
            buy_triggered = False
            buy_cost_basis = 0.0

        portfolio_value = cash + shares * current_price
        equity_curve.append((day, round(portfolio_value, 2)))
        if portfolio_value > peak:
            peak = portfolio_value
        dd = (peak - portfolio_value) / peak if peak else 0.0
        if dd > max_drawdown:
            max_drawdown = dd

    final_value = cash + shares * prices[-1]
    # 收尾：若仍持仓，按最后价格估值（不计卖出费用）
    total_return = (final_value / INITIAL_CASH - 1) * 100
    win_rate = (win_count / sell_count * 100) if sell_count else 0.0

    # 写 CSV：净值
    with open(EQUITY_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["day", "equity"])
        for day, eq in equity_curve:
            w.writerow([day, eq])

    # 写 CSV：交易记录
    with open(TRADES_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["day", "direction", "price", "shares", "fee", "profit"])
        w.writeheader()
        for t in trades:
            w.writerow(t)

    summary = {
        "final_value": final_value,
        "total_return": total_return,
        "trade_count": trade_count,
        "sell_count": sell_count,
        "win_rate": win_rate,
        "max_drawdown": max_drawdown * 100,
    }
    return summary, trades, equity_curve


def main():
    prices = generate_sample_prices()
    print(f"加载 {len(prices)} 条模拟收盘价\n")
    summary, trades, equity_curve = run_backtest(prices)

    print("\n========== 回测摘要 ==========")
    print(f"最终总值:   {summary['final_value']:.2f}")
    print(f"总收益率:   {summary['total_return']:.2f}%")
    print(f"交易次数:   {summary['trade_count']}")
    print(f"卖出次数:   {summary['sell_count']}")
    print(f"卖出胜率:   {summary['win_rate']:.2f}%")
    print(f"最大回撤:   {summary['max_drawdown']:.2f}%")
    print("==============================")
    print(f"\n净值已写入: {EQUITY_CSV}")
    print(f"交易记录已写入: {TRADES_CSV}")

    print("\n========== 交易明细 ==========")
    if trades:
        print(f"{'天数':>4} {'方向':>4} {'价格':>8} {'股数':>6} {'费用':>8} {'盈亏':>10}")
        for t in trades:
            profit_str = "" if t["profit"] == "" else f"{t['profit']:.2f}"
            print(f"{t['day']:>4} {t['direction']:>4} {t['price']:>8.2f} {t['shares']:>6} {t['fee']:>8.2f} {profit_str:>10}")
    else:
        print("无交易")
    print("==============================")


if __name__ == "__main__":
    main()
