# 任务：为 pandas 回测核心逻辑添加单元测试

## 目标

只使用 Python 标准库 unittest，为 `pandas_backtest.py` 的核心逻辑补充自动化测试，并修复测试暴露出的边界问题。

## 测试文件

- 先在 `02-草稿/` 编写 `test_pandas_backtest.py`
- 验证通过后同步到 `03-结果/`

## 必测内容

1. 均线计算
   - 正常窗口计算正确
   - 数据不足窗口时，均线为 NaN
   - 短均线/长均线窗口参数正确使用

2. 交易费用
   - 买入佣金 = max(成交额 * 0.0003, 5)
   - 卖出佣金 = max(成交额 * 0.0003, 5)
   - 卖出印花税 = 成交额 * 0.001
   - 用小型固定数据手算核对费用与盈亏

3. 买入规则
   - 买入股数是 100 股整数倍
   - 使用可用资金 95%
   - 资金不足买 100 股时不买入、不出现负现金

4. 最大回撤
   - 用小型固定净值序列测试：
     - 峰值日、谷值日
     - 峰值净值、谷值净值
     - 最大回撤百分比
     - 无回撤时最大回撤为 0
   - 必须与手算一致

5. 参数校验与 CSV 读取
   - `--short >= --long` 给出中文错误或抛出明确异常
   - 有效数据行数 <= long 时中文报错
   - 空值/非法 close 行跳过或给出警告，不崩溃
   - 回测只读取本地 CSV，不联网

6. 指标口径
   - 成交笔数 = BUY + SELL 总笔数
   - 完成回合 = SELL 次数
   - 盈利次数 + 亏损次数 + 平局次数 = 完成回合
   - 胜率 = 盈利次数 / 完成回合
   - 盈亏比：无亏损时显示 “—（无亏损交易）”

## 运行方式

在 `frontend-practice-unit` 根目录执行：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s pandas-backtest-practice\02-草稿 -p "test_*.py"
.\.venv\Scripts\python.exe -m unittest discover -s pandas-backtest-practice\03-结果 -p "test_*.py"