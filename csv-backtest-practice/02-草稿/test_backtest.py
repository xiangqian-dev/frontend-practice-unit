# 双均线回测模块单元测试（纯 Python 标准库 unittest）

import unittest
import sys
import os

# 将 02-草稿 加入模块搜索路径，以便 import backtest
DRAFT_DIR = os.path.dirname(os.path.abspath(__file__))
if DRAFT_DIR not in sys.path:
    sys.path.insert(0, DRAFT_DIR)

from backtest import (
    calc_ma,
    calc_buy_fee,
    calc_sell_fee,
    calc_stamp_tax,
    calc_buy,
    calc_sell,
    calc_max_drawdown,
    load_prices,
    run_backtest,
)


class TestCalcMA(unittest.TestCase):
    """测试 calc_ma 移动平均线计算。"""

    def test_basic_ma(self):
        closes = [1, 2, 3, 4, 5]
        self.assertEqual(calc_ma(closes, 3), [2.0, 3.0, 4.0])

    def test_window_equals_length(self):
        closes = [10, 20, 30]
        self.assertEqual(calc_ma(closes, 3), [20.0])

    def test_window_greater_than_length(self):
        closes = [1, 2]
        self.assertEqual(calc_ma(closes, 5), [])

    def test_window_zero_raises(self):
        with self.assertRaises(ValueError):
            calc_ma([1, 2, 3], 0)

    def test_window_negative_raises(self):
        with self.assertRaises(ValueError):
            calc_ma([1, 2, 3], -1)

    def test_single_element_window_one(self):
        closes = [5]
        self.assertEqual(calc_ma(closes, 1), [5.0])


class TestCalcBuyFee(unittest.TestCase):
    """测试 calc_buy_fee 买入佣金。"""

    def test_fee_above_minimum(self):
        # 100000 * 0.0003 = 30 > 5
        self.assertAlmostEqual(calc_buy_fee(100000), 30.0)

    def test_fee_at_minimum(self):
        # 10000 * 0.0003 = 3 < 5，取最低 5
        self.assertEqual(calc_buy_fee(10000), 5.0)

    def test_fee_zero(self):
        self.assertEqual(calc_buy_fee(0), 5.0)


class TestCalcSellFee(unittest.TestCase):
    """测试 calc_sell_fee 卖出佣金。"""

    def test_fee_above_minimum(self):
        self.assertAlmostEqual(calc_sell_fee(100000), 30.0)

    def test_fee_at_minimum(self):
        self.assertEqual(calc_sell_fee(10000), 5.0)


class TestCalcStampTax(unittest.TestCase):
    """测试 calc_stamp_tax 印花税。"""

    def test_stamp_tax(self):
        # 100000 * 0.001 = 100
        self.assertEqual(calc_stamp_tax(100000), 100.0)

    def test_stamp_tax_zero(self):
        self.assertEqual(calc_stamp_tax(0), 0.0)

    def test_stamp_tax_fractional(self):
        # 12345 * 0.001 = 12.345
        self.assertEqual(calc_stamp_tax(12345), 12.345)


class TestCalcBuy(unittest.TestCase):
    """测试 calc_buy 买入逻辑。"""

    def test_buy_normal(self):
        result = calc_buy(100000, 10.0)
        # invest=95000, raw_shares=9500, shares=9500
        self.assertEqual(result["shares"], 9500)
        self.assertEqual(result["amount"], 95000.0)
        self.assertAlmostEqual(result["fee"], 28.5)
        self.assertAlmostEqual(result["total_cost"], 95028.5)

    def test_buy_insufficient_funds(self):
        result = calc_buy(100, 10.0)
        # invest=95, raw_shares=9, shares=0 < 100
        self.assertIsNone(result)

    def test_buy_round_to_100(self):
        result = calc_buy(100000, 10.55)
        # invest=95000, raw_shares=int(95000/10.55)=9004, shares=9000
        self.assertEqual(result["shares"], 9000)
        self.assertEqual(result["amount"], 94950.0)


class TestCalcSell(unittest.TestCase):
    """测试 calc_sell 卖出逻辑。"""

    def test_sell_profit(self):
        result = calc_sell(1000, 11.0, 10000.0)
        # amount=11000, commission=max(3.3,5)=5, stamp_tax=11, fee=16
        # money_added=10984, profit=10984-10000=984
        self.assertEqual(result["amount"], 11000.0)
        self.assertEqual(result["fee"], 16.0)
        self.assertEqual(result["money_added"], 10984.0)
        self.assertEqual(result["profit"], 984.0)

    def test_sell_loss(self):
        result = calc_sell(1000, 9.0, 10000.0)
        # amount=9000, commission=max(2.7,5)=5, stamp_tax=9, fee=14
        # money_added=8986, profit=8986-10000=-1014
        self.assertEqual(result["amount"], 9000.0)
        self.assertEqual(result["fee"], 14.0)
        self.assertEqual(result["money_added"], 8986.0)
        self.assertEqual(result["profit"], -1014.0)

    def test_sell_breakeven(self):
        # 卖出金额减去费用正好等于买入成本
        result = calc_sell(1000, 10.014, 10000.0)
        # amount=10014, commission=max(3.0042,5)=5, stamp_tax=10.014, fee=15.014
        # money_added=9998.986, profit=-1.014
        self.assertAlmostEqual(result["profit"], -1.014, places=3)


