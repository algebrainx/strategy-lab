"""Parameter search with an in-sample / out-of-sample split and walk-forward analysis.

OVERFITTING WARNING: searching a grid and keeping the best result is data mining. The
in-sample number is optimistic by construction; the out-of-sample number is only one more
draw from the same history. Neither is a forecast. Treat large IS/OOS gaps as a red flag.

Each parameter combination is backtested once over the full history (indicators are
causal, so bars after a window never influence results inside it). Metrics for a window
are computed from the slice of that run; trades are attributed by entry bar.
"""
from . import engine, metrics
from . import strategies as S

OVERFIT_WARNING = (
    "WARNING: parameters were selected by searching a grid on historical data. In-sample results are "
    "optimistic by construction (overfitting / data mining). Out-of-sample results are one more look at "
    "the same history, not a forecast. Do not trade on this."
)
OBJECTIVES = ("sharpe", "sortino", "calmar", "total_return")


def segment_metrics(result, data, a, b, ppy=252):
    trades = [t for t in result.trades if a <= t["entry_idx"] < b]
    return metrics.compute(result.equity[a:b], trades, result.positions[a:b], data.close[a:b], ppy)


def _run_grid(strategy, data, combos, costs):
    runs, skipped = [], 0
    for c in combos:
        try:
            p = S.validate_params(strategy, c)
            sig = strategy.func(data, **p)
        except ValueError:
            skipped += 1
            continue
        runs.append((p, engine.backtest(data, sig, **costs)))
    if not runs:
        raise ValueError("no valid parameter combination in the grid")
    return runs, skipped


def _score(m, objective):
    v = m.get(objective)
    return float("-inf") if v is None else v


def optimize(strategy_name, data, grid=None, split=0.7, objective="sharpe", costs=None,
             max_grid=500, ppy=252):
    if objective not in OBJECTIVES:
        raise ValueError("objective must be one of %s" % ", ".join(OBJECTIVES))
    if not 0.3 <= split <= 0.9:
        raise ValueError("split must be between 0.3 and 0.9")
    strategy = S.get(strategy_name)
    k = int(len(data) * split)
    if k < 60 or len(data) - k < 30:
        raise ValueError("not enough bars for this split (need >= 60 in-sample and >= 30 out-of-sample)")
    combos = S.expand_grid(strategy, grid, max_grid) if (grid or strategy.grid) else [{}]
    runs, skipped = _run_grid(strategy, data, combos, costs or {})
    scored = []
    for p, r in runs:
        scored.append((_score(segment_metrics(r, data, 0, k, ppy), objective), p, r))
    scored.sort(key=lambda x: -x[0])
    _, bp, br = scored[0]
    ism, oosm = segment_metrics(br, data, 0, k, ppy), segment_metrics(br, data, k, len(data), ppy)
    return {
        "mode": "in_sample_out_of_sample", "warning": OVERFIT_WARNING, "strategy": strategy_name,
        "objective": objective, "split_index": k, "in_sample_bars": k, "out_of_sample_bars": len(data) - k,
        "in_sample_range": [data.dates[0], data.dates[k - 1]], "out_of_sample_range": [data.dates[k], data.dates[-1]],
        "evaluated": len(runs), "skipped_invalid": skipped, "best_params": bp,
        "in_sample": metrics.rounded(ism), "out_of_sample": metrics.rounded(oosm),
        "objective_gap": round(_score(ism, objective) - _score(oosm, objective), 4),
        "top": [{"params": p, "in_sample_" + objective: round(s, 4),
                 "out_of_sample_" + objective: round(_score(segment_metrics(r, data, k, len(data), ppy), objective), 4)}
                for s, p, r in scored[:5]],
        "synthetic": data.synthetic,
    }


def walk_forward(strategy_name, data, grid=None, train_bars=250, test_bars=60, objective="sharpe",
                 costs=None, max_grid=500, max_windows=60, ppy=252):
    if objective not in OBJECTIVES:
        raise ValueError("objective must be one of %s" % ", ".join(OBJECTIVES))
    if train_bars < 60 or test_bars < 20:
        raise ValueError("train_bars must be >= 60 and test_bars >= 20")
    strategy = S.get(strategy_name)
    n = len(data)
    if train_bars + test_bars > n:
        raise ValueError("train_bars + test_bars exceeds the number of bars (%d)" % n)
    combos = S.expand_grid(strategy, grid, max_grid) if (grid or strategy.grid) else [{}]
    runs, skipped = _run_grid(strategy, data, combos, costs or {})
    windows, stitched, oos_trades, oos_pos = [], [1.0], [], []
    start = 0
    first_b = None
    while start + train_bars + test_bars <= n and len(windows) < max_windows:
        a, b, c = start, start + train_bars, start + train_bars + test_bars
        best = max(runs, key=lambda pr: _score(segment_metrics(pr[1], data, a, b, ppy), objective))
        p, r = best
        ism, oosm = segment_metrics(r, data, a, b, ppy), segment_metrics(r, data, b, c, ppy)
        eq = r.equity
        for j in range(b, c):
            stitched.append(stitched[-1] * eq[j] / eq[j - 1])
        oos_trades += [t for t in r.trades if b <= t["entry_idx"] < c]
        oos_pos += r.positions[b:c]
        first_b = b if first_b is None else first_b
        windows.append({"train": [data.dates[a], data.dates[b - 1]], "test": [data.dates[b], data.dates[c - 1]],
                        "params": p, "in_sample": metrics.rounded({k: v for k, v in ism.items()
                                                                   if k in ("total_return", "sharpe", "max_drawdown", "trades")}),
                        "out_of_sample": metrics.rounded({k: v for k, v in oosm.items()
                                                          if k in ("total_return", "sharpe", "max_drawdown", "trades")})})
        start += test_bars
    if not windows:
        raise ValueError("no walk-forward window fits the data")
    last_c = start - test_bars + train_bars + test_bars
    agg = metrics.compute(stitched, oos_trades, oos_pos, data.close[first_b:last_c], ppy)
    return {"mode": "walk_forward", "warning": OVERFIT_WARNING, "strategy": strategy_name, "objective": objective,
            "train_bars": train_bars, "test_bars": test_bars, "windows": windows, "evaluated": len(runs),
            "skipped_invalid": skipped, "stitched_out_of_sample": metrics.rounded(agg),
            "synthetic": data.synthetic}
