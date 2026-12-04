import math
import unittest

from stratlab import indicators as ind


class IndicatorTests(unittest.TestCase):
    def test_sma(self):
        self.assertEqual(ind.sma([1, 2, 3, 4, 5], 3), [None, None, 2, 3, 4])

    def test_ema_seeded_with_sma(self):
        out = ind.ema([1, 2, 3, 4, 5], 3)  # alpha 0.5, seed = mean(1,2,3) = 2
        self.assertEqual(out[:2], [None, None])
        self.assertAlmostEqual(out[2], 2.0)
        self.assertAlmostEqual(out[3], 3.0)
        self.assertAlmostEqual(out[4], 4.0)

    def test_rsi_wilder(self):
        out = ind.rsi([1, 2, 3, 2, 3], 2)
        self.assertEqual(out[:2], [None, None])
        self.assertAlmostEqual(out[2], 100.0)
        self.assertAlmostEqual(out[3], 50.0)
        self.assertAlmostEqual(out[4], 75.0)

    def test_atr_wilder(self):
        h, l, c = [10, 12, 11, 13], [8, 9, 9, 10], [9, 11, 10, 12]
        out = ind.atr(h, l, c, 2)
        self.assertIsNone(out[0])
        self.assertAlmostEqual(out[1], 2.5)
        self.assertAlmostEqual(out[2], 2.25)
        self.assertAlmostEqual(out[3], 2.625)

    def test_bollinger_population_std(self):
        mid, up, lo = ind.bollinger([1, 2, 3], 3, 2.0)
        sd = math.sqrt(2 / 3)
        self.assertAlmostEqual(mid[2], 2.0)
        self.assertAlmostEqual(up[2], 2 + 2 * sd)
        self.assertAlmostEqual(lo[2], 2 - 2 * sd)
        self.assertIsNone(up[1])

    def test_donchian(self):
        up, lo = ind.donchian([1, 3, 2, 5], [4, 2, 3, 1], 2)
        self.assertEqual(up, [None, 3, 3, 5])
        self.assertEqual(lo, [None, 2, 2, 1])

    def test_macd(self):
        line, sig, hist = ind.macd([1, 2, 3, 4, 5, 6], 2, 3, 2)
        self.assertIsNone(line[1])
        self.assertAlmostEqual(line[2], 0.5)
        self.assertAlmostEqual(line[3], 0.5)
        self.assertAlmostEqual(sig[3], 0.5)
        self.assertAlmostEqual(hist[3], 0.0)

    def test_macd_constant_series_is_zero(self):
        line, _, _ = ind.macd([5.0] * 60)
        self.assertAlmostEqual(line[-1], 0.0)

    def test_causality(self):
        """Appending future data must not change past indicator values."""
        import random
        rng = random.Random(1)
        v = [100 + rng.gauss(0, 1) for _ in range(80)]
        for fn in (lambda x: ind.sma(x, 10), lambda x: ind.ema(x, 10), lambda x: ind.rsi(x, 14),
                   lambda x: ind.bollinger(x, 10)[1], lambda x: ind.macd(x)[2]):
            full, part = fn(v), fn(v[:50])
            self.assertEqual(full[:50], part)


if __name__ == "__main__":
    unittest.main()
