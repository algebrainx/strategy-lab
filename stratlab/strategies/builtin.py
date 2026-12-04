"""Built-in strategies. All are long/flat unless noted; none look at future bars."""
from .. import indicators as ind
from . import register


def P(kind, default, lo, hi, desc):
    return {"type": kind, "default": default, "min": lo, "max": hi, "description": desc}


SHORT = {"type": "bool", "default": False, "description": "Go short (-1) instead of flat when bearish (needs allow_short in the engine)."}


@register("buy_and_hold", "benchmark", "Buy & hold", {}, {})
def buy_and_hold(data):
    """Be long on every bar. The benchmark every other strategy has to beat after costs."""
    return [1] * len(data)


@register("sma_cross", "trend", "SMA crossover",
          {"fast": P("int", 20, 2, 200, "Fast SMA period"), "slow": P("int", 50, 3, 400, "Slow SMA period"), "short": SHORT},
          {"fast": [5, 10, 20, 30], "slow": [40, 60, 100, 150]})
def sma_cross(data, fast, slow, short):
    """Long while the fast SMA of closes is above the slow SMA, otherwise flat (or short)."""
    if fast >= slow:
        raise ValueError("fast must be < slow")
    f, s = ind.sma(data.close, fast), ind.sma(data.close, slow)
    off = -1 if short else 0
    return [0 if (a is None or b is None) else (1 if a > b else off) for a, b in zip(f, s)]


@register("ema_cross_trend_filter", "trend", "EMA crossover + trend filter",
          {"fast": P("int", 12, 2, 100, "Fast EMA period"), "slow": P("int", 26, 3, 200, "Slow EMA period"),
           "trend": P("int", 100, 10, 400, "Trend-filter EMA period; entries only above it")},
          {"fast": [8, 12, 16], "slow": [26, 40], "trend": [100, 150, 200]})
def ema_cross_trend_filter(data, fast, slow, trend):
    """Long when fast EMA > slow EMA and the close is above a long EMA; flat otherwise."""
    if fast >= slow:
        raise ValueError("fast must be < slow")
    f, s, t = ind.ema(data.close, fast), ind.ema(data.close, slow), ind.ema(data.close, trend)
    out = []
    for a, b, c, px in zip(f, s, t, data.close):
        out.append(1 if None not in (a, b, c) and a > b and px > c else 0)
    return out


@register("rsi_reversion", "mean-reversion", "RSI mean reversion",
          {"period": P("int", 14, 2, 100, "RSI period"), "oversold": P("float", 30.0, 1, 49, "Enter long below this RSI"),
           "exit_level": P("float", 55.0, 50, 99, "Exit when RSI rises above this")},
          {"period": [7, 14, 21], "oversold": [20, 25, 30, 35], "exit_level": [50, 55, 65]})
def rsi_reversion(data, period, oversold, exit_level):
    """Buy weakness: enter long when RSI drops below `oversold`, exit once it recovers above `exit_level`."""
    r = ind.rsi(data.close, period)
    out, pos = [], 0
    for v in r:
        if v is not None:
            if pos == 0 and v < oversold:
                pos = 1
            elif pos == 1 and v > exit_level:
                pos = 0
        out.append(pos)
    return out


@register("bollinger_meanrev", "mean-reversion", "Bollinger mean reversion",
          {"period": P("int", 20, 5, 200, "Band period"), "k": P("float", 2.0, 0.5, 4.0, "Band width in standard deviations")},
          {"period": [10, 20, 30], "k": [1.5, 2.0, 2.5]})
def bollinger_meanrev(data, period, k):
    """Enter long when the close falls below the lower band, exit when it returns to the middle band."""
    mid, _, lo = ind.bollinger(data.close, period, k)
    out, pos = [], 0
    for c, m, l in zip(data.close, mid, lo):
        if m is not None:
            if pos == 0 and c < l:
                pos = 1
            elif pos == 1 and c >= m:
                pos = 0
        out.append(pos)
    return out


@register("donchian_breakout", "breakout", "Donchian breakout",
          {"entry": P("int", 20, 5, 200, "Breakout lookback (bars before the signal bar)"),
           "exit": P("int", 10, 2, 100, "Exit lookback for the trailing low")},
          {"entry": [10, 20, 40, 55], "exit": [5, 10, 20]})
def donchian_breakout(data, entry, exit):
    """Long when the close exceeds the highest high of the previous `entry` bars; exit below the previous `exit`-bar low."""
    hi, _ = ind.donchian(data.high, data.low, entry)
    _, lo = ind.donchian(data.high, data.low, exit)
    out, pos = [], 0
    for i, c in enumerate(data.close):
        if i > 0:
            if pos == 0 and hi[i - 1] is not None and c > hi[i - 1]:
                pos = 1
            elif pos == 1 and lo[i - 1] is not None and c < lo[i - 1]:
                pos = 0
        out.append(pos)
    return out


@register("macd_momentum", "momentum", "MACD momentum",
          {"fast": P("int", 12, 2, 100, "Fast EMA"), "slow": P("int", 26, 3, 200, "Slow EMA"),
           "signal": P("int", 9, 2, 100, "Signal EMA"), "short": SHORT},
          {"fast": [8, 12], "slow": [21, 26, 35], "signal": [5, 9]})
def macd_momentum(data, fast, slow, signal, short):
    """Long while the MACD line is above its signal line (histogram > 0), otherwise flat (or short)."""
    _, _, hist = ind.macd(data.close, fast, slow, signal)
    off = -1 if short else 0
    return [0 if h is None else (1 if h > 0 else off) for h in hist]
