# pandas 回测模块单元测试（标准库 unittest）

import os
import sys
import tempfile
import unittest

import pandas as pd

# 将 02-草稿 加入模块搜索路径
DRAFT_DIR = os.path.dirname(os.path.abspath(__file__))
if DRAFT_DIR not in sys.path:
    sys.path.insert(0, DRAFT_DIR)

from pandas_backtest import (
    calc_ma,
    calc_ma_rolling,
    calc_buy_fee,
    calc_sell_fee,
    calc_stamp_tax,
    calc_buy,
    calc_sell,
    calc_max_drawdown,
    load_prices,
    validate_params,
    parse_args,
    run_backtest,
)


class TestCalcMA(unittest.TestCase):
    """测试均线计算。"""

    def test_calc_ma_normal(self):
        closes = [1, 2, 3, 4, 5]
        result = calc_ma(closes, 3)
        self.assertEqual(result, [2.0, 3.0, 4.0])

    def test_calc_ma_rolling_normal(self):
        closes = [1, 2, 3, 4, 5]
        result = calc_ma_rolling(closes, 3)
        # 前 2 个为 NaN，从第 3 个开始
        self.assertTrue(pd.isna(result.iloc[0]))
        self.assertTrue(pd.isna(result.iloc[1]))
        self.assertAlmostEqual(result.iloc[2], 2.0)
        self.assertAlmostEqual(result.iloc[3], 3.0)
        self.assertAlmostEqual(result.iloc[4], 4.0)

    def test_calc_ma_rolling_insufficient(self):
        closes = [1, 2]
        result = calc_ma_rolling(closes, 5)
        # 全部为 NaN
        self.assertTrue(result.isna().all())

    def test_calc_ma_rolling_window_param(self):
        closes = [10, 20, 30, 40, 50]
        r3 = calc_ma_rolling(closes, 3)
        r5 = calc_ma_rolling(closes, 5)
        # 窗口 3：从第 3 个开始有效
        self.assertTrue(pd.isna(r3.iloc[1]))
        self.assertAlmostEqual(r3.iloc[2], 20.0)
        # 窗口 5：从第 5 个开始有效
        self.assertTrue(pd.isna(r5.iloc[3]))
        self.assertAlmostEqual(r5.iloc[4], 30.0)

    def test_calc_ma_window_greater_than_length(self):
        closes = [1, 2]
        self.assertEqual(calc_ma(closes, 5), [])


class TestTradingFees(unittest.TestCase):
    """测试交易费用。"""

    def test_buy_fee_above_minimum(self):
        self.assertAlmostEqual(calc_buy_fee(100000), 30.0)

    def test_buy_fee_at_minimum(self):
        self.assertEqual(calc_buy_fee(10000), 5.0)

    def test_sell_fee_above_minimum(self):
        self.assertAlmostEqual(calc_sell_fee(100000), 30.0)

    def test_sell_fee_at_minimum(self):
        self.assertEqual(calc_sell_fee(10000), 5.0)

    def test_stamp_tax(self):
        self.assertAlmostEqual(calc_stamp_tax(100000), 100.0)

    def test_stamp_tax_zero(self):
        self.assertEqual(calc_stamp_tax(0), 0.0)

    def test_hand_calculated_trade(self):
        """手算核对一笔交易的费用和盈亏。"""
        # 买入 1000 股 @ 10.0，资金 100000
        buy = calc_buy(100000, 10.0)
        self.assertEqual(buy["shares"], 9500)
        self.assertAlmostEqual(buy["fee"], 28.5, places=2)
        # 卖出 9500 股 @ 11.0
        sell = calc_sell(9500, 11.0, buy["total_cost"])
        expected_amount = 9500 * 11.0
        expected_commission = max(expected_amount * 0.0003, 5.0)
        expected_stamp = expected_amount * 0.001
        expected_fee = expected_commission + expected_stamp
        self.assertAlmostEqual(sell["amount"], expected_amount)
        self.assertAlmostEqual(sell["fee"], expected_fee, places=2)
        self.assertAlmostEqual(sell["money_added"], expected_amount - expected_fee, places=2)


