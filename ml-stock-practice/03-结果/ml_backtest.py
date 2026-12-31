# 单股 ML 择时回测（pandas + scikit-learn）

import argparse
import csv
import json
import os
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.preprocessing import StandardScaler

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DEFAULT_CSV = os.path.join(ROOT, "01-需求", "000001_2023_2024.csv")
DEFAULT_OUT = os.path.join(ROOT, "03-结果")


def parse_args():
    p = argparse.ArgumentParser(description="单股 ML 择时回测")
    p.add_argument("--csv", default=DEFAULT_CSV)
    p.add_argument("--cash", type=float, default=100000.0)
    p.add_argument("--out", default=DEFAULT_OUT)
    a = p.parse_args()
    if not (a.cash > 0):
        print("错误：--cash 必须大于 0", flush=True)
        raise SystemExit(1)
    return a


def load_data(csv_path):
    """读取 CSV 并返回 DataFrame。"""
    if not os.path.exists(csv_path):
        print(f"错误：找不到文件 {csv_path}", flush=True)
        raise SystemExit(1)
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        print(f"错误：读取 CSV 失败：{e}", flush=True)
        raise SystemExit(1)
    return df


def build_features(df):
    """构造特征和标签，删除最后 5 行。"""
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.sort_values("date").reset_index(drop=True)

    # 特征（只用 t 日及以前数据）
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_10"] = df["close"].pct_change(10)
    df["ret_20"] = df["close"].pct_change(20)
    ma5 = df["close"].rolling(5).mean()
    ma20 = df["close"].rolling(20).mean()
    df["ma5_dev"] = df["close"] / ma5 - 1
    df["ma20_dev"] = df["close"] / ma20 - 1
    df["vol_20"] = df["close"].pct_change().rolling(20).std()
    df["volume_change"] = df["volume"].pct_change()

    # 标签
    df["future_ret_5"] = df["close"].shift(-5) / df["close"] - 1

    # 删除最后 5 行（避免标签泄露）
    df = df.iloc[:-5].reset_index(drop=True)

    # 删除特征为 NaN 的行
    feature_cols = ["ret_5", "ret_10", "ret_20", "ma5_dev", "ma20_dev", "vol_20", "volume_change"]
    df = df.dropna(subset=feature_cols + ["future_ret_5"]).reset_index(drop=True)

    return df, feature_cols


def calc_buy_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_sell_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_stamp_tax(amount):
    return amount * 0.001


def calc_max_drawdown(equity_curve):
    """计算最大回撤，返回 (max_dd, peak_day, valley_day, peak_value, valley_value)。"""
    if not equity_curve:
        return 0.0, 0, 0, 0.0, 0.0
    peak = None
    cur_peak_day = 0
    max_dd = 0.0
    peak_day = 0
    valley_day = 0
    peak_value = 0.0
    valley_value = 0.0
    for day, eq in equity_curve:
        eq = float(eq)
        if peak is None:
            peak = eq
            cur_peak_day = day
            peak_value = eq
            valley_value = eq
            peak_day = day
            valley_day = day
        else:
            if eq > peak:
                peak = eq
                cur_peak_day = day
            dd = (peak - eq) / peak if peak else 0.0
            if dd > max_dd:
                max_dd = dd
                peak_day = cur_peak_day
                valley_day = day
                peak_value = peak
                valley_value = eq
    return max_dd, peak_day, valley_day, peak_value, valley_value


