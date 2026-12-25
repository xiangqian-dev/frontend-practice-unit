# 均线金叉/死叉策略 —— 本地可运行版（纯 Python 标准库）
# 原为聚宽(JQData)回测策略，已改写为本地回测，可在 VS Code 直接运行。

import random


# ---------- 策略参数 ----------
SECURITY = "000001.XSHE"   # 示例标的：平安银行
SHORT_WINDOW = 5
LONG_WINDOW = 20
INITIAL_CASH = 100000.0


def generate_sample_prices(n=60, seed=42):
    """生成一段明显先跌后涨（再跌）的模拟收盘价序列，确保触发金叉买入与死叉卖出。"""
    rng = random.Random(seed)
    prices = []
    # 三段趋势：下跌 -> 上涨 -> 下跌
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


def run_backtest(prices):
    cash = INITIAL_CASH
    shares = 0
    buy_triggered = False
    trade_count = 0
    logs = []

    for i in range(LONG_WINDOW, len(prices)):
        window = prices[i - LONG_WINDOW + 1: i + 1]
        ma_short = mean(window[-SHORT_WINDOW:])
        ma_long = mean(window)
        current_price = prices[i]
        day = i + 1

        # 金叉买入（无持仓时）
        if ma_short > ma_long and not buy_triggered and shares == 0:
            invest = cash * 0.95
            shares = int(invest / current_price)
            cash -= shares * current_price
            buy_triggered = True
            trade_count += 1
            logs.append(f"[第{day}天] 买入信号(金叉): 买入 {SECURITY}，价格 {current_price:.2f}，股数 {shares}")

        # 死叉卖出
        elif ma_short < ma_long and shares > 0:
            cash += shares * current_price
            trade_count += 1
            logs.append(f"[第{day}天] 卖出信号(死叉): 卖出 {SECURITY}，价格 {current_price:.2f}，股数 {shares}")
            shares = 0
            buy_triggered = False

        portfolio_value = cash + shares * current_price
        logs.append(
            f"  [第{day}天] 组合总值: {portfolio_value:.2f}  持仓: {shares}股  "
            f"MA5={ma_short:.2f} MA20={ma_long:.2f}  收盘价={current_price:.2f}"
        )

    final_value = cash + shares * prices[-1]
    total_return = (final_value / INITIAL_CASH - 1) * 100
    logs.append("")
    logs.append("========== 回测结果 ==========")
    logs.append(f"最终组合总值: {final_value:.2f}")
    logs.append(f"总收益率: {total_return:.2f}%")
    logs.append(f"交易次数: {trade_count}")
    logs.append("==============================")
    return logs, trade_count, final_value, total_return


def main():
    prices = generate_sample_prices()
    print(f"加载 {len(prices)} 条模拟收盘价\n")
    logs, trade_count, final_value, total_return = run_backtest(prices)
    for line in logs:
        print(line)


if __name__ == "__main__":
    main()
