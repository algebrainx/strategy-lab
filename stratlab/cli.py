"""Command line interface: python -m stratlab <command>."""
import argparse
import json
import sys

from . import __version__, data as D, report, service
from . import strategies as S


def _data_args(p):
    p.add_argument("--symbol", help="synthetic symbol: SYN-TREND, SYN-RANGE, SYN-VOL, SYN-MIX (default SYN-MIX)")
    p.add_argument("--csv", help="path to an OHLCV CSV file (otherwise SYNTHETIC data is used)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--regime", choices=D.REGIMES)
    p.add_argument("--bars", type=int, default=750)
    p.add_argument("--periods-per-year", type=int, default=252)


def _cost_args(p):
    p.add_argument("--fee-bps", type=float, default=5.0)
    p.add_argument("--slippage-bps", type=float, default=2.0)
    p.add_argument("--size-fraction", type=float, default=1.0)
    p.add_argument("--short", action="store_true", help="allow short positions")
    p.add_argument("--atr-stop", type=float, help="protective stop at N x ATR(14)")


def _load(a):
    return service.load_data("csv" if a.csv else "synthetic", a.seed, a.regime, a.bars, a.csv, a.symbol)


def _costs(a):
    return service.clean_costs(a.fee_bps, a.slippage_bps, a.size_fraction, a.short, a.atr_stop)


def _emit(a, obj, text):
    print(json.dumps(obj, indent=2) if a.json else text)


def _table(rows, header):
    w = [max(len(str(r[i])) for r in rows + [header]) for i in range(len(header))]
    line = lambda r: "  ".join(str(c).ljust(w[i]) for i, c in enumerate(r))
    return "\n".join([line(header), "  ".join("-" * x for x in w)] + [line(r) for r in rows])


def _note(data):
    return "\n[%s]" % D.SYNTHETIC_NOTICE if data.synthetic else ""


