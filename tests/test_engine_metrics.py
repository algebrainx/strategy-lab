import random
import unittest

from stratlab import data as D, engine, metrics, service
from stratlab import strategies as S


def flat_series(prices, spread=0.0):
    n = len(prices)
    return D.Series("T", [str(i) for i in range(n)], list(prices), [p * (1 + spread) for p in prices],
                    [p * (1 - spread) for p in prices], list(prices), [1.0] * n, True, "test")


def random_walk(n=600, seed=3):
    rng = random.Random(seed)
    p, o, h, l, c = 100.0, [], [], [], []
    for _ in range(n):
        op = p * (1 + rng.gauss(0, 0.004))
        cl = op * (1 + rng.gauss(0, 0.012))
        o.append(op); c.append(cl); h.append(max(op, cl) * 1.002); l.append(min(op, cl) * 0.998)
        p = cl
    return D.Series("RW", [str(i) for i in range(n)], o, h, l, c, [1.0] * n, True, "test")


class EngineTests(unittest.TestCase):
    def test_fill_at_next_open(self):
        data = flat_series([100, 100, 110, 120, 120])
        data.open = [100, 100, 105, 115, 120]
        res = engine.backtest(data, [0, 1, 1, 0, 0], fee_bps=0, slippage_bps=0)
        t = res.trades[0]
        self.assertEqual(t["entry_idx"], 2)          # signal on bar 1 -> fill on bar 2
        self.assertEqual(t["entry_price"], 105)      # at the OPEN of bar 2, not close of bar 1 (100)
        self.assertEqual(t["exit_idx"], 4)           # exit signal on bar 3 -> bar 4 open
        self.assertEqual(t["exit_price"], 120)

    def test_last_bar_signal_is_never_executed(self):
        data = flat_series([100] * 10)
        res = engine.backtest(data, [0] * 9 + [1], fee_bps=0, slippage_bps=0)
        self.assertEqual(res.trades, [])

    def test_same_bar_cheat_does_not_profit(self):
        """'Go long if this bar closes up' would be a money machine with same-bar fills."""
        data = random_walk()
        sig = [1 if c > o else 0 for o, c in zip(data.open, data.close)]
        cheat = 1.0
        for o, c, s in zip(data.open, data.close, sig):
            if s:
                cheat *= c / o                      # hypothetical same-bar fill
        res = engine.backtest(data, sig, fee_bps=0, slippage_bps=0)
        honest = res.equity[-1] / res.equity[0]
        self.assertGreater(cheat, 5.0)              # the cheat really is huge
        self.assertLess(honest, 1.5)                # next-open fills remove the edge
        self.assertLess(honest, cheat / 5)

    def test_prefix_invariance_all_strategies(self):
        """Truncating the future must not change the past: no strategy looks ahead."""
        data = service.load_data(bars=400, regime="mixed")
        for name in S.names():
            st = S.get(name)
            full = engine.backtest(data, st.signals(data), allow_short=True)
            for k in (150, 301):
                part = data.slice(0, k)
                r = engine.backtest(part, st.signals(part), allow_short=True)
                self.assertEqual(full.equity[:k - 1], r.equity[:k - 1], "%s peeks ahead at k=%d" % (name, k))

    def test_fees_and_slippage_reduce_equity(self):
        data = random_walk()
        sig = S.get("sma_cross").signals(data, {"fast": 5, "slow": 20})
        free = engine.backtest(data, sig, fee_bps=0, slippage_bps=0).equity[-1]
        fees = engine.backtest(data, sig, fee_bps=20, slippage_bps=0).equity[-1]
        slip = engine.backtest(data, sig, fee_bps=0, slippage_bps=20).equity[-1]
        both = engine.backtest(data, sig, fee_bps=20, slippage_bps=20).equity[-1]
        self.assertLess(fees, free)
        self.assertLess(slip, free)
        self.assertLess(both, min(fees, slip))

    def test_exact_fee_math(self):
        data = flat_series([100] * 6)
        res = engine.backtest(data, [1, 1, 1, 1, 0, 0], initial_cash=10000, fee_bps=10, slippage_bps=0)
        # flat prices: lose exactly fee on entry notional + fee on exit notional
        t = res.trades[0]
        self.assertAlmostEqual(t["pnl"], -(10000 / 1.001 * 0.001) * 2, delta=0.02)

    def test_slippage_hits_both_sides(self):
        data = flat_series([100] * 6)
        res = engine.backtest(data, [1, 1, 1, 1, 0, 0], fee_bps=0, slippage_bps=100)
        t = res.trades[0]
        self.assertAlmostEqual(t["entry_price"], 101)
        self.assertAlmostEqual(t["exit_price"], 99)

    def test_fixed_fraction_sizing(self):
        data = flat_series([100] * 6)
        res = engine.backtest(data, [1, 1, 1, 1, 0, 0], fee_bps=0, slippage_bps=0, size_fraction=0.5)
        self.assertAlmostEqual(res.trades[0]["units"] * 100, 5000)

    def test_short_only_when_allowed(self):
        data = flat_series([100, 100, 90, 80, 80, 80])
        data.open = [100, 100, 100, 90, 80, 80]
        sig = [-1, -1, -1, 0, 0, 0]
        self.assertEqual(engine.backtest(data, sig, fee_bps=0, slippage_bps=0).trades, [])
        r = engine.backtest(data, sig, fee_bps=0, slippage_bps=0, allow_short=True)
        self.assertEqual(r.trades[0]["side"], "short")
        self.assertGreater(r.trades[0]["pnl"], 0)

    def test_atr_stop_exits_and_blocks_reentry(self):
        n = 40
        prices = [100.0] * 30 + [80.0] * 10
        data = flat_series(prices, spread=0.005)
        res = engine.backtest(data, [0] * 20 + [1] * 20, fee_bps=0, slippage_bps=0, atr_stop=2.0)
        self.assertEqual(res.trades[0]["reason"], "stop")
        self.assertEqual(len(res.trades), 1)        # constant long signal must not re-enter after the stop
        self.assertGreater(res.equity[-1], 0.7 * res.equity[0])

    def test_open_position_closed_at_end(self):
        data = flat_series([100] * 10)
        res = engine.backtest(data, [1] * 10, fee_bps=0, slippage_bps=0)
        self.assertEqual(res.trades[-1]["reason"], "end")
        self.assertAlmostEqual(res.equity[-1], 10000)


