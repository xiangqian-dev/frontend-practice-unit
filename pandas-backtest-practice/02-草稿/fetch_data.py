from pathlib import Path
import akshare as ak

OUT_DIR = Path(__file__).resolve().parents[1] / "01-需求"
OUT_DIR.mkdir(parents=True, exist_ok=True)

df = ak.stock_zh_a_hist_tx(
    symbol="sz000001",
    start_date="20230101",
    end_date="20241231",
    adjust="qfq",
)

print(df.head())
print("rows:", len(df))
print("columns:", list(df.columns))

out_path = OUT_DIR / "000001_2023_2024.csv"
df.to_csv(out_path, index=False, encoding="utf-8-sig")
print("已保存:", out_path)