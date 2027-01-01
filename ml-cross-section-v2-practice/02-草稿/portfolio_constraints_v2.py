# 多股截面选股 v2 组合约束对比（LogisticRegression / RandomForestClassifier）

"""
复用 `cross_section_backtest_v2.py` 的数据对齐、特征/标签、walk-forward、防泄露、
交易费用和次日开盘成交逻辑，比较 2 个模型 × 4 种持仓规则。

- 训练 500、测试 120、步长 120、embargo 5
- 特征：ret_5 / ret_10 / ret_20 / ma5_dev / ma20_dev / vol_20 / volume_change
- 标签：future_ret_5 = close.shift(-5) / close - 1，删除每只股票最后 5 行
- 调仓：每 5 个交易日，次日开盘成交；100 股整手、95% 资金、
  买/卖佣金万三（最低 5 元）、卖出印花税千一
- 规则：top2_equal、top3_equal、top5_equal、top3_drawdown_stop

`top3_drawdown_stop` 逻辑：组合净值从历史最高回撤超过 15% 时，下一调仓日
降至半仓；回撤修复到 5% 以内恢复满仓；5%-15% 区间维持当前仓位。
"""

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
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
CASH_RATIO = 0.95
LOT = 100
BUY_COMMISSION_RATE = 0.0003
SELL_COMMISSION_RATE = 0.0003
SELL_STAMP_TAX_RATE = 0.001
MIN_COMMISSION = 5.0
DD_STOP = 0.15
DD_REPAIR = 0.05

MODELS = [
    ("LogisticRegression", "class", lambda: LogisticRegression(max_iter=1000, random_state=0)),
    (
        "RandomForestClassifier",
        "class",
        lambda: RandomForestClassifier(
            n_estimators=200, max_depth=4, min_samples_leaf=10, random_state=42
        ),
    ),
]

RULES = [
    ("top2_equal", 2, False),
    ("top3_equal", 3, False),
    ("top5_equal", 5, False),
    ("top3_drawdown_stop", 3, True),
]


def parse_args():
    p = argparse.ArgumentParser(description="多股截面选股 v2 组合约束对比（2 模型 × 4 规则）")
    p.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--cash", type=float, default=100000.0)
    a = p.parse_args()
    if not (a.cash > 0):
        print("错误：--cash 必须大于 0", flush=True)
        raise SystemExit(1)
    return a


def calc_buy_fee(amount):
    return max(amount * BUY_COMMISSION_RATE, MIN_COMMISSION)


def calc_sell_fee(amount):
    return max(amount * SELL_COMMISSION_RATE, MIN_COMMISSION)


def calc_stamp_tax(amount):
    return amount * SELL_STAMP_TAX_RATE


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