class TestBuyRules(unittest.TestCase):
    """测试买入规则。"""

    def test_buy_shares_multiple_of_100(self):
        result = calc_buy(100000, 10.0)
        self.assertEqual(result["shares"] % 100, 0)

    def test_buy_uses_95_percent(self):
        result = calc_buy(100000, 10.0)
        # invest = 100000 * 0.95 = 95000, shares = 9500
        self.assertEqual(result["shares"], 9500)
        self.assertAlmostEqual(result["amount"], 95000.0)

    def test_buy_insufficient_funds(self):
        result = calc_buy(100, 10.0)
        # invest = 95, raw_shares = 9, shares = 0 < 100
        self.assertIsNone(result)

    def test_buy_no_negative_cash(self):
        result = calc_buy(100000, 10.0)
        self.assertIsNotNone(result)
        self.assertGreaterEqual(result["total_cost"], 0)

    def test_buy_round_to_100(self):
        result = calc_buy(100000, 10.55)
        # invest = 95000, raw_shares = int(95000/10.55) = 9004, shares = 9000
        self.assertEqual(result["shares"], 9000)


class TestMaxDrawdown(unittest.TestCase):
    """测试最大回撤。"""

    def test_max_drawdown_with_drawdown(self):
        curve = [(1, 100.0), (2, 120.0), (3, 90.0), (4, 110.0)]
        dd, start, end, peak, valley = calc_max_drawdown(curve)
        self.assertAlmostEqual(dd, 0.25)
        self.assertEqual(start, 2)
        self.assertEqual(end, 3)
        self.assertAlmostEqual(peak, 120.0)
        self.assertAlmostEqual(valley, 90.0)

    def test_max_drawdown_no_drawdown(self):
        curve = [(1, 100.0), (2, 110.0), (3, 120.0)]
        dd, start, end, peak, valley = calc_max_drawdown(curve)
        self.assertEqual(dd, 0.0)

    def test_max_drawdown_empty(self):
        dd, start, end, peak, valley = calc_max_drawdown([])
        self.assertEqual(dd, 0.0)
        self.assertEqual(peak, 0.0)
        self.assertEqual(valley, 0.0)

    def test_max_drawdown_hand_calculated(self):
        """手算核对最大回撤。"""
        curve = [(1, 100.0), (2, 150.0), (3, 110.0), (4, 200.0), (5, 140.0)]
        dd, start, end, peak, valley = calc_max_drawdown(curve)
        # 峰值 200 at day 4, 谷值 140 at day 5, dd = (200-140)/200 = 0.3
        self.assertAlmostEqual(dd, 0.3)
        self.assertEqual(start, 4)
        self.assertEqual(end, 5)
        self.assertAlmostEqual(peak, 200.0)
        self.assertAlmostEqual(valley, 140.0)


