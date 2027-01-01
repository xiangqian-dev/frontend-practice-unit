# 多股截面选股 v2（15 只，2018-2024）——walk-forward

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DEFAULT_DATA_DIR = os.path.join(ROOT, "01-需求", "data")
DEFAULT_OUT = os.path.join(ROOT, "03-结果")

TRAIN_SIZE = 500
TEST_SIZE = 120
STEP = 120
EMBARGO = 5
FEATURE_COLS = ["ret_5", "ret_10", "ret_20", "ma5_dev", "ma20_dev", "vol_20", "volume_change"]
TOP_K = 2


def parse_args():
    p = argparse.ArgumentParser(description="多股截面选股 v2 walk-forward（15 只，2018-2024）")
    p.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--cash", type=float, default=100000.0)
    a = p.parse_args()
    if not (a.cash > 0):
        print("错误：--cash 必须大于 0", flush=True)
        raise SystemExit(1)
    return a


def calc_buy_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_sell_fee(amount):
    return max(amount * 0.0003, 5.0)


def calc_stamp_tax(amount):
    return amount * 0.001


def build_features(df_raw):
    """构造特征/标签，删除最后 5 行并丢弃首部 NaN。"""
    df = df_raw.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.sort_values("date").reset_index(drop=True)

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


def list_price_files(data_dir):
    """列出数据目录下的价格 CSV（排除 stocks.csv 股票列表）。"""
    files = sorted(
        f for f in os.listdir(data_dir)
        if f.lower().endswith(".csv") and os.path.splitext(f)[0].lower() != "stocks"
    )
    if not files:
        print(f"错误：{data_dir} 中没有价格 CSV 文件", flush=True)
        raise SystemExit(1)
    return files


def load_panel(data_dir):
    """读取各股 CSV、构造特征/标签，按 date 内连接对齐，返回面板与股票列表。"""
    files = list_price_files(data_dir)
    frames = []
    symbols = []
    for fn in files:
        symbol = os.path.splitext(fn)[0]
        path = os.path.join(data_dir, fn)
        try:
            d = pd.read_csv(path)
        except Exception as e:
            print(f"警告：读取 {fn} 失败：{e}，已跳过", flush=True)
            continue
        if "date" not in d.columns or "close" not in d.columns or "open" not in d.columns:
            print(f"警告：{fn} 缺少 date/open/close 列，已跳过", flush=True)
            continue
        try:
            d = build_features(d)
        except Exception as e:
            print(f"警告：构造 {fn} 特征失败：{e}，已跳过", flush=True)
            continue
        if d.empty:
            print(f"警告：{fn} 清理后无可用样本，已跳过", flush=True)
            continue
        d["symbol"] = symbol
        keep = ["date", "symbol", "open", "close"] + FEATURE_COLS + ["future_ret_5"]
        frames.append(d[keep])
        symbols.append(symbol)

    if len(symbols) < 2:
        print(f"错误：可用股票仅 {len(symbols)} 只，少于 2 只，无法进行截面选股", flush=True)
        raise SystemExit(1)

    panel = pd.concat(frames, ignore_index=True)
    panel["date"] = pd.to_datetime(panel["date"], errors="coerce")
    panel = panel.dropna(subset=["date"]).reset_index(drop=True)

    n_syms = len(symbols)
    date_counts = panel.groupby("date")["symbol"].nunique()
    common_dates = sorted(date_counts[date_counts == n_syms].index.tolist())
    if len(common_dates) < TRAIN_SIZE + EMBARGO + TEST_SIZE:
        print(
            f"错误：共同交易日仅 {len(common_dates)} 天，"
            f"不足 walk-forward（需至少 {TRAIN_SIZE + EMBARGO + TEST_SIZE} 天）",
            flush=True,
        )
        raise SystemExit(1)
    panel = panel[panel["date"].isin(common_dates)].reset_index(drop=True)
    print(f"数据文件 {len(files)} 个；可用股票 {len(symbols)} 只；共同交易日 {len(common_dates)} 天")
    return panel, symbols, common_dates


def make_folds(n):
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
    return folds


