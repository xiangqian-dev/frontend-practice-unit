# 多股行情抓取（腾讯接口，前复权日线）

import os
import sys

import pandas as pd

try:
    import akshare as ak
except ImportError:
    print("错误：未安装 akshare，请先安装", flush=True)
    raise SystemExit(1)

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
STOCKS_CSV = os.path.join(ROOT, "01-需求", "stocks.csv")
DATA_DIR = os.path.join(ROOT, "01-需求", "data")
START_DATE = "2023-01-01"
END_DATE = "2024-12-31"


def main():
    if not os.path.exists(STOCKS_CSV):
        print(f"错误：找不到股票列表 {STOCKS_CSV}", flush=True)
        raise SystemExit(1)
    os.makedirs(DATA_DIR, exist_ok=True)
    df_list = pd.read_csv(STOCKS_CSV)
    if "symbol" not in df_list.columns:
        print("错误：stocks.csv 缺少 symbol 列", flush=True)
        raise SystemExit(1)

    for _, row in df_list.iterrows():
        symbol = str(row["symbol"]).strip()
        name = str(row.get("name", "")).strip()
        out_path = os.path.join(DATA_DIR, f"{symbol}.csv")
        try:
            d = ak.stock_zh_a_hist_tx(symbol, start_date=START_DATE, end_date=END_DATE, adjust="qfq")
            if d is None or d.empty:
                print(f"警告：{symbol} ({name}) 抓取失败或无数据，已跳过", flush=True)
                continue
            d.to_csv(out_path, index=False, encoding="utf-8-sig")
            print(f"{symbol} ({name})：{len(d)} 行", flush=True)
        except Exception as e:
            print(f"警告：{symbol} ({name}) 抓取失败：{e}，已跳过", flush=True)
            continue


if __name__ == "__main__":
    main()