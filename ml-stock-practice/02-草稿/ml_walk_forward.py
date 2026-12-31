# Walk-forward 滚动样本外验证（复用 ml_backtest 特征/标签/交易规则）

import argparse
import os
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import StandardScaler

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DEFAULT_CSV = os.path.join(ROOT, "01-需求", "000001_2023_2024.csv")
DEFAULT_OUT = os.path.join(ROOT, "03-结果")

TRAIN_SIZE = 250
TEST_SIZE = 60
STEP = 60
EMBARGO = 5
FEATURE_COLS = ["ret_5", "ret_10", "ret_20", "ma5_dev", "ma20_dev", "vol_20", "volume_change"]


def parse_args():
    p = argparse.ArgumentParser(description="Walk-forward 滚动样本外验证")
    p.add_argument("--csv", default=DEFAULT_CSV)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--cash", type=float, default=100000.0)
    a = p.parse_args()
    if not (a.cash > 0):
        print("错误：--cash 必须大于 0", flush=True)
        raise SystemExit(1)
    return a


def load_data(csv_path):
    if not os.path.exists(csv_path):
        print(f"错误：找不到文件 {csv_path}", flush=True)
        raise SystemExit(1)
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        print(f"错误：读取 CSV 失败：{e}", flush=True)
        raise SystemExit(1)
    return df


def build_features(df_raw):
    """构造特征/标签，删除最后 5 行并丢弃首部 NaN；保留 _raw_pos 映射到原始数据行。"""
    df = df_raw.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.sort_values("date").reset_index(drop=True)
    df["_raw_pos"] = np.arange(len(df))  # 原始数据（按日期排序）中的行位置

    df["ret_5"] = df["close"].pct_change(5)
    df["ret_10"] = df["close"].pct_change(10)
    df["ret_20"] = df["close"].pct_change(20)
    ma5 = df["close"].rolling(5).mean()
    ma20 = df["close"].rolling(20).mean()
    df["ma5_dev"] = df["close"] / ma5 - 1
    df["ma20_dev"] = df["close"] / ma20 - 1
    df["vol_20"] = df["close"].pct_change().rolling(20).std()
    df["volume_change"] = df["volume"].pct_change()

    df["future_ret_5"] = df["close"].shift(-5) / df["close"] - 1

    df = df.iloc[:-5].reset_index(drop=True)
    df = df.dropna(subset=FEATURE_COLS + ["future_ret_5"]).reset_index(drop=True)
    return df


def calc_buy_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_sell_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_stamp_tax(amount):
    return amount * 0.001


def run_strategy(y_pred_seg, df, raw_sorted, test_start, n_test, cash0):
    """在测试段按 5 交易日调仓、预测>0 持有、次日开盘成交；返回最终总值与净值序列。"""
    cash = cash0
    shares = 0
    buy_cost_basis = 0.0
    position = 0
    pending_action = None
    equity = []

    for i in range(n_test):
        raw_pos = int(df["_raw_pos"].iloc[test_start + i])

        if pending_action == "buy" and i > 0:
            open_price = raw_sorted["open"].iloc[raw_pos]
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
            pending_action = None

        if pending_action == "sell" and i > 0:
            open_price = raw_sorted["open"].iloc[raw_pos]
            amount = shares * open_price
            fee = calc_sell_fee(amount) + calc_stamp_tax(amount)
            cash += amount - fee
            shares = 0
            buy_cost_basis = 0.0
            position = 0
            pending_action = None

        close_price = raw_sorted["close"].iloc[raw_pos]
        equity.append(cash + shares * close_price)

        if i % 5 == 0:
            pred = y_pred_seg[i]
            if position == 0 and pred > 0:
                pending_action = "buy"
            elif position == 1 and pred <= 0:
                pending_action = "sell"

    last_raw = int(df["_raw_pos"].iloc[test_start + n_test - 1])
    final_value = cash + shares * raw_sorted["close"].iloc[last_raw]
    return final_value, equity