class MetricsTests(unittest.TestCase):
    def test_known_curve(self):
        eq = [100, 110, 99, 99, 120]
        m = metrics.compute(eq, [], [0, 1, 1, 1, 1], [10, 11, 9, 9, 12], periods_per_year=4)
        self.assertAlmostEqual(m["total_return"], 0.2)
        self.assertAlmostEqual(m["max_drawdown"], 0.1)
        self.assertEqual(m["max_drawdown_duration_bars"], 2)
        self.assertAlmostEqual(m["buy_hold_return"], 0.2)
        self.assertAlmostEqual(m["exposure"], 0.8)
        self.assertAlmostEqual(m["cagr"], 1.2 ** (4 / 4) - 1)
        rets = [0.1, -0.1, 0.0, 120 / 99 - 1]
        mean = sum(rets) / 4
        sd = (sum((r - mean) ** 2 for r in rets) / 3) ** 0.5
        self.assertAlmostEqual(m["sharpe"], mean / sd * 2)
        dd = (0.1 ** 2 / 4) ** 0.5
        self.assertAlmostEqual(m["sortino"], mean / dd * 2)

    def test_calmar_and_ulcer_index(self):
        eq = [100, 110, 99, 99, 120]
        m = metrics.compute(eq, [], [0, 1, 1, 1, 1], [10, 11, 9, 9, 12], periods_per_year=4)
        self.assertAlmostEqual(m["calmar"], m["cagr"] / 0.1)
        dd = [0, 0, 99 / 110 - 1, 99 / 110 - 1, 0]
        self.assertAlmostEqual(m["ulcer_index"], (sum(d * d for d in dd) / 5) ** 0.5)

    def test_calmar_none_without_drawdown_and_ulcer_zero(self):
        m = metrics.compute([100, 101, 102, 103], [], [1] * 4)
        self.assertIsNone(m["calmar"])
        self.assertEqual(m["ulcer_index"], 0.0)

    def test_trade_stats(self):
        trades = [{"pnl": 50}, {"pnl": -20}, {"pnl": 30}, {"pnl": -10}]
        m = metrics.compute([1, 2, 3], trades, [1, 1, 1])
        self.assertAlmostEqual(m["win_rate"], 0.5)
        self.assertAlmostEqual(m["profit_factor"], 80 / 30)

    def test_no_losses_profit_factor_none_and_flat_sharpe_zero(self):
        m = metrics.compute([100] * 5, [{"pnl": 5}], [0] * 5)
        self.assertIsNone(m["profit_factor"])
        self.assertEqual(m["sharpe"], 0.0)
        self.assertEqual(m["max_drawdown"], 0.0)


if __name__ == "__main__":
    unittest.main()