def run_backtest(y_pred, df_raw, split_idx, n_test, cash0, reverse=False):
    """按 5 交易日调仓回测；reverse=True 时反向持有（预测<0 持有，>0 空仓）。"""
    cash = cash0
    shares = 0
    buy_cost_basis = 0.0
    position = 0
    pending_action = None

    trade_count = 0
    sell_count = 0
    win_count = 0
    loss_count = 0
    draw_count = 0
    profit_sum = 0.0
    loss_sum = 0.0
    trades = []
    equity_curve = []
    rows = []

    for i in range(n_test):
        orig_idx = split_idx + i
        day = orig_idx + 1

        if pending_action == "buy" and i > 0:
            open_price = df_raw["open"].iloc[orig_idx]
            invest = cash * 0.95
            raw_shares = int(invest / open_price)
            buy_shares = (raw_shares // 100) * 100
            if buy_shares >= 100:
                amount = buy_shares * open_price
                fee = calc_buy_fee(amount)
                cash -= amount + fee
                shares = buy_shares
                buy_cost_basis = amount + fee
                position = 1
                trade_count += 1
                trades.append({"day": day, "direction": "BUY", "price": open_price, "shares": buy_shares, "fee": round(fee, 2), "profit": None})
            pending_action = None

        if pending_action == "sell" and i > 0:
            open_price = df_raw["open"].iloc[orig_idx]
            amount = shares * open_price
            commission = calc_sell_fee(amount)
            stamp_tax = calc_stamp_tax(amount)
            fee = commission + stamp_tax
            cash += amount - fee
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
            trades.append({"day": day, "direction": "SELL", "price": open_price, "shares": shares, "fee": round(fee, 2), "profit": round(profit, 2)})
            shares = 0
            buy_cost_basis = 0.0
            position = 0
            pending_action = None

        close_price = df_raw["close"].iloc[orig_idx]
        portfolio_value = cash + shares * close_price
        equity_curve.append((day, portfolio_value))
        rows.append([day, round(portfolio_value, 2), round(cash, 2), shares, round(close_price, 2)])

        if i % 5 == 0:
            pred = y_pred[i]
            desired_long = (pred < 0) if reverse else (pred > 0)
            if position == 0 and desired_long:
                pending_action = "buy"
            elif position == 1 and not desired_long:
                pending_action = "sell"

    final_value = cash + shares * df_raw["close"].iloc[split_idx + n_test - 1]
    total_return = (final_value / cash0 - 1) * 100
    days_n = len(equity_curve)
    annual_return = ((final_value / cash0) ** (252 / days_n) - 1) * 100 if days_n > 0 else 0.0

    import statistics
    returns = [equity_curve[j][1] / equity_curve[j - 1][1] - 1 for j in range(1, len(equity_curve))]
    vol = statistics.pstdev(returns) * (252 ** 0.5) * 100 if returns else 0.0
    sharpe = (annual_return / 100) / (vol / 100) if vol else 0.0

    win_rate = (win_count / sell_count * 100) if sell_count else 0.0
    profit_loss_ratio = (profit_sum / win_count) / (loss_sum / loss_count) if (loss_count and win_count) else None
    pl_text = "—（无亏损交易）" if loss_count == 0 else str(round(profit_loss_ratio, 2))

    max_dd, peak_day, valley_day, peak_value, valley_value = calc_max_drawdown(equity_curve)

    return {
        "final_value": final_value,
        "total_return": total_return,
        "annual_return": annual_return,
        "max_dd": max_dd,
        "peak_day": peak_day,
        "valley_day": valley_day,
        "peak_value": peak_value,
        "valley_value": valley_value,
        "trade_count": trade_count,
        "sell_count": sell_count,
        "win_count": win_count,
        "loss_count": loss_count,
        "draw_count": draw_count,
        "win_rate": win_rate,
        "profit_loss_ratio": profit_loss_ratio,
        "pl_text": pl_text,
        "vol": vol,
        "sharpe": sharpe,
        "equity_curve": equity_curve,
        "trades": trades,
        "rows": rows,
    }


def main():
    args = parse_args()
    df_raw = load_data(args.csv)

    # 构造特征和标签
    df, feature_cols = build_features(df_raw)

    # 按时间顺序切分：前 70% 训练，后 30% 测试
    n = len(df)
    split_idx = int(n * 0.7)
    train_df = df.iloc[:split_idx].reset_index(drop=True)
    test_df = df.iloc[split_idx:].reset_index(drop=True)

    # 测试集在原始数据中的行索引（按日期映射，自动计算，避免与 df 过滤行错位）
    raw_dates = pd.to_datetime(df_raw["date"]).reset_index(drop=True)
    raw_pos = {d: i for i, d in enumerate(raw_dates)}
    test_raw_pos = np.array([raw_pos[d] for d in pd.to_datetime(test_df["date"])])
    test_first_day = int(test_raw_pos[0]) + 1
    test_last_day = int(test_raw_pos[-1]) + 1

    X_train = train_df[feature_cols].values
    y_train = train_df["future_ret_5"].values
    X_test = test_df[feature_cols].values
    y_test = test_df["future_ret_5"].values

    # 标准化：只在训练集 fit
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    # 线性回归
    model = LinearRegression()
    model.fit(X_train_scaled, y_train)
    y_pred_train = model.predict(X_train_scaled)
    y_pred = model.predict(X_test_scaled)

    # 测试集评估
    mse = mean_squared_error(y_test, y_pred)
    mae = mean_absolute_error(y_test, y_pred)
    direction_acc = np.mean((y_pred > 0) == (y_test > 0)) * 100
    train_direction_acc = np.mean((y_pred_train > 0) == (y_train > 0)) * 100

    # IC / RankIC（训练集与测试集）
    train_ic = float(np.corrcoef(y_pred_train, y_train)[0, 1])
    train_rankic = float(pd.Series(y_pred_train).corr(pd.Series(y_train), method="spearman"))
    ic = float(np.corrcoef(y_pred, y_test)[0, 1])
    rankic = float(pd.Series(y_pred).corr(pd.Series(y_test), method="spearman"))

    # 打印模型评估
    print("========== 模型评估 ==========")
    print(f"训练集样本数: {len(train_df)}")
    print(f"测试集样本数: {len(test_df)}")
    print(f"测试集 MSE: {mse:.6f}")
    print(f"测试集 MAE: {mae:.6f}")
    print(f"训练集 方向准确率: {train_direction_acc:.2f}%")
    print(f"测试集 方向准确率: {direction_acc:.2f}%")
    print(f"训练集 IC: {train_ic:.6f}")
    print(f"训练集 RankIC: {train_rankic:.6f}")
    print(f"测试集 IC: {ic:.6f}")
    print(f"测试集 RankIC: {rankic:.6f}")
    print("==============================")

    # 保存预测结果
    os.makedirs(args.out, exist_ok=True)
    pred_df = test_df[["date"]].copy()
    for col in feature_cols:
        pred_df[col] = test_df[col].values
    pred_df["predicted_future_ret_5"] = y_pred
    pred_df["actual_future_ret_5"] = y_test
    pred_path = os.path.join(args.out, "ml_predictions.csv")
    pred_df.to_csv(pred_path, index=False, encoding="utf-8-sig")
    print(f"预测结果已保存: {pred_path}")

    # 回测
    # 测试集在原始数据中的起始索引
    # df 已删除最后 5 行，test_df 对应 df[split_idx:]
    # 原始 df_raw 有 len(df_raw) 行，df 有 len(df_raw)-5 行
    # test set 在 df 中的起始索引 = split_idx
    # 对应原始 df_raw 的索引 = split_idx（因为只删除了尾部 5 行）

    cash = args.cash
    shares = 0
    buy_cost_basis = 0.0
    position = 0  # 0=empty, 1=holding
    pending_action = None  # 'buy' or 'sell' or None

    trade_count = 0
    sell_count = 0
    win_count = 0
    loss_count = 0
    draw_count = 0
    profit_sum = 0.0
    loss_sum = 0.0
    trades = []
    equity_curve = []
    logs = []

    # 测试集对应的原始数据索引
    # df has n rows (after dropping 5), test_df starts at split_idx
    # original df_raw index for test set row i: split_idx + i
    n_test = len(test_df)

    for i in range(n_test):
        orig_idx = split_idx + i
        day = orig_idx + 1  # 1-based

        # 执行挂起的交易（按当日开盘价）
        if pending_action == "buy" and i > 0:
            open_price = df_raw["open"].iloc[orig_idx]
            invest = cash * 0.95
            raw_shares = int(invest / open_price)
            buy_shares = (raw_shares // 100) * 100
            if buy_shares >= 100:
                amount = buy_shares * open_price
                fee = calc_buy_fee(amount)
                cash -= amount + fee
                shares = buy_shares
                buy_cost_basis = amount + fee
                position = 1
                trade_count += 1
                trades.append({"day": day, "direction": "BUY", "price": open_price, "shares": buy_shares, "fee": round(fee, 2), "profit": None})
                logs.append(f"[第{day}天] 买入(预测>0): 价格 {open_price:.2f}，股数 {buy_shares}，费用 {fee:.2f}")
            pending_action = None

        if pending_action == "sell" and i > 0:
            open_price = df_raw["open"].iloc[orig_idx]
            amount = shares * open_price
            commission = calc_sell_fee(amount)
            stamp_tax = calc_stamp_tax(amount)
            fee = commission + stamp_tax
            cash += amount - fee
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
            trades.append({"day": day, "direction": "SELL", "price": open_price, "shares": shares, "fee": round(fee, 2), "profit": round(profit, 2)})
            logs.append(f"[第{day}天] 卖出(预测<=0): 价格 {open_price:.2f}，股数 {shares}，费用 {fee:.2f}，盈亏 {profit:.2f}")
            shares = 0
            buy_cost_basis = 0.0
            position = 0
            pending_action = None

        # 记录当日收盘净值
        close_price = df_raw["close"].iloc[orig_idx]
        portfolio_value = cash + shares * close_price
        equity_curve.append((day, portfolio_value))

        # 调仓决策（每 5 个交易日）
        if i % 5 == 0:
            pred = y_pred[i]
            if position == 0 and pred > 0:
                pending_action = "buy"
            elif position == 1 and pred <= 0:
                pending_action = "sell"

    # 如果还有持仓，按最后一天收盘价计算最终值（不卖出）
    final_value = cash + shares * df_raw["close"].iloc[split_idx + n_test - 1]
    total_return = (final_value / args.cash - 1) * 100
    days_n = len(equity_curve)
    annual_return = ((final_value / args.cash) ** (252 / days_n) - 1) * 100 if days_n > 0 else 0.0

    import statistics
    returns = [equity_curve[j][1] / equity_curve[j - 1][1] - 1 for j in range(1, len(equity_curve))]
    vol = statistics.pstdev(returns) * (252 ** 0.5) * 100 if returns else 0.0
    sharpe = (annual_return / 100) / (vol / 100) if vol else 0.0

    # 基准：买入持有
    bench_start = df_raw["close"].iloc[split_idx]
    bench_end = df_raw["close"].iloc[split_idx + n_test - 1]
    benchmark_return = (bench_end / bench_start - 1) * 100

    excess_return = total_return - benchmark_return

    win_rate = (win_count / sell_count * 100) if sell_count else 0.0
    profit_loss_ratio = (profit_sum / win_count) / (loss_sum / loss_count) if (loss_count and win_count) else None
    pl_text = "—（无亏损交易）" if loss_count == 0 else str(round(profit_loss_ratio, 2))

    max_dd, peak_day, valley_day, peak_value, valley_value = calc_max_drawdown(equity_curve)

    # 最大回撤峰值/谷值换算为原始数据全序列天数，与测试集区间保持同一口径
    def to_raw_day(internal_day):
        j = internal_day - split_idx - 1
        if 0 <= j < len(test_raw_pos):
            return int(test_raw_pos[j]) + 1
        return internal_day

    raw_peak_day = to_raw_day(peak_day)
    raw_valley_day = to_raw_day(valley_day)

    # 打印回测摘要
    print("========== ML 择时回测摘要 ==========")
    print(f"MA策略: ML线性回归 (未来5日收益预测)")
    print(f"初始资金: {args.cash:.0f}")
    print(f"交易天数: {n_test} (测试集)")
    print(f"日期索引：原始数据全序列天数；测试集区间：第{test_first_day}天 ~ 第{test_last_day}天")
    print(f"最终总值: {final_value:.2f}")
    print(f"总收益率: {total_return:.2f}%")
    print(f"年化收益率: {annual_return:.2f}%")
    print(f"最大回撤: {max_dd * 100:.2f}% (第{raw_peak_day}天 ~ 第{raw_valley_day}天)")
    print(f"峰值净值: {peak_value:.2f} (第{raw_peak_day}天)")
    print(f"谷值净值: {valley_value:.2f} (第{raw_valley_day}天)")
    print(f"基准收益: {benchmark_return:.2f}% (买入持有)")
    print(f"超额收益: {excess_return:.2f}%")
    print(f"成交笔数: {trade_count}")
    print(f"完成回合: {sell_count}")
    print(f"盈利次数: {win_count}")
    print(f"亏损次数: {loss_count}")
    print(f"平局次数: {draw_count}")
    print(f"胜率: {win_rate:.2f}%")
    print(f"盈亏比: {pl_text}")
    print(f"波动率: {vol:.2f}%")
    print(f"夏普比率: {sharpe:.2f}")
    print("====================================")

    # 反向策略回测（预测<0 持有，>0 空仓）
    rev = run_backtest(y_pred, df_raw, split_idx, n_test, args.cash, reverse=True)

    def to_raw_day_rev(internal_day):
        j = internal_day - split_idx - 1
        if 0 <= j < len(test_raw_pos):
            return int(test_raw_pos[j]) + 1
        return internal_day

    rev_raw_peak_day = to_raw_day_rev(rev["peak_day"])
    rev_raw_valley_day = to_raw_day_rev(rev["valley_day"])

    print("")
    print("========== 反向策略回测摘要 ==========")
    print(f"规则: 预测 future_ret_5 < 0 持有，> 0 空仓")
    print(f"最终总值: {rev['final_value']:.2f}")
    print(f"总收益率: {rev['total_return']:.2f}%")
    print(f"最大回撤: {rev['max_dd'] * 100:.2f}% (第{rev_raw_peak_day}天 ~ 第{rev_raw_valley_day}天)")
    print(f"成交笔数: {rev['trade_count']}")
    print(f"胜率: {rev['win_rate']:.2f}%")
    print(f"盈亏比: {rev['pl_text']}")

    print("")
    print("========== 收益对比（原策略 vs 反向策略 vs 买入持有） ==========")
    print(f"原策略: {total_return:.2f}%")
    print(f"反向策略: {rev['total_return']:.2f}%")
    print(f"买入持有: {benchmark_return:.2f}%")

    # 保存回测结果 CSV
    os.makedirs(args.out, exist_ok=True)
    backtest_path = os.path.join(args.out, "ml_backtest.csv")
    with open(backtest_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["day", "equity", "cash", "shares", "close"])
        for i, (day, eq) in enumerate(equity_curve):
            orig_idx = split_idx + i
            cash_val = cash if False else None
            w.writerow([day, round(eq, 2), "", "", round(df_raw["close"].iloc[orig_idx], 2)])
    # 重新写入，包含 cash 和 shares 信息（需要重新追踪）
    # 简化：重新计算并写入
    cash2 = args.cash
    shares2 = 0
    buy_basis2 = 0.0
    pos2 = 0
    pending2 = None
    rows_out = []
    for i in range(n_test):
        orig_idx = split_idx + i
        day = orig_idx + 1
        if pending2 == "buy" and i > 0:
            op = df_raw["open"].iloc[orig_idx]
            invest = cash2 * 0.95
            raw = int(invest / op)
            bs = (raw // 100) * 100
            if bs >= 100:
                amt = bs * op
                fee = calc_buy_fee(amt)
                cash2 -= amt + fee
                shares2 = bs
                buy_basis2 = amt + fee
                pos2 = 1
            pending2 = None
        if pending2 == "sell" and i > 0:
            op = df_raw["open"].iloc[orig_idx]
            amt = shares2 * op
            fee = calc_sell_fee(amt) + calc_stamp_tax(amt)
            cash2 += amt - fee
            shares2 = 0
            buy_basis2 = 0.0
            pos2 = 0
            pending2 = None
        cp = df_raw["close"].iloc[orig_idx]
        pv = cash2 + shares2 * cp
        rows_out.append([day, round(pv, 2), round(cash2, 2), shares2, round(cp, 2)])
        if i % 5 == 0:
            pred = y_pred[i]
            if pos2 == 0 and pred > 0:
                pending2 = "buy"
            elif pos2 == 1 and pred <= 0:
                pending2 = "sell"
    with open(backtest_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["day", "equity", "cash", "shares", "close"])
        for row in rows_out:
            w.writerow(row)
    print(f"回测结果已保存: {backtest_path}")

    # 保存交易记录
    trades_path = os.path.join(args.out, "ml_trades.csv")
    with open(trades_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["day", "direction", "price", "shares", "fee", "profit"])
        w.writeheader()
        for t in trades:
            w.writerow(t)
    print(f"交易记录已保存: {trades_path}")


if __name__ == "__main__":
    main()