def main():
    args = parse_args()
    df_raw = load_data(args.csv)
    df = build_features(df_raw)
    raw_sorted = df_raw.sort_values("date").reset_index(drop=True)
    n = len(df)
    if n <= TRAIN_SIZE + EMBARGO + TEST_SIZE:
        print(f"错误：可用样本 {n} 过少，无法生成完整 walk-forward fold", flush=True)
        raise SystemExit(1)

    # 生成 fold（测试窗口按步长滚动，训练窗口 250 且尾部 embargo 5）
    folds = []
    test_start = TRAIN_SIZE
    while test_start < n:
        test_end = min(test_start + TEST_SIZE, n)
        train_end = test_start - EMBARGO
        train_start = test_start - TRAIN_SIZE
        if train_start < 0:
            train_start = 0
        if train_end > train_start and test_end > test_start:
            folds.append((train_start, train_end, test_start, test_end))
        test_start += STEP

    if len(folds) < 3:
        print(f"错误：仅生成 {len(folds)} 个 fold（需至少 3 个）", flush=True)
        raise SystemExit(1)

    rows = []
    print("========== Walk-forward 滚动样本外验证 ==========")
    print(f"数据样本数（清理后）：{n}；训练窗口 {TRAIN_SIZE}；测试窗口 {TEST_SIZE}；步长 {STEP}；embargo {EMBARGO}")
    print("")

    for fold_idx, (tr_start, tr_end, te_start, te_end) in enumerate(folds, start=1):
        train_df = df.iloc[tr_start:tr_end]
        test_df = df.iloc[te_start:te_end]

        X_train = train_df[FEATURE_COLS].values
        y_train = train_df["future_ret_5"].values
        X_test = test_df[FEATURE_COLS].values
        y_test = test_df["future_ret_5"].values

        scaler = StandardScaler()
        X_train_scaled = scaler.fit_transform(X_train)
        X_test_scaled = scaler.transform(X_test)

        model = LinearRegression()
        model.fit(X_train_scaled, y_train)
        y_pred = model.predict(X_test_scaled)

        ic = float(np.corrcoef(y_pred, y_test)[0, 1])
        rankic = float(pd.Series(y_pred).corr(pd.Series(y_test), method="spearman"))
        direction_acc = float(np.mean((y_pred > 0) == (y_test > 0)) * 100)

        final_value, _ = run_strategy(y_pred, df, raw_sorted, te_start, len(test_df), args.cash)
        strategy_return = (final_value / args.cash - 1) * 100

        first_raw = int(df["_raw_pos"].iloc[te_start])
        last_raw = int(df["_raw_pos"].iloc[te_end - 1])
        bench_start = raw_sorted.iloc[first_raw]["close"]
        bench_end = raw_sorted.iloc[last_raw]["close"]
        benchmark_return = (bench_end / bench_start - 1) * 100
        excess_return = strategy_return - benchmark_return

        train_start_day = int(df["_raw_pos"].iloc[tr_start]) + 1
        train_end_day = int(df["_raw_pos"].iloc[tr_end - 1]) + 1
        test_start_day = int(df["_raw_pos"].iloc[te_start]) + 1
        test_end_day = int(df["_raw_pos"].iloc[te_end - 1]) + 1

        rows.append({
            "fold": fold_idx,
            "train_start_day": train_start_day,
            "train_end_day": train_end_day,
            "test_start_day": test_start_day,
            "test_end_day": test_end_day,
            "train_samples": len(train_df),
            "test_samples": len(test_df),
            "ic": ic,
            "rankic": rankic,
            "direction_acc": direction_acc,
            "strategy_return": strategy_return,
            "benchmark_return": benchmark_return,
            "excess_return": excess_return,
        })

        print(f"--- Fold {fold_idx} ---")
        print(f"训练区间：第{train_start_day}天 ~ 第{train_end_day}天（样本 {len(train_df)}；窗口 {TRAIN_SIZE} 剔除尾部 {EMBARGO}）")
        print(f"测试区间：第{test_start_day}天 ~ 第{test_end_day}天（样本 {len(test_df)}）")
        print(f"测试集 IC: {ic:.6f}，RankIC: {rankic:.6f}，方向准确率: {direction_acc:.2f}%")
        print(f"策略收益: {strategy_return:.2f}%，买入持有: {benchmark_return:.2f}%，超额: {excess_return:.2f}%")
        print("")

    # 汇总
    ic_arr = np.array([r["ic"] for r in rows])
    rankic_arr = np.array([r["rankic"] for r in rows])
    dir_arr = np.array([r["direction_acc"] for r in rows])
    strat_arr = np.array([r["strategy_return"] for r in rows])
    bench_arr = np.array([r["benchmark_return"] for r in rows])
    excess_arr = np.array([r["excess_return"] for r in rows])
    ic_positive = int(np.sum(ic_arr > 0))

    summary = {
        "fold": "汇总",
        "train_start_day": "",
        "train_end_day": "",
        "test_start_day": "",
        "test_end_day": "",
        "train_samples": "",
        "test_samples": "",
        "ic": float(np.mean(ic_arr)),
        "rankic": float(np.mean(rankic_arr)),
        "direction_acc": float(np.mean(dir_arr)),
        "strategy_return": float(np.mean(strat_arr)),
        "benchmark_return": float(np.mean(bench_arr)),
        "excess_return": float(np.mean(excess_arr)),
        "ic_positive_folds": ic_positive,
        "n_folds": len(rows),
    }
    rows.append(summary)

    print("========== 汇总表（每 fold + 汇总） ==========")
    print(pd.DataFrame(rows).to_string(index=False))
    print(f"fold 数量: {len(rows) - 1}；IC > 0 fold 数: {ic_positive}")
    print("")

    # 写入 CSV（含每 fold 行与汇总行）
    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, "walk_forward_summary.csv")
    out_df = pd.DataFrame(rows)
    out_df.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"汇总已保存: {out_path}")


if __name__ == "__main__":
    main()