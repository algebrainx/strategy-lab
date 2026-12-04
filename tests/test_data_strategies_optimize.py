import os
import tempfile
import unittest

from stratlab import data as D, engine, optimize, service
from stratlab import strategies as S


class DataTests(unittest.TestCase):
    def test_synthetic_deterministic_and_labelled(self):
        a, b = D.synthetic(7, "mixed", 200), D.synthetic(7, "mixed", 200)
        self.assertEqual(a.close, b.close)
        self.assertNotEqual(a.close, D.synthetic(8, "mixed", 200).close)
        self.assertTrue(a.synthetic)
        self.assertIn("SYNTHETIC", a.describe()["notice"])
        for i in range(len(a)):
            self.assertGreaterEqual(a.high[i], max(a.open[i], a.close[i]))
            self.assertLessEqual(a.low[i], min(a.open[i], a.close[i]))

    def test_regimes_differ_in_volatility(self):
        def vol(s):
            r = [s.close[i] / s.close[i - 1] - 1 for i in range(1, len(s))]
            m = sum(r) / len(r)
            return (sum((x - m) ** 2 for x in r) / len(r)) ** 0.5
        self.assertGreater(vol(D.synthetic(1, "highvol", 500)), 1.8 * vol(D.synthetic(1, "range", 500)))

    def test_csv_roundtrip_and_flexible_columns(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.csv")
            s = D.write_sample_csv(p, 5, "trend", 100)
            back = D.load_csv(p)
            self.assertEqual(back.close, s.close)
            self.assertFalse(back.synthetic)
            q = os.path.join(d, "y.csv")
            with open(q, "w") as fh:
                fh.write("Timestamp;O;H;L;Adj Close\n")
                for i in range(40):
                    fh.write("2024-01-%02d;10;11;9;10.5\n" % (i % 28 + 1))
            self.assertEqual(len(D.load_csv(q)), 40)

    def test_csv_errors(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bad.csv")
            with open(p, "w") as fh:
                fh.write("date,open,high\n1,2,3\n")
            with self.assertRaises(ValueError):
                D.load_csv(p)
            with open(p, "w") as fh:
                fh.write("open,high,low,close\n" + "10,9,11,10\n" * 40)
            with self.assertRaises(ValueError):
                D.load_csv(p)  # high < low


class StrategyTests(unittest.TestCase):
    def test_every_strategy_runs_on_synthetic_and_csv(self):
        syn = D.synthetic(11, "mixed", 400)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            D.write_sample_csv(p, 11, "mixed", 400)
            csv = D.load_csv(p)
            for name in S.names():
                st = S.get(name)
                self.assertTrue(st.description, name)
                for data in (syn, csv):
                    sig = st.signals(data)
                    self.assertEqual(len(sig), len(data))
                    self.assertTrue(set(sig) <= {-1, 0, 1})
                    res = engine.backtest(data, sig)
                    self.assertEqual(len(res.equity), len(data))
                    self.assertTrue(all(e > 0 for e in res.equity))

    def test_defaults_valid_and_grids_expand(self):
        for name in S.names():
            st = S.get(name)
            S.validate_params(st, {})
            self.assertGreaterEqual(len(S.expand_grid(st)), 1)

    def test_param_validation(self):
        st = S.get("sma_cross")
        for bad in ({"fast": "x"}, {"fast": 1}, {"fast": 5.5}, {"nope": 1}, {"fast": True}, {"short": 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                S.validate_params(st, bad)
        with self.assertRaises(ValueError):
            st.signals(D.synthetic(1, "mixed", 100), {"fast": 50, "slow": 20})

    def test_grid_cap(self):
        with self.assertRaises(ValueError):
            S.expand_grid(S.get("sma_cross"), {"fast": list(range(2, 40)), "slow": list(range(40, 100))}, 500)

    def test_buy_and_hold_matches_asset(self):
        data = D.synthetic(2, "trend", 200)
        r = service.run("buy_and_hold", data, costs=service.clean_costs(0, 0))
        self.assertAlmostEqual(r["metrics"]["total_return"], data.close[-1] / data.open[1] - 1, places=2)


class OptimizeTests(unittest.TestCase):
    def setUp(self):
        self.data = D.synthetic(3, "mixed", 600)

    def test_split_indices(self):
        out = optimize.optimize("sma_cross", self.data, split=0.7)
        k = out["split_index"]
        self.assertEqual(k, 420)
        self.assertEqual(out["in_sample_bars"] + out["out_of_sample_bars"], 600)
        self.assertEqual(out["in_sample_range"][1], self.data.dates[k - 1])
        self.assertEqual(out["out_of_sample_range"][0], self.data.dates[k])
        self.assertIn("overfitting", out["warning"].lower())

    def test_selection_ignores_out_of_sample_data(self):
        base = optimize.optimize("sma_cross", self.data, split=0.7)
        other = D.synthetic(3, "mixed", 600)
        k = base["split_index"]
        for arr in (other.open, other.high, other.low, other.close):   # corrupt only the OOS part
            for i in range(k, len(arr)):
                arr[i] = arr[i] * (1.5 if i % 2 else 0.7)
        again = optimize.optimize("sma_cross", other, split=0.7)
        self.assertEqual(again["best_params"], base["best_params"])
        self.assertEqual(again["in_sample"], base["in_sample"])
        self.assertNotEqual(again["out_of_sample"], base["out_of_sample"])

    def test_walk_forward_windows_do_not_overlap_train(self):
        out = optimize.walk_forward("rsi_reversion", self.data, train_bars=200, test_bars=100)
        self.assertEqual(len(out["windows"]), 4)
        d = self.data.dates
        self.assertEqual(out["windows"][0]["train"], [d[0], d[199]])
        self.assertEqual(out["windows"][0]["test"], [d[200], d[299]])
        self.assertEqual(out["windows"][1]["train"][0], d[100])
        for w in out["windows"]:
            self.assertLess(w["train"][1], w["test"][0])

    def test_limits_and_errors(self):
        with self.assertRaises(ValueError):
            optimize.optimize("sma_cross", self.data, grid={"fast": list(range(2, 60)), "slow": list(range(60, 120))})
        with self.assertRaises(ValueError):
            optimize.optimize("sma_cross", D.synthetic(1, "mixed", 60))
        with self.assertRaises(ValueError):
            optimize.walk_forward("sma_cross", self.data, train_bars=500, test_bars=500)
        with self.assertRaises(ValueError):
            optimize.optimize("sma_cross", self.data, objective="profit")


class PathSafetyTests(unittest.TestCase):
    def test_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("../x.csv", "..\\x.csv", "sub/../../x.csv", os.path.abspath(os.path.join(d, "..", "o.csv")), "a\0.csv", ""):
                with self.assertRaises(service.PathError, msg=repr(bad)):
                    service.safe_path(bad, d, (".csv",))
            ok = service.safe_path("sub/ok.csv", d, (".csv",))
            self.assertTrue(str(ok).startswith(os.path.realpath(d)))
            with self.assertRaises(service.PathError):
                service.safe_path("x.exe", d, (".csv",))


if __name__ == "__main__":
    unittest.main()