def build_parser():
    p = argparse.ArgumentParser(prog="stratlab", description="Local backtesting engine, strategy gallery and MCP server. "
                                "Backtests are not predictions; demo data is synthetic; not financial advice.")
    p.add_argument("--version", action="version", version="stratlab " + __version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list", help="list strategies"); s.add_argument("--json", action="store_true")
    s = sub.add_parser("run", help="run one backtest"); s.add_argument("strategy")
    s.add_argument("--params", help="JSON object, e.g. '{\"fast\":10,\"slow\":40}'"); _data_args(s); _cost_args(s)
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("compare", help="compare strategies on the same data"); s.add_argument("strategies", nargs="*")
    _data_args(s); _cost_args(s); s.add_argument("--json", action="store_true")
    s = sub.add_parser("optimize", help="grid search with IS/OOS split or walk-forward"); s.add_argument("strategy")
    s.add_argument("--grid", help="JSON object param -> list of values"); s.add_argument("--split", type=float, default=0.7)
    s.add_argument("--walk-forward", action="store_true"); s.add_argument("--train-bars", type=int, default=250)
    s.add_argument("--test-bars", type=int, default=60); s.add_argument("--objective", default="sharpe")
    _data_args(s); _cost_args(s); s.add_argument("--json", action="store_true")
    s = sub.add_parser("gallery", help="write the static HTML gallery (synthetic data)")
    s.add_argument("-o", "--output", default="strategy-gallery.html"); s.add_argument("--seed", type=int, default=42)
    s.add_argument("--bars", type=int, default=750); s.add_argument("--json", action="store_true")
    s = sub.add_parser("serve", help="serve the gallery + JSON API")
    s.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 inside a container; no authentication!")
    s.add_argument("--port", type=int, default=8765)
    sub.add_parser("mcp", help="run the MCP server on stdio")
    s = sub.add_parser("sample-data", help="write a SYNTHETIC sample CSV")
    s.add_argument("-o", "--output", default="data/sample.csv"); s.add_argument("--seed", type=int, default=42)
    s.add_argument("--regime", choices=D.REGIMES, default="mixed"); s.add_argument("--bars", type=int, default=500)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        return _dispatch(a) or 0
    except (ValueError, KeyError, OSError) as e:
        print("error: %s" % (e.args[0] if isinstance(e, KeyError) and e.args else e), file=sys.stderr)
        return 2


def _dispatch(a):
    if a.cmd == "list":
        rows = [(n, S.get(n).family, S.get(n).title) for n in S.names()]
        _emit(a, [{"name": r[0], "family": r[1], "title": r[2]} for r in rows], _table(rows, ("name", "family", "title")))
    elif a.cmd == "run":
        data = _load(a)
        params = json.loads(a.params) if a.params else None
        r = service.run(a.strategy, data, params, _costs(a), a.periods_per_year)
        if a.json:
            print(json.dumps(service.trim_run(r), indent=2))
        else:
            m = r["metrics"]
            print(service.summarize(r))
            print(_table([(k, m[k]) for k in m], ("metric", "value")) + _note(data))
            print("params: %s | costs: %s" % (r["params"], r["costs"]))
    elif a.cmd == "compare":
        data = _load(a)
        d = service.compare(a.strategies, data, _costs(a), a.periods_per_year)
        rows = [(x["strategy"], x["family"], "%.1f%%" % (x["metrics"]["total_return"] * 100), x["metrics"]["sharpe"],
                 "%.1f%%" % (x["metrics"]["max_drawdown"] * 100), x["metrics"]["trades"]) for x in d["results"]]
        _emit(a, d, "%s, %d bars, ranked by Sharpe\n" % (data.symbol, len(data)) +
              _table(rows, ("strategy", "family", "return", "sharpe", "max_dd", "trades")) + _note(data))
    elif a.cmd == "optimize":
        data = _load(a)
        grid = json.loads(a.grid) if a.grid else None
        d = service.do_optimize(a.strategy, data, grid, a.walk_forward, a.split, a.objective, a.train_bars,
                                a.test_bars, _costs(a), a.periods_per_year)
        if a.json:
            print(json.dumps(d, indent=2))
        elif d["mode"] == "walk_forward":
            print("!! " + d["warning"])
            rows = [(w["test"][0], w["params"], w["in_sample"]["sharpe"], w["out_of_sample"]["sharpe"],
                     "%.1f%%" % (w["out_of_sample"]["total_return"] * 100)) for w in d["windows"]]
            print(_table(rows, ("test from", "chosen params", "IS sharpe", "OOS sharpe", "OOS return")))
            o = d["stitched_out_of_sample"]
            print("stitched OOS: return %.1f%%, sharpe %.2f, max dd %.1f%%, trades %d" % (
                o["total_return"] * 100, o["sharpe"], o["max_drawdown"] * 100, o["trades"]) + _note(data))
        else:
            print("!! " + d["warning"])
            keys = ("total_return", "sharpe", "max_drawdown", "trades", "win_rate", "buy_hold_return")
            rows = [(k, d["in_sample"].get(k), d["out_of_sample"].get(k)) for k in keys]
            print("best params (chosen on in-sample only): %s  [%d combos, objective=%s]" % (
                d["best_params"], d["evaluated"], d["objective"]))
            print(_table(rows, ("metric", "in-sample", "out-of-sample")) + _note(data))
    elif a.cmd == "gallery":
        html = report.build_html(a.seed, a.bars)
        with open(a.output, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(html)
        _emit(a, {"path": a.output, "bytes": len(html.encode("utf-8"))}, "wrote %s (%d KB, SYNTHETIC data)" % (a.output, len(html) // 1024))
    elif a.cmd == "serve":
        from . import server
        server.serve(a.host, a.port)
    elif a.cmd == "mcp":
        from . import mcp_server
        mcp_server.serve()
    elif a.cmd == "sample-data":
        s = D.write_sample_csv(a.output, a.seed, a.regime, a.bars)
        print("wrote %s (%d bars). %s" % (a.output, len(s), D.SYNTHETIC_NOTICE))
