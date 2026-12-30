import akshare as ak

print(ak.interface_info("stock_zh_a_hist_em"))

df = ak.stock_zh_a_hist_em(
    symbol="000001",
    period="daily",
    start_date="20230101",
    end_date="20241231",
    adjust="qfq",
)

print(df.head())
print("rows:", len(df))
print("columns:", list(df.columns))