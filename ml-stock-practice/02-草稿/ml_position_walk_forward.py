# Walk-forward 分位数仓位回测（三档：0 / 0.5 / 1.0）

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression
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
    p = argparse.ArgumentParser(description="Walk-forward 分位数仓位回测")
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
    df["_raw_pos"] = np.arange(len(df))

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


def fit_predict(spec, train_df, test_df):
    """返回 (训练集预测值, 测试集预测值, y_test)。分类用预测上涨概率。"""
    X_train = train_df[FEATURE_COLS].values
    y_train = train_df["future_ret_5"].values
    X_test = test_df[FEATURE_COLS].values
    y_test = test_df["future_ret_5"].values

    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    model = spec["factory"]()
    if spec["kind"] == "class":
        y_bin_train = (y_train > 0).astype(int)
        if len(np.unique(y_bin_train)) < 2:
            raise ValueError("训练集只有一个类别，无法拟合分类模型")
        model.fit(X_train_scaled, y_bin_train)
        pos_idx = int(np.where(model.classes_ == 1)[0][0])
        train_pred = model.predict_proba(X_train_scaled)[:, pos_idx]
        test_pred = model.predict_proba(X_test_scaled)[:, pos_idx]
    else:
        model.fit(X_train_scaled, y_train)
        train_pred = model.predict(X_train_scaled)
        test_pred = model.predict(X_test_scaled)
    return train_pred, test_pred, y_test


