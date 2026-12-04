"""Pure-python technical indicators.

Every function is causal: output[i] depends only on input[0..i]. Warm-up positions are None.
"""
import math


def sma(values, n):
    if n < 1:
        raise ValueError("period must be >= 1")
    out = [None] * len(values)
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def ema(values, n):
    """EMA seeded with the SMA of the first n usable values; leading None values are skipped."""
    if n < 1:
        raise ValueError("period must be >= 1")
    out = [None] * len(values)
    start = 0
    while start < len(values) and values[start] is None:
        start += 1
    seed_idx = start + n - 1
    if seed_idx >= len(values):
        return out
    alpha = 2.0 / (n + 1)
    prev = sum(values[start:start + n]) / n
    out[seed_idx] = prev
    for i in range(seed_idx + 1, len(values)):
        prev = values[i] * alpha + prev * (1.0 - alpha)
        out[i] = prev
    return out


def rsi(values, n=14):
    """Wilder RSI. First value at index n."""
    out = [None] * len(values)
    if len(values) <= n:
        return out
    gain = loss = 0.0
    for i in range(1, n + 1):
        d = values[i] - values[i - 1]
        gain += max(d, 0.0)
        loss += max(-d, 0.0)
    avg_g, avg_l = gain / n, loss / n
    out[n] = _rsi_value(avg_g, avg_l)
    for i in range(n + 1, len(values)):
        d = values[i] - values[i - 1]
        avg_g = (avg_g * (n - 1) + max(d, 0.0)) / n
        avg_l = (avg_l * (n - 1) + max(-d, 0.0)) / n
        out[i] = _rsi_value(avg_g, avg_l)
    return out


def _rsi_value(avg_g, avg_l):
    if avg_l == 0:
        return 100.0 if avg_g > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + avg_g / avg_l)


def true_range(high, low, close):
    tr = [high[0] - low[0]]
    for i in range(1, len(close)):
        tr.append(max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1])))
    return tr


def atr(high, low, close, n=14):
    """Wilder ATR. First value at index n-1."""
    out = [None] * len(close)
    if len(close) < n:
        return out
    tr = true_range(high, low, close)
    prev = sum(tr[:n]) / n
    out[n - 1] = prev
    for i in range(n, len(close)):
        prev = (prev * (n - 1) + tr[i]) / n
        out[i] = prev
    return out


def bollinger(values, n=20, k=2.0):
    """Returns (middle, upper, lower) using the population standard deviation."""
    mid = sma(values, n)
    up = [None] * len(values)
    lo = [None] * len(values)
    for i in range(n - 1, len(values)):
        window = values[i - n + 1:i + 1]
        m = mid[i]
        sd = math.sqrt(sum((x - m) ** 2 for x in window) / n)
        up[i] = m + k * sd
        lo[i] = m - k * sd
    return mid, up, lo


def donchian(high, low, n=20):
    """Highest high / lowest low over the n bars ending at (and including) bar i."""
    up = [None] * len(high)
    lo = [None] * len(high)
    for i in range(n - 1, len(high)):
        up[i] = max(high[i - n + 1:i + 1])
        lo[i] = min(low[i - n + 1:i + 1])
    return up, lo


def macd(values, fast=12, slow=26, signal=9):
    """Returns (macd_line, signal_line, histogram)."""
    if fast >= slow:
        raise ValueError("fast must be < slow")
    ef, es = ema(values, fast), ema(values, slow)
    line = [None if (a is None or b is None) else a - b for a, b in zip(ef, es)]
    sig = ema(line, signal)
    hist = [None if (a is None or b is None) else a - b for a, b in zip(line, sig)]
    return line, sig, hist
