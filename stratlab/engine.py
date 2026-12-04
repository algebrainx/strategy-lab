"""Bar-by-bar backtester.

Timing contract (this is what prevents lookahead):
  * A strategy produces target[i] in {-1, 0, +1} using only data up to and including bar i
    (i.e. information available at the close of bar i).
  * The engine executes that target at the OPEN of bar i+1. The signal bar's own prices are
    never used for a fill. The last bar's signal is never executed.
Costs: fee_bps is charged on traded notional, slippage_bps moves every fill against you.
"""
from dataclasses import dataclass, field
from typing import List

from . import indicators


@dataclass
class BacktestResult:
    dates: List[str]
    equity: List[float]
    positions: List[int]
    trades: List[dict]
    config: dict = field(default_factory=dict)


def _sign(x):
    return (x > 0) - (x < 0)


def backtest(data, signals, initial_cash=10000.0, fee_bps=5.0, slippage_bps=2.0,
             size_fraction=1.0, allow_short=False, atr_stop=None, atr_period=14):
    n = len(data)
    if len(signals) != n:
        raise ValueError("signals must have one entry per bar")
    if not 0 < size_fraction <= 1:
        raise ValueError("size_fraction must be in (0, 1]")
    fee, slip = fee_bps / 1e4, slippage_bps / 1e4
    atr_vals = indicators.atr(data.high, data.low, data.close, atr_period) if atr_stop else None

    cash, units = float(initial_cash), 0.0
    pending, blocked = 0, 0
    stop = None
    cur = None
    equity, positions, trades = [], [], []

    def do_fill(price, delta):
        """Trade `delta` units at raw `price`; returns (fill_price, fee_paid)."""
        nonlocal cash
        px = price * (1 + slip) if delta > 0 else price * (1 - slip)
        f = abs(delta) * px * fee
        cash -= delta * px + f
        return px, f

    def close_pos(i, price, reason):
        nonlocal units, cur, stop
        px, f = do_fill(price, -units)
        cur["fees"] += f
        pnl = cur["units"] * (px - cur["entry_price"]) - cur["fees"]
        cur.update(exit_idx=i, exit_date=data.dates[i], exit_price=px, pnl=pnl, reason=reason,
                   bars=i - cur["entry_idx"], ret=pnl / (abs(cur["units"]) * cur["entry_price"]))
        trades.append(cur)
        units, cur, stop = 0.0, None, None

    for i in range(n):
        o = data.open[i]
        if i > 0:
            target = pending
            if not allow_short and target < 0:
                target = 0
            if blocked:
                if target == blocked:
                    target = 0
                else:
                    blocked = 0
            if target != _sign(units):
                if units != 0:
                    close_pos(i, o, "signal")
                if target != 0:
                    notional = size_fraction * cash / (1 + fee)
                    px = o * (1 + slip) if target > 0 else o * (1 - slip)
                    u = target * notional / px
                    px, f = do_fill(o, u)
                    units = u
                    cur = {"side": "long" if target > 0 else "short", "entry_idx": i, "entry_date": data.dates[i],
                           "entry_price": px, "units": u, "fees": f}
                    a = atr_vals[i - 1] if atr_vals else None
                    stop = (px - target * atr_stop * a) if a is not None else None
            if units != 0 and stop is not None:
                if units > 0 and data.low[i] <= stop:
                    close_pos(i, min(o, stop), "stop")
                    blocked = 1
                elif units < 0 and data.high[i] >= stop:
                    close_pos(i, max(o, stop), "stop")
                    blocked = -1
        equity.append(cash + units * data.close[i])
        positions.append(_sign(units))
        pending = _sign(signals[i])

    if units != 0:
        close_pos(n - 1, data.close[-1], "end")
        equity[-1] = cash
    cfg = dict(initial_cash=initial_cash, fee_bps=fee_bps, slippage_bps=slippage_bps,
               size_fraction=size_fraction, allow_short=allow_short, atr_stop=atr_stop)
    return BacktestResult(list(data.dates), equity, positions, trades, cfg)