def fit_predict(factory, kind, train_df, test_df):
    """在 fold 上拟合并预测测试集；分类用上涨概率，回归用预测收益。"""
    X_train = train_df[FEATURE_COLS].values
    y_train = train_df["future_ret_5"].values
    X_test = test_df[FEATURE_COLS].values

    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    model = factory()
    if kind == "class":
        y_bin_train = (y_train > 0).astype(int)
        if len(np.unique(y_bin_train)) < 2:
            return None
        model.fit(X_train_scaled, y_bin_train)
        return model.predict_proba(X_test_scaled)[:, 1]

    model.fit(X_train_scaled, y_train)
    return model.predict(X_test_scaled)


def run_portfolio(test_pred_by_date, open_prices, close_prices, test_dates, cash0, top_k=2):
    """按调仓日选 top_k 等权持有，次日开盘执行；返回最终值/权益/交易/换手统计。"""
    cash = cash0
    shares = {s: 0 for s in open_prices}
    pending_target = None
    pending_exec = False
    trades = 0
    rebalance_count = 0
    traded_value = 0.0
    equity = []

    for i, d in enumerate(test_dates):
        # 上一调仓日的目标在次日开盘执行
        if pending_exec and i > 0:
            open_px = {s: float(open_prices[s].loc[d]) for s in open_prices}

            # 卖出非目标股票
            for s in list(shares.keys()):
                if s not in pending_target and shares[s] > 0:
                    amount = shares[s] * open_px[s]
                    fee = calc_sell_fee(amount) + calc_stamp_tax(amount)
                    cash += amount - fee
                    traded_value += amount
                    shares[s] = 0
                    trades += 1

            # 目标股票等权调整
            total_assets = cash + sum(shares[s] * open_px[s] for s in open_px)
            invest = total_assets * 0.95
            per = invest / len(pending_target)
            for s in pending_target:
                cur_shares = shares.get(s, 0)
                cur_mv = cur_shares * open_px[s]
                if per > cur_mv:
                    diff = per - cur_mv
                    raw = int(diff / open_px[s])
                    buy = (raw // 100) * 100
                    while buy > 0:
                        cost = buy * open_px[s]
                        fee = calc_buy_fee(cost)
                        if cost + fee <= cash:
                            break
                        buy -= 100
                    if buy > 0:
                        cost = buy * open_px[s]
                        fee = calc_buy_fee(cost)
                        cash -= cost + fee
                        shares[s] = shares.get(s, 0) + buy
                        traded_value += cost
                        trades += 1
                elif per < cur_mv:
                    diff = cur_mv - per
                    raw = int(diff / open_px[s])
                    sell = (raw // 100) * 100
                    sell = min(sell, shares.get(s, 0))
                    sell = (sell // 100) * 100
                    if sell > 0:
                        amount = sell * open_px[s]
                        fee = calc_sell_fee(amount) + calc_stamp_tax(amount)
                        cash += amount - fee
                        traded_value += amount
                        shares[s] -= sell
                        trades += 1

            pending_exec = False
            pending_target = None

        # 调仓日：按预测降序选 top_k
        if i % 5 == 0:
            preds = test_pred_by_date[d]
            ranked = sorted(preds.items(), key=lambda x: x[1], reverse=True)
            pending_target = [s for s, _ in ranked[:top_k]]
            pending_exec = True
            rebalance_count += 1

        # 按收盘市值计权
        close_px = {s: float(close_prices[s].loc[d]) for s in close_prices}
        value = cash + sum(shares[s] * close_px[s] for s in shares)
        equity.append(value)

    last_d = test_dates[-1]
    last_close = {s: float(close_prices[s].loc[last_d]) for s in close_prices}
    final_value = cash + sum(shares[s] * last_close[s] for s in shares)
    avg_turnover = traded_value / cash0 / max(rebalance_count, 1)
    return final_value, equity, trades, rebalance_count, traded_value, avg_turnover


def calc_max_dd(equity):
    if not equity:
        return 0.0
    peak = equity[0]
    max_dd = 0.0
    for e in equity:
        if e > peak:
            peak = e
        dd = (peak - e) / peak if peak else 0.0
        if dd > max_dd:
            max_dd = dd
    return max_dd


def main():
    args = parse_args()
    data_dir = args.data_dir
    if not os.path.isdir(data_dir):
        print(f"错误：数据目录不存在 {data_dir}", flush=True)
        raise SystemExit(1)

    panel, symbols, common_dates = load_panel(data_dir)
    n_dates = len(common_dates)
    folds = make_folds(n_dates)
    print(f"walk-forward fold 数: {len(folds)}")
    print(f"训练窗口 {TRAIN_SIZE}；测试窗口 {TEST_SIZE}；步长 {STEP}；embargo {EMBARGO}")
    print("")

    open_by_symbol = {s: panel[panel["symbol"] == s].set_index("date")["open"] for s in symbols}
    close_by_symbol = {s: panel[panel["symbol"] == s].set_index("date")["close"] for s in symbols}

    models = [
        ("LogisticRegression", "class", lambda: LogisticRegression(max_iter=1000, random_state=0)),
        ("RandomForestRegressor", "linear",
         lambda: RandomForestRegressor(n_estimators=200, max_depth=4, min_samples_leaf=10, random_state=42)),
        ("RandomForestClassifier", "class",
         lambda: RandomForestClassifier(n_estimators=200, max_depth=4, min_samples_leaf=10, random_state=42)),
    ]

    records = []
    pred_rows = []
    rankic_rows = []

    for fold_idx, (tr_start, tr_end, te_start, te_end) in enumerate(folds, start=1):
        train_dates = common_dates[tr_start:tr_end]
        test_dates = common_dates[te_start:te_end]
        train_panel = panel[panel["date"].isin(train_dates)].copy()
        test_panel = panel[panel["date"].isin(test_dates)].copy()

        for model_name, kind, factory in models:
            test_pred = fit_predict(factory, kind, train_panel, test_panel)
            if test_pred is None:
                print(f"警告：Fold {fold_idx} {model_name} 训练集单类别，跳过", flush=True)
                continue

            test_panel = test_panel.copy()
            test_panel["pred"] = test_pred

            # 每期截面 RankIC（预测排名与真实 future_ret_5 排名的 Spearman 相关）
            rankics = []
            for d, g in test_panel.groupby("date"):
                if len(g) < 2:
                    continue
                rc = pd.Series(g["pred"].values).corr(
                    pd.Series(g["future_ret_5"].values), method="spearman"
                )
                rankics.append((d, rc))
                rankic_rows.append({
                    "fold": fold_idx,
                    "model": model_name,
                    "date": d,
                    "rankic": float(rc) if pd.notna(rc) else float("nan"),
                })
            avg_rankic = float(np.nanmean([rc for _, rc in rankics])) if rankics else float("nan")
            ic_pos_ratio = float(np.mean([1 if rc > 0 else 0 for _, rc in rankics])) if rankics else 0.0

            test_pred_by_date = {d: dict(zip(g["symbol"], g["pred"])) for d, g in test_panel.groupby("date")}

            for _, r in test_panel.iterrows():
                pred_rows.append({
                    "fold": fold_idx,
                    "date": r["date"],
                    "symbol": r["symbol"],
                    "model": model_name,
                    "prediction": float(r["pred"]),
                    "actual_future_ret_5": float(r["future_ret_5"]),
                })

            final_value, equity, trades, rebalance_count, traded_value, avg_turnover = run_portfolio(
                test_pred_by_date, open_by_symbol, close_by_symbol, test_dates, args.cash, TOP_K
            )
            strategy_return = (final_value / args.cash - 1) * 100

            # 基准：等权持有全部股票（首/末 test 日 close 均值）
            first_d = test_dates[0]
            last_d = test_dates[-1]
            bench_returns = []
            for s in symbols:
                c0 = float(close_by_symbol[s].loc[first_d])
                c1 = float(close_by_symbol[s].loc[last_d])
                bench_returns.append(c1 / c0 - 1)
            benchmark_return = float(np.mean(bench_returns) * 100)
            excess_return = strategy_return - benchmark_return
            max_dd = calc_max_dd(equity) * 100

            if kind == "class":
                dir_pred = test_pred > 0.5
            else:
                dir_pred = test_pred > 0
            dir_acc = float(np.mean(dir_pred == (test_panel["future_ret_5"].values > 0)) * 100)

            print(f"--- Fold {fold_idx} | {model_name} ---")
            print(f"测试区间：{test_dates[0].date()} ~ {test_dates[-1].date()}（{len(test_dates)} 交易日；调仓 {rebalance_count} 次）")
            print(f"平均截面 RankIC: {avg_rankic:.6f}；IC>0 期数比例: {ic_pos_ratio:.2%}；方向准确率: {dir_acc:.2f}%")
            print(f"组合收益: {strategy_return:.2f}%；基准收益: {benchmark_return:.2f}%；超额: {excess_return:.2f}%；最大回撤: {max_dd:.2f}%")
            print(f"交易次数: {trades}；每次调仓平均成交/初始资金: {avg_turnover:.4f}")
            print("")

            records.append({
                "model": model_name,
                "fold": fold_idx,
                "test_start": str(test_dates[0].date()),
                "test_end": str(test_dates[-1].date()),
                "rebalance_count": rebalance_count,
                "avg_rankic": avg_rankic,
                "ic_pos_ratio": ic_pos_ratio,
                "strategy_return": strategy_return,
                "benchmark_return": benchmark_return,
                "excess_return": excess_return,
                "max_drawdown": max_dd,
                "trade_count": trades,
                "avg_turnover": avg_turnover,
                "direction_acc": dir_acc,
            })

    # 逐 fold 汇总表
    print("========== 逐 fold 输出 ==========")
    fold_order = {name: i for i, (name, _, _) in enumerate(models)}
    ordered = sorted(records, key=lambda r: (r["fold"], fold_order[r["model"]]))
    print(pd.DataFrame(ordered).to_string(index=False))
    print("")

    # 模型汇总
    print("========== 模型汇总 ==========")
    summary_rows = []
    for model_name, kind, factory in models:
        sub = [r for r in records if r["model"] == model_name]
        if not sub:
            continue
        rdf = pd.DataFrame(sub)
        summary_rows.append({
            "model": model_name,
            "avg_rankic": float(rdf["avg_rankic"].mean()),
            "ic_pos_ratio": float(rdf["ic_pos_ratio"].mean()),
            "avg_strategy_return": float(rdf["strategy_return"].mean()),
            "avg_benchmark_return": float(rdf["benchmark_return"].mean()),
            "avg_excess_return": float(rdf["excess_return"].mean()),
            "max_drawdown": float(rdf["max_drawdown"].max()),
            "avg_max_drawdown": float(rdf["max_drawdown"].mean()),
            "avg_turnover": float(rdf["avg_turnover"].mean()),
            "avg_rebalance_count": float(rdf["rebalance_count"].mean()),
            "avg_trade_count": float(rdf["trade_count"].mean()),
            "n_folds": len(rdf),
        })
    summary_df = pd.DataFrame(summary_rows)
    print(summary_df.to_string(index=False))
    print("")

    os.makedirs(args.out, exist_ok=True)
    summary_path = os.path.join(args.out, "cross_section_v2_summary.csv")
    folds_path = os.path.join(args.out, "cross_section_v2_folds.csv")
    rankic_path = os.path.join(args.out, "cross_section_v2_rankic.csv")
    pred_path = os.path.join(args.out, "cross_section_v2_predictions.csv")

    summary_df.to_csv(summary_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(records).to_csv(folds_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(rankic_rows).to_csv(rankic_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(pred_rows).to_csv(pred_path, index=False, encoding="utf-8-sig")

    print(f"汇总已保存: {summary_path}")
    print(f"逐 fold 已保存: {folds_path}")
    print(f"每期 RankIC 已保存: {rankic_path}")
    print(f"预测已保存: {pred_path}")


if __name__ == "__main__":
    main()