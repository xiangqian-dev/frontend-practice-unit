# 多股行情抓取 v2（15 只，2018-2024，前复权，腾讯接口）

import os
import time

import pandas as pd

try:
    import akshare as ak
except ImportError:
    print("错误：未安装 akshare，请先安装", flush=True)
    raise SystemExit(1)

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DATA_DIR = os.path.join(ROOT, "01-需求", "data")
STOCKS_CSV_CANDIDATES = [
    os.path.join(ROOT, "01-需求", "stocks.csv"),
    os.path.join(DATA_DIR, "stocks.csv"),
]
START_DATE = "2018-01-01"
END_DATE = "2024-12-31"
SLEEP_SECONDS = 1.0


def resolve_stocks_csv():
    """优先使用 01-需求/stocks.csv；若不存在，使用 01-需求/data/stocks.csv。"""
    for path in STOCKS_CSV_CANDIDATES:
        if os.path.exists(path):
            return path
    print(f"错误：找不到股票列表，已尝试：{STOCKS_CSV_CANDIDATES}", flush=True)
    raise SystemExit(1)


def load_symbols(path):
    """读取股票列表，返回去重的 symbol 列表；少于 2 只时中文报错退出。"""
    try:
        df = pd.read_csv(path, dtype={"symbol": str})
    except Exception as e:
        print(f"错误：读取股票列表 {path} 失败：{e}", flush=True)
        raise SystemExit(1)
    if "symbol" not in df.columns:
        print(f"错误：{path} 缺少 symbol 列", flush=True)
        raise SystemExit(1)
    symbols = []
    for raw in df["symbol"]:
        symbol = str(raw).strip()
        if symbol and symbol not in symbols:
            symbols.append(symbol)
    if len(symbols) < 2:
        print(f"错误：股票列表有效代码仅 {len(symbols)} 只，少于 2 只", flush=True)
        raise SystemExit(1)
    return symbols


def fetch_one(symbol):
    """抓取单只股票并写入 01-需求/data/{symbol}.csv；已存在跳过，失败只尝试一次。"""
    path = os.path.join(DATA_DIR, f"{symbol}.csv")
    if os.path.exists(path):
        print(f"{symbol}：文件已存在，跳过", flush=True)
        return "skip"
    tmp_path = path + ".tmp"
    try:
        d = ak.stock_zh_a_hist_tx(symbol, start_date=START_DATE, end_date=END_DATE, adjust="qfq")
        if d is None or d.empty:
            print(f"警告：{symbol} 抓取失败或无数据，已跳过", flush=True)
            return "fail"
        d.to_csv(tmp_path, index=False, encoding="utf-8-sig")
        os.replace(tmp_path, path)
        print(f"{symbol}：{len(d)} 行", flush=True)
        return "ok"
    except Exception as e:
        print(f"警告：{symbol} 抓取失败：{e}，已跳过", flush=True)
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        return "fail"


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    stocks_csv = resolve_stocks_csv()
    symbols = load_symbols(stocks_csv)
    print(f"股票列表：{stocks_csv}（{len(symbols)} 只）")
    print(f"区间：{START_DATE} 至 {END_DATE}；前复权；接口：akshare stock_zh_a_hist_tx")
    print("")

    ok = fail = skipped = 0
    for i, symbol in enumerate(symbols):
        status = fetch_one(symbol)
        if status == "ok":
            ok += 1
        elif status == "fail":
            fail += 1
        else:
            skipped += 1
        if i < len(symbols) - 1:
            time.sleep(SLEEP_SECONDS)

    print("")
    print(f"完成：成功 {ok} 只，失败 {fail} 只，已跳过 {skipped} 只，共 {len(symbols)} 只")


if __name__ == "__main__":
    main()