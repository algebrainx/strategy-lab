"""Performance metrics. Conventions are stated in `METRIC_NOTES`."""
import math

METRIC_NOTES = (
    "Sharpe and Sortino use a risk-free rate of 0 and annualise with sqrt(periods_per_year). "
    "CAGR compounds over (bars-1)/periods_per_year years. Max drawdown is a positive fraction of the peak. "
    "Calmar is CAGR divided by max drawdown (null when either is undefined or the drawdown is zero). "
    "Ulcer index is the root mean square of the drawdown fractions over all bars. "
    "Buy & hold is the gross close-to-close return (no costs). Profit factor is null when there are no losing trades."
)


def drawdowns(equity):
    peak, out = equity[0], []
    for e in equity:
        peak = max(peak, e)
        out.append(e / peak - 1.0)
    return out


def compute(equity, trades=None, positions=None, closes=None, periods_per_year=252):
    n = len(equity)
    trades = trades or []
    m = {"bars": n}
    if n < 2:
        raise ValueError("need at least 2 equity points")
    rets = [equity[i] / equity[i - 1] - 1.0 for i in range(1, n)]
    total = equity[-1] / equity[0] - 1.0
    years = (n - 1) / periods_per_year
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1) if len(rets) > 1 else 0.0
    sd = math.sqrt(var)
    dd_dev = math.sqrt(sum(min(r, 0.0) ** 2 for r in rets) / len(rets))
    ann = math.sqrt(periods_per_year)
    dd = drawdowns(equity)
    longest = cur = 0
    for d in dd:
        cur = cur + 1 if d < 0 else 0
        longest = max(longest, cur)
    cagr = (equity[-1] / equity[0]) ** (1.0 / years) - 1.0 if years > 0 and equity[-1] > 0 else None
    max_dd = -min(dd)
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] <= 0]
    gl = -sum(l for l in losses)
    m.update(
        total_return=total,
        cagr=cagr,
        volatility=sd * ann,
        sharpe=(mean / sd * ann) if sd > 0 else 0.0,
        sortino=(mean / dd_dev * ann) if dd_dev > 0 else 0.0,
        max_drawdown=max_dd,
        calmar=(cagr / max_dd) if cagr is not None and max_dd > 0 else None,
        ulcer_index=math.sqrt(sum(d * d for d in dd) / len(dd)),
        max_drawdown_duration_bars=longest,
        trades=len(trades),
        win_rate=(len(wins) / len(trades)) if trades else None,
        profit_factor=(sum(wins) / gl) if gl > 0 else None,
        exposure=(sum(1 for p in positions if p != 0) / len(positions)) if positions else None,
    )
    if closes and len(closes) >= 2:
        m["buy_hold_return"] = closes[-1] / closes[0] - 1.0
    return m


def rounded(m, nd=4):
    return {k: (round(v, nd) if isinstance(v, float) else v) for k, v in m.items()}