def read_stock_list(data_dir):
    """优先读 01-需求/stocks.csv，回退到 01-需求/data/stocks.csv；返回 (symbols, path)。"""
    candidates = [
        os.path.join(os.path.dirname(DEFAULT_DATA_DIR), "stocks.csv"),
        os.path.join(data_dir, "stocks.csv"),
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                df = pd.read_csv(path, dtype={"symbol": str})
            except Exception as e:
                print(f"警告：读取股票列表 {path} 失败：{e}，改用价格文件", flush=True)
                continue
            if "symbol" not in df.columns:
                print(f"警告：{path} 缺少 symbol 列，改用价格文件", flush=True)
                continue
            symbols = [str(s) for s in df["symbol"].dropna().tolist()]
            print(f"股票列表：{path}（{len(symbols)} 只）")
            return symbols, path
    print("未找到 stocks.csv，改用数据目录下所有价格 CSV", flush=True)
    return None, None


def list_price_files(data_dir):
    """列出数据目录下的价格 CSV（排除 stocks.csv 股票列表）。"""
    files = sorted(
        f
        for f in os.listdir(data_dir)
        if f.lower().endswith(".csv") and os.path.splitext(f)[0].lower() != "stocks"
    )
    if not files:
        print(f"错误：{data_dir} 中没有价格 CSV 文件", flush=True)
        raise SystemExit(1)
    return files


def load_panel(data_dir):
    """读取各股 CSV、构造特征/标签，按 date 内连接对齐，返回面板与股票列表。"""
    files = list_price_files(data_dir)
    symbols = [os.path.splitext(f)[0] for f in files]
    list_symbols, list_path = read_stock_list(data_dir)
    if list_symbols is not None:
        list_set = set(list_symbols)
        missing = [s for s in list_symbols if s not in set(symbols)]
        extra = [s for s in symbols if s not in list_set]
        if missing:
            print(f"警告：股票列表中缺少行情文件的 {len(missing)} 只：{missing}，已跳过", flush=True)
            symbols = [s for s in symbols if s in list_set]
        if extra:
            print(f"警告：行情文件中不在股票列表的 {len(extra)} 只：{extra}，已跳过", flush=True)
            symbols = [s for s in symbols if s in list_set]
        if len(symbols) < 2:
            print(f"错误：按股票列表筛选后仅 {len(symbols)} 只，少于 2 只", flush=True)
            raise SystemExit(1)

    frames = []
    rows_per_symbol = {}
    for symbol in symbols:
        # 按文件名定位，支持列表顺序与文件名一致
        match = None
        for f in files:
            if os.path.splitext(f)[0] == symbol:
                match = f
                break
        if match is None:
            print(f"警告：股票 {symbol} 没有价格文件，已跳过", flush=True)
            continue
        path = os.path.join(data_dir, match)
        try:
            d = pd.read_csv(path)
        except Exception as e:
            print(f"警告：读取 {match} 失败：{e}，已跳过", flush=True)
            continue
        if "date" not in d.columns or "close" not in d.columns or "open" not in d.columns:
            print(f"警告：{match} 缺少 date/open/close 列，已跳过", flush=True)
            continue
        try:
            d = build_features(d)
        except Exception as e:
            print(f"警告：构造 {match} 特征失败：{e}，已跳过", flush=True)
            continue
        if d.empty:
            print(f"警告：{match} 清理后无可用样本，已跳过", flush=True)
            continue
        d["symbol"] = symbol
        rows_per_symbol[symbol] = len(d)
        keep = ["date", "symbol", "open", "close"] + FEATURE_COLS + ["future_ret_5"]
        frames.append(d[keep])

    if len(frames) < 2:
        print(f"错误：可用股票仅 {len(frames)} 只，少于 2 只，无法进行截面选股", flush=True)
        raise SystemExit(1)

    panel = pd.concat(frames, ignore_index=True)
    panel["date"] = pd.to_datetime(panel["date"], errors="coerce")
    panel = panel.dropna(subset=["date"]).reset_index(drop=True)

    n_syms = len(frames)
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

    print(f"价格文件 {len(files)} 个；可用股票 {len(frames)} 只；共同交易日 {len(common_dates)} 天")
    print(
        "行情范围："
        f"{common_dates[0].date()} ~ {common_dates[-1].date()}"
    )
    print("每只股票清理后样本数：")
    for symbol in symbols:
        if symbol in rows_per_symbol:
            print(f"  {symbol}: {rows_per_symbol[symbol]}")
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


def fit_predict(factory, train_df, test_df):
    """在 fold 上拟合并预测测试集；分类模型输出上涨概率。"""
    X_train = train_df[FEATURE_COLS].values
    y_train = train_df["future_ret_5"].values
    X_test = test_df[FEATURE_COLS].values

    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    model = factory()
    y_bin_train = (y_train > 0).astype(int)
    if len(np.unique(y_bin_train)) < 2:
        return None
    model.fit(X_train_scaled, y_bin_train)
    return model.predict_proba(X_test_scaled)[:, 1]


def run_portfolio(
    test_pred_by_date,
    open_prices,
    close_prices,
    test_dates,
    cash0,
    top_k=2,
    drawdown_stop=False,
):
    """按调仓日选 top_k 等权持有，次日开盘执行；可选回撤半仓/恢复满仓。

    返回：最终净值、权益序列、交易次数、调仓次数、成交金额、
    平均持仓股票数、平均单仓权重、平均投入占比、换手强度。
    """
    cash = cash0
    shares = {s: 0.0 for s in open_prices}
    pending_target = None
    pending_factor = 1.0
    pending_exec = False
    trades = 0
    rebalance_count = 0
    traded_value = 0.0
    equity = []
    held_counts = []
    position_weights = []
    invested_ratios = []
    factor = 1.0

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
                    shares[s] = 0.0
                    trades += 1

            # 先卖出超配目标，再买入不足目标，避免买入时现金不足
            total_assets = cash + sum(shares[s] * open_px[s] for s in open_prices)
            invest = total_assets * CASH_RATIO * pending_factor
            per = invest / len(pending_target)
            for s in pending_target:
                cur_mv = shares[s] * open_px[s]
                if cur_mv > per:
                    diff = cur_mv - per
                    raw = int(diff / open_px[s])
                    sell = (raw // LOT) * LOT
                    sell = min(sell, int(shares[s]))
                    sell = (sell // LOT) * LOT
                    if sell > 0:
                        amount = sell * open_px[s]
                        fee = calc_sell_fee(amount) + calc_stamp_tax(amount)
                        cash += amount - fee
                        traded_value += amount
                        shares[s] -= sell
                        trades += 1

            total_assets = cash + sum(shares[s] * open_px[s] for s in open_prices)
            invest = total_assets * CASH_RATIO * pending_factor
            per = invest / len(pending_target)
            for s in pending_target:
                cur_mv = shares[s] * open_px[s]
                if per > cur_mv:
                    diff = per - cur_mv
                    raw = int(diff / open_px[s])
                    buy = (raw // LOT) * LOT
                    while buy > 0:
                        cost = buy * open_px[s]
                        fee = calc_buy_fee(cost)
                        if cost + fee <= cash:
                            break
                        buy -= LOT
                    if buy > 0:
                        cost = buy * open_px[s]
                        fee = calc_buy_fee(cost)
                        cash -= cost + fee
                        shares[s] += buy
                        traded_value += cost
                        trades += 1

            pending_exec = False
            pending_target = None

        # 调仓日：按预测降序选 top_k；回撤停板只在调仓日调整
        if i % 5 == 0:
            preds = test_pred_by_date[d]
            ranked = sorted(preds.items(), key=lambda x: x[1], reverse=True)
            target = [s for s, _ in ranked[:top_k]]
            if drawdown_stop:
                if equity:
                    peak = max(equity)
                    dd = (peak - equity[-1]) / peak if peak > 0 else 0.0
                    if dd > DD_STOP:
                        factor = 0.5
                    elif dd <= DD_REPAIR:
                        factor = 1.0
                    # 5%-15% 区间维持当前 factor
            else:
                factor = 1.0
            pending_target = target
            pending_factor = factor
            pending_exec = True
            rebalance_count += 1

        # 按收盘市值计权
        close_px = {s: float(close_prices[s].loc[d]) for s in close_prices}
        value = cash + sum(shares[s] * close_px[s] for s in shares)
        equity.append(value)

        held = [s for s in shares if shares[s] > 0]
        held_counts.append(len(held))
        if held and value > 0:
            weights = [shares[s] * close_px[s] / value for s in held]
            position_weights.append(float(np.mean(weights)))
            invested_ratios.append(float(np.sum(weights)))
        else:
            position_weights.append(0.0)
            invested_ratios.append(0.0)

    last_d = test_dates[-1]
    last_close = {s: float(close_prices[s].loc[last_d]) for s in close_prices}
    final_value = cash + sum(shares[s] * last_close[s] for s in shares)
    avg_turnover = traded_value / cash0 / max(rebalance_count, 1)
    return (
        final_value,
        equity,
        trades,
        rebalance_count,
        traded_value,
        avg_turnover,
        float(np.mean(held_counts)) if held_counts else 0.0,
        float(np.mean(position_weights)) if position_weights else 0.0,
        float(np.mean(invested_ratios)) if invested_ratios else 0.0,
    )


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
    print(
        f"训练窗口 {TRAIN_SIZE}；测试窗口 {TEST_SIZE}；步长 {STEP}；embargo {EMBARGO}"
    )
    print("Fold 区间：")
    for idx, (tr_start, tr_end, te_start, te_end) in enumerate(folds, start=1):
        print(
            f"  Fold {idx}: 训练 {common_dates[tr_start].date()} ~ "
            f"{common_dates[tr_end - 1].date()}；"
            f"测试 {common_dates[te_start].date()} ~ "
            f"{common_dates[te_end - 1].date()}（{te_end - te_start} 交易日）"
        )
    print("模型参数：")
    for name, kind, factory in MODELS:
        model = factory()
        print(f"  {name}: {model.get_params()}")
    print("")

    open_by_symbol = {
        s: panel[panel["symbol"] == s].set_index("date")["open"] for s in symbols
    }
    close_by_symbol = {
        s: panel[panel["symbol"] == s].set_index("date")["close"] for s in symbols
    }

    records = []
    for fold_idx, (tr_start, tr_end, te_start, te_end) in enumerate(folds, start=1):
        train_dates = common_dates[tr_start:tr_end]
        test_dates = common_dates[te_start:te_end]
        train_panel = panel[panel["date"].isin(train_dates)].copy()
        test_panel = panel[panel["date"].isin(test_dates)].copy()

        for model_name, kind, factory in MODELS:
            test_pred = fit_predict(factory, train_panel, test_panel)
            if test_pred is None:
                print(
                    f"警告：Fold {fold_idx} {model_name} 训练集单类别，跳过",
                    flush=True,
                )
                continue

            test_panel = test_panel.copy()
            test_panel["pred"] = test_pred
            test_pred_by_date = {
                d: dict(zip(g["symbol"], g["pred"])) for d, g in test_panel.groupby("date")
            }

            # 基准：等权持有全部股票（首/末 test 日 close 均值，与 v2 口径一致）
            first_d = test_dates[0]
            last_d = test_dates[-1]
            bench_returns = []
            for s in symbols:
                c0 = float(close_by_symbol[s].loc[first_d])
                c1 = float(close_by_symbol[s].loc[last_d])
                bench_returns.append(c1 / c0 - 1)
            benchmark_return = float(np.mean(bench_returns) * 100)

            for rule_name, top_k, drawdown_stop in RULES:
                (
                    final_value,
                    equity,
                    trades,
                    rebalance_count,
                    traded_value,
                    avg_turnover,
                    avg_holdings,
                    avg_position_weight,
                    avg_invested_ratio,
                ) = run_portfolio(
                    test_pred_by_date,
                    open_by_symbol,
                    close_by_symbol,
                    test_dates,
                    args.cash,
                    top_k=top_k,
                    drawdown_stop=drawdown_stop,
                )
                strategy_return = (final_value / args.cash - 1) * 100
                excess_return = strategy_return - benchmark_return
                max_dd = calc_max_dd(equity) * 100

                records.append({
                    "model": model_name,
                    "rule": rule_name,
                    "fold": fold_idx,
                    "test_start": str(test_dates[0].date()),
                    "test_end": str(test_dates[-1].date()),
                    "rebalance_count": rebalance_count,
                    "trade_count": trades,
                    "strategy_return": strategy_return,
                    "benchmark_return": benchmark_return,
                    "excess_return": excess_return,
                    "max_drawdown": max_dd,
                    "avg_holdings_count": avg_holdings,
                    "avg_position_weight": avg_position_weight,
                    "avg_invested_ratio": avg_invested_ratio,
                    "avg_turnover": avg_turnover,
                    "traded_value": traded_value,
                })

    fold_df = pd.DataFrame(records)

    print("========== 逐 fold 输出 ==========")
    cols = [
        "model",
        "rule",
        "fold",
        "test_start",
        "test_end",
        "rebalance_count",
        "trade_count",
        "strategy_return",
        "benchmark_return",
        "excess_return",
        "max_drawdown",
        "avg_holdings_count",
        "avg_position_weight",
        "avg_invested_ratio",
    ]
    print(fold_df[cols].to_string(index=False))
    print("")

    print("========== 汇总（模型 × 规则） ==========")
    summary_rows = []
    model_order = {name: i for i, (name, _, _) in enumerate(MODELS)}
    rule_order = {name: i for i, (name, _, _) in enumerate(RULES)}
    for (model_name, rule_name), sub in fold_df.groupby(["model", "rule"], sort=False):
        rdf = pd.DataFrame(sub)
        summary_rows.append({
            "model": model_name,
            "rule": rule_name,
            "n_folds": len(rdf),
            "avg_strategy_return": float(rdf["strategy_return"].mean()),
            "avg_benchmark_return": float(rdf["benchmark_return"].mean()),
            "avg_excess_return": float(rdf["excess_return"].mean()),
            "max_drawdown": float(rdf["max_drawdown"].max()),
            "avg_max_drawdown": float(rdf["max_drawdown"].mean()),
            "avg_trade_count": float(rdf["trade_count"].mean()),
            "positive_excess_folds": int((rdf["excess_return"] > 0).sum()),
            "avg_rebalance_count": float(rdf["rebalance_count"].mean()),
            "avg_holdings_count": float(rdf["avg_holdings_count"].mean()),
            "avg_position_weight": float(rdf["avg_position_weight"].mean()),
        })
    summary_df = pd.DataFrame(summary_rows)
    summary_df["_m"] = summary_df["model"].map(model_order)
    summary_df["_r"] = summary_df["rule"].map(rule_order)
    summary_df = summary_df.sort_values(["_m", "_r"]).drop(columns=["_m", "_r"]).reset_index(drop=True)
    print(summary_df.to_string(index=False))
    print("")

    os.makedirs(args.out, exist_ok=True)
    summary_path = os.path.join(args.out, "portfolio_constraints_summary.csv")
    folds_path = os.path.join(args.out, "portfolio_constraints_folds.csv")
    summary_df.to_csv(summary_path, index=False, encoding="utf-8-sig")
    fold_df.to_csv(folds_path, index=False, encoding="utf-8-sig")
    print(f"汇总已保存: {summary_path}")
    print(f"逐 fold 已保存: {folds_path}")


if __name__ == "__main__":
    main()