class TestParamsAndCSV(unittest.TestCase):
    """测试参数校验与 CSV 读取。"""

    def test_validate_params_short_ge_long(self):
        with self.assertRaises(ValueError):
            validate_params(10, 5, 100000, 100)

    def test_validate_params_short_equal_long(self):
        with self.assertRaises(ValueError):
            validate_params(5, 5, 100000, 100)

    def test_validate_params_cash_zero(self):
        with self.assertRaises(ValueError):
            validate_params(5, 10, 0, 100)

    def test_validate_params_cash_negative(self):
        with self.assertRaises(ValueError):
            validate_params(5, 10, -1, 100)

    def test_validate_params_insufficient_data(self):
        with self.assertRaises(ValueError):
            validate_params(5, 10, 100000, 5)

    def test_validate_params_equal_data(self):
        with self.assertRaises(ValueError):
            validate_params(5, 10, 100000, 10)

    def test_validate_params_valid(self):
        self.assertTrue(validate_params(5, 10, 100000, 100))

    def test_load_prices_valid_csv(self):
        csv_content = "date,close\n2023-01-03,10.5\n2023-01-04,11.0\n2023-01-05,10.8\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            f.flush()
            prices = load_prices(f.name)
        os.unlink(f.name)
        self.assertEqual(len(prices), 3)
        self.assertEqual(prices[0], (1, 10.5))
        self.assertEqual(prices[2], (3, 10.8))

    def test_load_prices_skip_empty_close(self):
        csv_content = "date,close\n2023-01-03,10.5\n2023-01-04,\n2023-01-05,10.8\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            f.flush()
            prices = load_prices(f.name)
        os.unlink(f.name)
        self.assertEqual(len(prices), 2)

    def test_load_prices_skip_invalid_close(self):
        csv_content = "date,close\n2023-01-03,10.5\n2023-01-04,abc\n2023-01-05,10.8\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            f.flush()
            prices = load_prices(f.name)
        os.unlink(f.name)
        self.assertEqual(len(prices), 2)

    def test_load_prices_missing_file(self):
        with self.assertRaises(SystemExit):
            load_prices("/nonexistent/path.csv")

    def test_load_prices_missing_columns(self):
        csv_content = "foo,bar\n1,2\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            f.flush()
            with self.assertRaises(SystemExit):
                load_prices(f.name)
        os.unlink(f.name)

    def test_load_prices_empty(self):
        csv_content = "date,close\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            f.flush()
            with self.assertRaises(SystemExit):
                load_prices(f.name)
        os.unlink(f.name)

    def test_parse_args_invalid_short_long(self):
        with self.assertRaises(SystemExit):
            parse_args_with(["--short", "30", "--long", "20"])

    def test_parse_args_invalid_cash(self):
        with self.assertRaises(SystemExit):
            parse_args_with(["--cash", "0"])


class TestMetrics(unittest.TestCase):
    """测试指标口径。"""

    def setUp(self):
        csv_path = os.path.join(DRAFT_DIR, "..", "01-需求", "000001_2023_2024.csv")
        csv_path = os.path.abspath(csv_path)
        self.prices = load_prices(csv_path)

    def test_trade_count_equals_buy_plus_sell(self):
        data = run_backtest(self.prices, 5, 10, 100000.0)
        m = data["metrics"]
        buy_count = sum(1 for t in data["trades"] if t["direction"] == "BUY")
        sell_count = sum(1 for t in data["trades"] if t["direction"] == "SELL")
        self.assertEqual(m["trade_count"], buy_count + sell_count)

    def test_sell_count_equals_completed_rounds(self):
        data = run_backtest(self.prices, 5, 10, 100000.0)
        m = data["metrics"]
        self.assertEqual(m["sell_count"], m["win_count"] + m["loss_count"] + m["draw_count"])

    def test_win_rate(self):
        data = run_backtest(self.prices, 5, 10, 100000.0)
        m = data["metrics"]
        if m["sell_count"] > 0:
            expected = m["win_count"] / m["sell_count"] * 100
            self.assertAlmostEqual(m["win_rate"], round(expected, 2))

    def test_profit_loss_ratio_no_loss(self):
        data = run_backtest(self.prices, 5, 20, 100000.0)
        m = data["metrics"]
        if m["loss_count"] == 0:
            self.assertIsNone(m["profit_loss_ratio"])

    def test_max_drawdown_consistency(self):
        data = run_backtest(self.prices, 10, 30, 100000.0)
        m = data["metrics"]
        peak = m["max_dd_peak_value"]
        valley = m["max_dd_valley_value"]
        if peak > 0:
            hand_dd = (peak - valley) / peak * 100
            self.assertAlmostEqual(m["max_drawdown"], round(hand_dd, 2), places=1)


def parse_args_with(argv):
    """Helper to call parse_args with custom argv."""
    import argparse
    old_argv = sys.argv
    sys.argv = ["pandas_backtest.py"] + argv
    try:
        args = parse_args()
    finally:
        sys.argv = old_argv
    return args


if __name__ == "__main__":
    unittest.main()