"""Shared high-level operations used by the CLI, HTTP server and MCP server."""
import os
from pathlib import Path

from . import data as D
from . import engine, metrics, optimize
from . import strategies as S

MAX_BARS = D.MAX_BARS
MAX_GRID = 500
DISCLAIMER = ("Backtests are not predictions. Costs are modelled simply. Not financial advice. "
              "No live trading in this project.")


class PathError(ValueError):
    pass


def data_dir():
    return os.environ.get("STRATLAB_DATA_DIR") or "data"


def safe_path(rel, base=None, suffixes=None, must_exist=False):
    """Resolve `rel` inside the allowed directory `base`; reject anything that escapes it (.., symlinks, absolute paths elsewhere)."""
    base_p = Path(base or data_dir()).resolve()
    if not isinstance(rel, str) or not rel or "\0" in rel:
        raise PathError("invalid path")
    cand = Path(rel)
    cand = (cand if cand.is_absolute() else base_p / cand).resolve()
    try:
        cand.relative_to(base_p)
    except ValueError:
        raise PathError("path must stay inside the allowed data directory")
    if suffixes and cand.suffix.lower() not in suffixes:
        raise PathError("file type must be one of: %s" % ", ".join(suffixes))
    if must_exist and not cand.is_file():
        raise PathError("file not found in the data directory")
    return cand


def load_data(source="synthetic", seed=42, regime=None, bars=750, csv_path=None, symbol=None, restrict_dir=None):
    """restrict_dir=None means unrestricted CSV paths (local CLI only); servers always pass a directory."""
    if not isinstance(bars, int) or isinstance(bars, bool) or not 30 <= bars <= MAX_BARS:
        raise ValueError("bars must be an integer between 30 and %d" % MAX_BARS)
    if source == "csv":
        if not csv_path:
            raise ValueError("csv_path is required for source=csv")
        p = safe_path(csv_path, restrict_dir, (".csv",), True) if restrict_dir is not None else Path(csv_path)
        return D.load_csv(str(p), symbol)
    if source != "synthetic":
        raise ValueError("source must be 'synthetic' or 'csv'")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    if symbol and symbol.upper() in D.SYNTHETIC_SYMBOLS and not regime:
        regime = D.SYNTHETIC_SYMBOLS[symbol.upper()]
    elif symbol and symbol.upper() not in D.SYNTHETIC_SYMBOLS:
        raise ValueError("unknown symbol %r; synthetic symbols: %s" % (symbol, ", ".join(D.SYNTHETIC_SYMBOLS)))
    return D.synthetic(seed, regime or "mixed", bars)


def clean_costs(fee_bps=5.0, slippage_bps=2.0, size_fraction=1.0, allow_short=False, atr_stop=None):
    def num(v, name, lo, hi):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ValueError("%s must be a number between %s and %s" % (name, lo, hi))
        return float(v)
    c = {"fee_bps": num(fee_bps, "fee_bps", 0, 500), "slippage_bps": num(slippage_bps, "slippage_bps", 0, 500),
         "size_fraction": num(size_fraction, "size_fraction", 0.01, 1.0), "allow_short": bool(allow_short),
         "atr_stop": None if atr_stop in (None, 0) else num(atr_stop, "atr_stop", 0.5, 20)}
    return c


def run(strategy, data, params=None, costs=None, ppy=252):
    st = S.get(strategy)
    p = S.validate_params(st, params)
    res = engine.backtest(data, st.func(data, **p), **(costs or clean_costs()))
    m = metrics.compute(res.equity, res.trades, res.positions, data.close, ppy)
    return {"strategy": strategy, "family": st.family, "params": p, "data": data.describe(),
            "costs": res.config, "metrics": metrics.rounded(m), "trades": res.trades,
            "equity": res.equity, "dates": res.dates, "positions": res.positions,
            "metric_notes": metrics.METRIC_NOTES, "disclaimer": DISCLAIMER}


def compare(names, data, costs=None, ppy=252):
    rows = []
    for n in names or S.names():
        r = run(n, data, None, costs, ppy)
        rows.append({"strategy": n, "family": r["family"], "metrics": r["metrics"]})
    rows.sort(key=lambda r: -r["metrics"]["sharpe"])
    return {"data": data.describe(), "ranked_by": "sharpe", "results": rows, "disclaimer": DISCLAIMER}


def do_optimize(strategy, data, grid=None, walk_forward=False, split=0.7, objective="sharpe",
                train_bars=250, test_bars=60, costs=None, ppy=252):
    if walk_forward:
        out = optimize.walk_forward(strategy, data, grid, train_bars, test_bars, objective, costs, MAX_GRID, ppy=ppy)
    else:
        out = optimize.optimize(strategy, data, grid, split, objective, costs, MAX_GRID, ppy)
    out["data"] = data.describe()
    return out


def trim_run(r, max_trades=10, equity_points=40):
    """Compact view of a run() result for terminals and LLM tool output."""
    eq = r["equity"]
    step = max(1, len(eq) // equity_points)
    out = {k: v for k, v in r.items() if k not in ("trades", "equity", "dates", "positions")}
    out["equity_sample"] = [round(e, 2) for e in eq[::step]]
    out["trades_total"] = len(r["trades"])
    out["trades_first"] = [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in t.items()
                            if k in ("side", "entry_date", "entry_price", "exit_date", "exit_price", "pnl", "reason")}
                           for t in r["trades"][:max_trades]]
    return out


def summarize(r):
    m = r["metrics"]
    tag = " [SYNTHETIC data]" if r["data"]["synthetic"] else ""
    return ("%s on %s%s: return %.1f%%, Sharpe %.2f, max drawdown %.1f%%, %d trades (buy&hold %.1f%%). "
            "Backtest, not a prediction." % (r["strategy"], r["data"]["symbol"], tag, m["total_return"] * 100,
                                            m["sharpe"], m["max_drawdown"] * 100, m["trades"],
                                            m.get("buy_hold_return", 0) * 100))