class TestCalcMaxDrawdown(unittest.TestCase):
    """测试 calc_max_drawdown 最大回撤。"""

    def test_no_drawdown(self):
        curve = [(1, 100.0), (2, 110.0), (3, 120.0)]
        dd, start, end, peak, valley = calc_max_drawdown(curve, initial_cash=100.0, initial_day=0)
        self.assertEqual(dd, 0.0)
        self.assertEqual(peak, 120.0)

    def test_with_drawdown(self):
        curve = [(1, 100.0), (2, 120.0), (3, 90.0), (4, 110.0)]
        dd, start, end, peak, valley = calc_max_drawdown(curve, initial_cash=100.0, initial_day=0)
        # peak=120 at day 2, valley=90 at day 3, dd=(120-90)/120=0.25
        self.assertEqual(dd, 0.25)
        self.assertEqual(start, 2)
        self.assertEqual(end, 3)
        self.assertEqual(peak, 120.0)
        self.assertEqual(valley, 90.0)

    def test_empty_curve(self):
        dd, start, end, peak, valley = calc_max_drawdown([], initial_cash=100000.0, initial_day=0)
        self.assertEqual(dd, 0.0)
        self.assertEqual(start, 0)
        self.assertEqual(end, 0)
        self.assertEqual(peak, 100000.0)
        self.assertEqual(valley, 100000.0)

    def test_drawdown_after_new_peak(self):
        # 先回撤再创新高，回撤应基于历史最高
        curve = [(1, 100.0), (2, 150.0), (3, 110.0), (4, 200.0), (5, 140.0)]
        dd, start, end, peak, valley = calc_max_drawdown(curve, initial_cash=100.0, initial_day=0)
        # 历史峰值 200 at day 4，谷值 140 at day 5，dd=(200-140)/200=0.3
        self.assertEqual(dd, 0.3)
        self.assertEqual(start, 4)
        self.assertEqual(end, 5)


class TestLoadPrices(unittest.TestCase):
    """测试 load_prices 加载行情数据。"""

    def test_load_sample_prices(self):
        csv_path = os.path.join(DRAFT_DIR, "..", "01-需求", "sample_prices.csv")
        csv_path = os.path.abspath(csv_path)
        prices = load_prices(csv_path)
        self.assertEqual(len(prices), 300)
        self.assertEqual(prices[0], (1, 10.50))
        self.assertEqual(prices[-1], (300, 17.05))


class TestRunBacktest(unittest.TestCase):
    """测试 run_backtest 完整回测流程（集成测试）。"""

    def setUp(self):
        csv_path = os.path.join(DRAFT_DIR, "..", "01-需求", "sample_prices.csv")
        csv_path = os.path.abspath(csv_path)
        self.prices = load_prices(csv_path)

    def test_default_ma5_ma10(self):
        data = run_backtest(self.prices, 5, 10, 100000.0)
        m = data["metrics"]
        self.assertEqual(data["short"], 5)
        self.assertEqual(data["long"], 10)
        self.assertGreater(m["total_return"], 0)
        self.assertGreater(m["win_rate"], 0)
        self.assertGreaterEqual(m["sell_count"], 1)

    def test_ma5_ma20(self):
        data = run_backtest(self.prices, 5, 20, 100000.0)
        m = data["metrics"]
        self.assertEqual(data["short"], 5)
        self.assertEqual(data["long"], 20)
        self.assertEqual(m["max_drawdown"], 6.20)

    def test_ma10_ma30(self):
        data = run_backtest(self.prices, 10, 30, 100000.0)
        m = data["metrics"]
        self.assertEqual(data["short"], 10)
        self.assertEqual(data["long"], 30)
        self.assertGreaterEqual(m["trade_count"], 0)

    def test_equity_curve_length(self):
        data = run_backtest(self.prices, 5, 10, 100000.0)
        # 从 long=10 开始，到第 300 天，共 300 - 10 = 290 个点
        self.assertEqual(len(data["equity_curve"]), len(self.prices) - 10)

    def test_final_value_consistency(self):
        data = run_backtest(self.prices, 5, 10, 100000.0)
        m = data["metrics"]
        self.assertEqual(m["final_value"], data["equity_curve"][-1]["equity"])


if __name__ == "__main__":
    unittest.main()
