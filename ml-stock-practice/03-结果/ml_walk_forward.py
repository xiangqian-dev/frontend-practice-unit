# Walk-forward 滚动样本外验证（含诊断与多模型对比）

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import Lasso, LinearRegression, Ridge, LogisticRegression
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
    p = argparse.ArgumentParser(description="Walk-forward 滚动样本外验证（多模型对比）")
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


def run_strategy(hold_seg, df, raw_sorted, test_start, n_test, cash0):
    """按 5 交易日调仓、hold=True 持有/否则空仓、次日开盘成交。返回收益与持仓/交易统计。"""
    cash = cash0
    shares = 0
    buy_cost_basis = 0.0
    position = 0
    pending_action = None
    equity = []
    trade_count = 0
    buy_count = 0
    sell_count = 0
    holding_days = 0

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
                buy_count += 1
                trade_count += 1
            pending_action = None

        if pending_action == "sell" and i > 0:
            open_price = raw_sorted["open"].iloc[raw_pos]
            amount = shares * open_price
            fee = calc_sell_fee(amount) + calc_stamp_tax(amount)
            cash += amount - fee
            shares = 0
            buy_cost_basis = 0.0
            position = 0
            sell_count += 1
            trade_count += 1
            pending_action = None

        if position == 1:
            holding_days += 1

        close_price = raw_sorted["close"].iloc[raw_pos]
        equity.append(cash + shares * close_price)

        if i % 5 == 0:
            hold = bool(hold_seg[i])
            if position == 0 and hold:
                pending_action = "buy"
            elif position == 1 and not hold:
                pending_action = "sell"

    last_raw = int(df["_raw_pos"].iloc[test_start + n_test - 1])
    final_value = cash + shares * raw_sorted["close"].iloc[last_raw]
    return {
        "final_value": final_value,
        "equity": equity,
        "trade_count": trade_count,
        "buy_count": buy_count,
        "sell_count": sell_count,
        "holding_days": holding_days,
    }


def fit_predict(spec, train_df, test_df):
    """在 fold 上拟合并预测。返回 (训练集 score, 测试集 score, 测试集二值预测, y_test)。"""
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
            raise ValueError("训练集只有一个类别，无法拟合 LogisticRegression")
        model.fit(X_train_scaled, y_bin_train)
        proba_train = model.predict_proba(X_train_scaled)
        proba_test = model.predict_proba(X_test_scaled)
        pos_idx = int(np.where(model.classes_ == 1)[0][0])
        y_score_train = proba_train[:, pos_idx]
        y_score = proba_test[:, pos_idx]
        y_pred_binary = y_score > 0.5
    else:
        model.fit(X_train_scaled, y_train)
        y_score_train = model.predict(X_train_scaled)
        y_score = model.predict(X_test_scaled)
        y_pred_binary = y_score > 0
    return y_score_train, y_score, y_pred_binary, y_test


def compute_metrics(y_score, y_pred_binary, y_test):
    ic = float(np.corrcoef(y_score, y_test)[0, 1])
    rankic = float(pd.Series(y_score).corr(pd.Series(y_test), method="spearman"))
    direction_acc = float(np.mean(y_pred_binary == (y_test > 0)) * 100)
    return ic, rankic, direction_acc


def diagnose(rec):
    if rec["trade_count"] == 0 and rec["pred_pos_ratio"] == 0:
        return "信号未触发（预测全<=0），始终空仓，策略收益 0%"
    if rec["trade_count"] == 0:
        return "未触发成交（可能受资金/整手限制）"
    if abs(rec["strategy_return"]) < 1e-9:
        return "曾持仓但净值约等于初始资金"
    return "正常有交易"