def run_position_strategy(test_pred, q40, q60, df, raw_sorted, test_start, n_test, cash0):
    """按分位数目标仓位（0/0.5/1.0）、每 5 交易日调仓、次日开盘成交。"""
    cash = cash0
    shares = 0
    current_target = 0.0
    pending_exec = False
    pending_target = 0.0
    trades = 0
    buy_count = 0
    sell_count = 0
    target_positions = []
    holding_ratios = []

    for i in range(n_test):
        raw_pos = int(df["_raw_pos"].iloc[test_start + i])

        # 上一调仓日的目标在次日开盘执行
        if pending_exec and i > 0:
            open_price = raw_sorted["open"].iloc[raw_pos]
            total_assets = cash + shares * open_price
            target_mv = total_assets * pending_target
            current_mv = shares * open_price
            diff = target_mv - current_mv
            if diff > 1e-9:
                raw_shares = int(diff / open_price)
                buy_shares = (raw_shares // 100) * 100
                while buy_shares > 0:
                    cost = buy_shares * open_price
                    fee = calc_buy_fee(cost)
                    if cost + fee <= cash:
                        break
                    buy_shares -= 100
                if buy_shares > 0:
                    cost = buy_shares * open_price
                    fee = calc_buy_fee(cost)
                    cash -= cost + fee
                    shares += buy_shares
                    trades += 1
                    buy_count += 1
            elif diff < -1e-9:
                raw_shares = int(-diff / open_price)
                sell_shares = (raw_shares // 100) * 100
                sell_shares = min(sell_shares, shares)
                sell_shares = (sell_shares // 100) * 100
                if sell_shares > 0:
                    cost = sell_shares * open_price
                    fee = calc_sell_fee(cost) + calc_stamp_tax(cost)
                    cash += cost - fee
                    shares -= sell_shares
                    trades += 1
                    sell_count += 1
            pending_exec = False
            pending_target = 0.0

        # 调仓日：按该日预测值与训练集分位数确定目标仓位
        if i % 5 == 0:
            if test_pred[i] < q40:
                current_target = 0.0
            elif test_pred[i] <= q60:
                current_target = 0.5
            else:
                current_target = 1.0
            pending_target = current_target
            pending_exec = True

        target_positions.append(current_target)
        close_price = raw_sorted["close"].iloc[raw_pos]
        portfolio = cash + shares * close_price
        holding_ratios.append((shares * close_price / portfolio) if portfolio > 0 else 0.0)

    last_raw = int(df["_raw_pos"].iloc[test_start + n_test - 1])
    final_value = cash + shares * raw_sorted["close"].iloc[last_raw]
    return {
        "final_value": final_value,
        "trade_count": trades,
        "buy_count": buy_count,
        "sell_count": sell_count,
        "avg_target_position": float(np.mean(target_positions)),
        "avg_holding_ratio": float(np.mean(holding_ratios)),
    }


def main():
    args = parse_args()
    df_raw = load_data(args.csv)
    df = build_features(df_raw)
    raw_sorted = df_raw.sort_values("date").reset_index(drop=True)
    n = len(df)
    if n <= TRAIN_SIZE + EMBARGO + TEST_SIZE:
        print(f"错误：可用样本 {n} 过少", flush=True)
        raise SystemExit(1)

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

    models = [
        {"name": "RandomForestRegressor", "kind": "linear",
         "factory": lambda: RandomForestRegressor(n_estimators=200, max_depth=4, min_samples_leaf=10, random_state=42)},
        {"name": "RandomForestClassifier", "kind": "class",
         "factory": lambda: RandomForestClassifier(n_estimators=200, max_depth=4, min_samples_leaf=10, random_state=42)},
        {"name": "LogisticRegression", "kind": "class",
         "factory": lambda: LogisticRegression(max_iter=1000, random_state=0)},
    ]

    rows = []
    for fold_idx, (tr_start, tr_end, te_start, te_end) in enumerate(folds, start=1):
        train_df = df.iloc[tr_start:tr_end]
        test_df = df.iloc[te_start:te_end]
        train_start_day = int(df["_raw_pos"].iloc[tr_start]) + 1
        train_end_day = int(df["_raw_pos"].iloc[tr_end - 1]) + 1
        test_start_day = int(df["_raw_pos"].iloc[te_start]) + 1
        test_end_day = int(df["_raw_pos"].iloc[te_end - 1]) + 1

        first_raw = int(df["_raw_pos"].iloc[te_start])
        last_raw = int(df["_raw_pos"].iloc[te_end - 1])
        bench_start = raw_sorted.iloc[first_raw]["close"]
        bench_end = raw_sorted.iloc[last_raw]["close"]
        benchmark_return = (bench_end / bench_start - 1) * 100

        for spec in models:
            train_pred, test_pred, y_test = fit_predict(spec, train_df, test_df)
            q40 = float(np.percentile(train_pred, 40))
            q60 = float(np.percentile(train_pred, 60))

            res = run_position_strategy(test_pred, q40, q60, df, raw_sorted, te_start, len(test_df), args.cash)
            strategy_return = (res["final_value"] / args.cash - 1) * 100

            ic = float(np.corrcoef(test_pred, y_test)[0, 1])
            rankic = float(pd.Series(test_pred).corr(pd.Series(y_test), method="spearman"))
            if spec["kind"] == "class":
                direction_pred = test_pred > 0.5
            else:
                direction_pred = test_pred > 0
            direction_acc = float(np.mean(direction_pred == (y_test > 0)) * 100)

            rows.append({
                "fold": fold_idx,
                "model": spec["name"],
                "train_start_day": train_start_day,
                "train_end_day": train_end_day,
                "test_start_day": test_start_day,
                "test_end_day": test_end_day,
                "q40": q40,
                "q60": q60,
                "avg_target_position": res["avg_target_position"],
                "avg_holding_ratio": res["avg_holding_ratio"],
                "trade_count": res["trade_count"],
                "buy_count": res["buy_count"],
                "sell_count": res["sell_count"],
                "strategy_return": strategy_return,
                "benchmark_return": benchmark_return,
                "excess_return": strategy_return - benchmark_return,
                "ic": ic,
                "rankic": rankic,
                "direction_acc": direction_acc,
            })

    per_fold_df = pd.DataFrame(rows)
    print("========== Walk-forward 分位数仓位回测（逐 fold） ==========")
    print(f"数据样本数（清理后）：{n}；训练窗口 {TRAIN_SIZE}；测试窗口 {TEST_SIZE}；步长 {STEP}；embargo {EMBARGO}")
    print("仓位规则：预测<q40 持仓0，q40<=预测<=q60 持仓0.5，预测>q60 持仓1.0；q40/q60 仅用训练集预测值计算；每5日调仓、次日开盘执行。")
    print("")
    print(per_fold_df.to_string(index=False))
    print("")

    # 每个模型汇总
    summary_rows = []
    for spec in models:
        sub = per_fold_df[per_fold_df["model"] == spec["name"]]
        summary_rows.append({
            "model": spec["name"],
            "avg_ic": float(sub["ic"].mean()),
            "avg_rankic": float(sub["rankic"].mean()),
            "avg_direction_acc": float(sub["direction_acc"].mean()),
            "avg_strategy_return": float(sub["strategy_return"].mean()),
            "avg_benchmark_return": float(sub["benchmark_return"].mean()),
            "avg_excess_return": float(sub["excess_return"].mean()),
            "avg_holding_ratio": float(sub["avg_holding_ratio"].mean()),
            "avg_trade_count": float(sub["trade_count"].mean()),
            "ic_positive_folds": int((sub["ic"] > 0).sum()),
            "n_folds": len(sub),
        })
    summary_df = pd.DataFrame(summary_rows)
    print("========== 模型汇总（跨 fold） ==========")
    print(summary_df.to_string(index=False))
    print("")

    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, "walk_forward_position_compare.csv")
    summary_df.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"汇总已保存: {out_path}")


if __name__ == "__main__":
    main()