def main():
    args = parse_args()
    df_raw = load_data(args.csv)
    df = build_features(df_raw)
    raw_sorted = df_raw.sort_values("date").reset_index(drop=True)
    n = len(df)
    if n <= TRAIN_SIZE + EMBARGO + TEST_SIZE:
        print(f"错误：可用样本 {n} 过少，无法生成完整 walk-forward fold", flush=True)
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
        {"name": "LinearRegression", "kind": "linear", "factory": LinearRegression},
        {"name": "Ridge(alpha=1)", "kind": "linear", "factory": lambda: Ridge(alpha=1.0)},
        {"name": "Ridge(alpha=10)", "kind": "linear", "factory": lambda: Ridge(alpha=10.0)},
        {"name": "Ridge(alpha=100)", "kind": "linear", "factory": lambda: Ridge(alpha=100.0)},
        {"name": "Lasso(alpha=0.001)", "kind": "linear", "factory": lambda: Lasso(alpha=0.001, max_iter=100000)},
        {"name": "LogisticRegression", "kind": "class", "factory": lambda: LogisticRegression(max_iter=1000, random_state=0)},
        {"name": "RandomForestRegressor", "kind": "linear", "factory": lambda: RandomForestRegressor(n_estimators=200, max_depth=4, min_samples_leaf=10, random_state=42)},
        {"name": "RandomForestClassifier", "kind": "class", "factory": lambda: RandomForestClassifier(n_estimators=200, max_depth=4, min_samples_leaf=10, random_state=42)},
    ]

    THRESHOLD_MODES = ["fixed_0_5", "train_median", "train_p60", "train_p40"]
    records = []
    thresh_records = []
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
            y_score_train, y_score, y_pred_binary, y_test = fit_predict(spec, train_df, test_df)
            ic, rankic, direction_acc = compute_metrics(y_score, y_pred_binary, y_test)
            res = run_strategy(y_pred_binary, df, raw_sorted, te_start, len(test_df), args.cash)
            strategy_return = (res["final_value"] / args.cash - 1) * 100
            records.append({
                "model": spec["name"],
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
                "pred_pos_ratio": float(np.mean(y_pred_binary)) * 100,
                "strategy_return": strategy_return,
                "benchmark_return": benchmark_return,
                "excess_return": strategy_return - benchmark_return,
                "holding_days": res["holding_days"],
                "trade_count": res["trade_count"],
                "buy_count": res["buy_count"],
                "sell_count": res["sell_count"],
            })

            # 分类模型：多阈值模式（阈值只用训练集预测概率）
            if spec["kind"] == "class":
                for mode in THRESHOLD_MODES:
                    if mode == "fixed_0_5":
                        thr = 0.5
                    elif mode == "train_median":
                        thr = float(np.median(y_score_train))
                    elif mode == "train_p60":
                        thr = float(np.percentile(y_score_train, 60))
                    elif mode == "train_p40":
                        thr = float(np.percentile(y_score_train, 40))
                    else:
                        raise ValueError(mode)
                    hold_seg = y_score > thr
                    res_t = run_strategy(hold_seg, df, raw_sorted, te_start, len(test_df), args.cash)
                    strat_t = (res_t["final_value"] / args.cash - 1) * 100
                    thresh_records.append({
                        "model": spec["name"],
                        "threshold_mode": mode,
                        "threshold_value": thr,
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
                        "strategy_return": strat_t,
                        "benchmark_return": benchmark_return,
                        "excess_return": strat_t - benchmark_return,
                        "holding_days": res_t["holding_days"],
                        "trade_count": res_t["trade_count"],
                        "buy_count": res_t["buy_count"],
                        "sell_count": res_t["sell_count"],
                        "pred_above_ratio": float(np.mean(hold_seg)) * 100,
                        "rebalance_signal_days": int(sum(1 for i in range(len(test_df)) if i % 5 == 0 and bool(hold_seg[i]))),
                    })

    # 逐 fold 诊断（LinearRegression 主模型）
    print("========== Walk-forward 滚动样本外验证（LinearRegression 逐 fold 诊断） ==========")
    print(f"数据样本数（清理后）：{n}；训练窗口 {TRAIN_SIZE}；测试窗口 {TEST_SIZE}；步长 {STEP}；embargo {EMBARGO}")
    print("")
    linear_records = [r for r in records if r["model"] == "LinearRegression"]
    for r in linear_records:
        print(f"--- Fold {r['fold']} ---")
        print(f"训练区间：第{r['train_start_day']}天 ~ 第{r['train_end_day']}天（样本 {r['train_samples']}；窗口 {TRAIN_SIZE} 剔除尾部 {EMBARGO}）")
        print(f"测试区间：第{r['test_start_day']}天 ~ 第{r['test_end_day']}天（样本 {r['test_samples']}）")
        print(f"IC: {r['ic']:.6f}，RankIC: {r['rankic']:.6f}，方向准确率: {r['direction_acc']:.2f}%")
        print(f"预测>0 比例: {r['pred_pos_ratio']:.2f}%，实际持仓天数: {r['holding_days']}/{r['test_samples']}，交易次数: {r['trade_count']}（买 {r['buy_count']} / 卖 {r['sell_count']}）")
        print(f"策略收益: {r['strategy_return']:.2f}%，买入持有: {r['benchmark_return']:.2f}%，超额: {r['excess_return']:.2f}%")
        print(f"诊断: {diagnose(r)}")
        print("")

    # LinearRegression 汇总与 walk_forward_summary.csv（保留原交付）
    lin = pd.DataFrame(linear_records)
    summary = {
        "fold": "汇总",
        "train_start_day": "",
        "train_end_day": "",
        "test_start_day": "",
        "test_end_day": "",
        "train_samples": "",
        "test_samples": "",
        "ic": float(lin["ic"].mean()),
        "rankic": float(lin["rankic"].mean()),
        "direction_acc": float(lin["direction_acc"].mean()),
        "strategy_return": float(lin["strategy_return"].mean()),
        "benchmark_return": float(lin["benchmark_return"].mean()),
        "excess_return": float(lin["excess_return"].mean()),
        "ic_positive_folds": int((lin["ic"] > 0).sum()),
        "n_folds": len(lin),
    }
    lin_out = pd.concat([lin, pd.DataFrame([summary])], ignore_index=True)
    os.makedirs(args.out, exist_ok=True)
    summary_path = os.path.join(args.out, "walk_forward_summary.csv")
    lin_out.to_csv(summary_path, index=False, encoding="utf-8-sig")
    print("========== LinearRegression 汇总 ==========")
    print(f"fold 数量: {len(lin)}；平均 IC: {summary['ic']:.6f}；平均 RankIC: {summary['rankic']:.6f}；IC > 0 fold 数: {summary['ic_positive_folds']}")
    print(f"平均方向准确率: {summary['direction_acc']:.2f}%；平均策略收益: {summary['strategy_return']:.2f}%；平均买入持有: {summary['benchmark_return']:.2f}%；平均超额: {summary['excess_return']:.2f}%")
    print(f"汇总已保存: {summary_path}")
    print("")

    # 随机森林逐 fold 输出
    print("========== 随机森林逐 fold ==========")
    for name in ["RandomForestRegressor", "RandomForestClassifier"]:
        print(f"--- {name} ---")
        sub = [r for r in records if r["model"] == name]
        for r in sub:
            print(f"Fold {r['fold']}: IC {r['ic']:.6f}，RankIC {r['rankic']:.6f}，方向准确率 {r['direction_acc']:.2f}%，策略收益 {r['strategy_return']:.2f}%（基准 {r['benchmark_return']:.2f}%，超额 {r['excess_return']:.2f}%）")
        print("")

    # 模型对比（每模型汇总）
    print("========== 模型对比（每模型跨 fold 汇总） ==========")
    comp_rows = []
    for spec in models:
        sub = pd.DataFrame([r for r in records if r["model"] == spec["name"]])
        comp_rows.append({
            "model": spec["name"],
            "avg_ic": float(sub["ic"].mean()),
            "avg_rankic": float(sub["rankic"].mean()),
            "avg_direction_acc": float(sub["direction_acc"].mean()),
            "avg_strategy_return": float(sub["strategy_return"].mean()),
            "avg_benchmark_return": float(sub["benchmark_return"].mean()),
            "avg_excess_return": float(sub["excess_return"].mean()),
            "ic_positive_folds": int((sub["ic"] > 0).sum()),
            "n_folds": len(sub),
        })
    comp_df = pd.DataFrame(comp_rows)
    print(comp_df.to_string(index=False))
    print("说明: 分类模型（LogisticRegression/RandomForestClassifier）以预测上涨概率作为 IC/RankIC 评分、概率>0.5 持有；回归模型（Linear/Ridge/Lasso/RandomForestRegressor）用预测收益>0 持有；Lasso 使用 alpha=0.001。")
    print("")

    compare_path = os.path.join(args.out, "walk_forward_model_compare.csv")
    comp_df.to_csv(compare_path, index=False, encoding="utf-8-sig")
    print(f"模型对比已保存: {compare_path}")
    print("")

    # 阈值模式对比（仅分类模型）
    thresh_df = pd.DataFrame(thresh_records)
    print("========== 阈值模式逐 fold（分类模型） ==========")
    for name in ["LogisticRegression", "RandomForestClassifier"]:
        print(f"--- {name} ---")
        sub = thresh_df[thresh_df["model"] == name]
        for _, r in sub.iterrows():
            print(f"Fold {int(r['fold'])} [{r['threshold_mode']}] thr={r['threshold_value']:.4f} pred>thr={r['pred_above_ratio']:.1f}% 调仓日触发{int(r['rebalance_signal_days'])} 持仓{int(r['holding_days'])}/{int(r['test_samples'])} 交易{int(r['trade_count'])} 策略{r['strategy_return']:.2f}% 基准{r['benchmark_return']:.2f}% 超额{r['excess_return']:.2f}%")
        print("")

    thr_agg_rows = []
    for name in ["LogisticRegression", "RandomForestClassifier"]:
        for mode in THRESHOLD_MODES:
            sub = thresh_df[(thresh_df["model"] == name) & (thresh_df["threshold_mode"] == mode)]
            thr_agg_rows.append({
                "model": name,
                "threshold_mode": mode,
                "avg_threshold_value": float(sub["threshold_value"].mean()),
                "avg_ic": float(sub["ic"].mean()),
                "avg_rankic": float(sub["rankic"].mean()),
                "avg_direction_acc": float(sub["direction_acc"].mean()),
                "avg_strategy_return": float(sub["strategy_return"].mean()),
                "avg_benchmark_return": float(sub["benchmark_return"].mean()),
                "avg_excess_return": float(sub["excess_return"].mean()),
                "ic_positive_folds": int((sub["ic"] > 0).sum()),
                "n_folds": len(sub),
                "avg_trade_count": float(sub["trade_count"].mean()),
                "avg_holding_days": float(sub["holding_days"].mean()),
                "avg_pred_above_ratio": float(sub["pred_above_ratio"].mean()),
            })
    thr_agg_df = pd.DataFrame(thr_agg_rows)
    print("========== 阈值模式汇总对比 ==========")
    print(thr_agg_df.to_string(index=False))
    print("说明: 阈值仅用训练集预测概率计算（fixed_0_5=0.5，train_median=中位数，train_p60=60%分位，train_p40=40%分位）；交易规则/费用/切分/embargo/Scaler 未变。")
    print("")
    thr_path = os.path.join(args.out, "walk_forward_threshold_compare.csv")
    thr_agg_df.to_csv(thr_path, index=False, encoding="utf-8-sig")
    print(f"阈值对比已保存: {thr_path}")


if __name__ == "__main__":
    main()