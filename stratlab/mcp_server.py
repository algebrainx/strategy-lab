"""Minimal MCP server over stdio (newline-delimited JSON-RPC 2.0), standard library only.

Implements: initialize, notifications/initialized, ping, tools/list, tools/call.
stdout carries ONLY protocol messages; diagnostics go to stderr.
"""
import json
import sys

from . import __version__, report, service
from . import strategies as S

SUPPORTED = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = "2024-11-05"
MAX_LINE = 1_000_000

_DATA_PROPS = {
    "data_source": {"type": "string", "enum": ["synthetic", "csv"], "default": "synthetic",
                    "description": "synthetic = seeded generated market (clearly labelled SYNTHETIC); csv = file inside STRATLAB_DATA_DIR"},
    "seed": {"type": "integer", "default": 42},
    "regime": {"type": "string", "enum": ["trend", "range", "highvol", "mixed"], "default": "mixed"},
    "bars": {"type": "integer", "minimum": 30, "maximum": service.MAX_BARS, "default": 750},
    "csv_path": {"type": "string", "description": "Relative path of a .csv inside the data directory"},
}
_COST_PROPS = {
    "fee_bps": {"type": "number", "minimum": 0, "maximum": 500, "default": 5},
    "slippage_bps": {"type": "number", "minimum": 0, "maximum": 500, "default": 2},
    "size_fraction": {"type": "number", "minimum": 0.01, "maximum": 1, "default": 1},
    "allow_short": {"type": "boolean", "default": False},
    "atr_stop": {"type": "number", "minimum": 0.5, "maximum": 20, "description": "ATR(14) multiple for a protective stop"},
}


def _schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


TOOLS = [
    {"name": "list_strategies", "description": "List the available strategies (name, family, one-line description).",
     "inputSchema": _schema({})},
    {"name": "describe_strategy", "description": "Parameter schema, defaults and optimisation grid of one strategy.",
     "inputSchema": _schema({"strategy": {"type": "string"}}, ["strategy"])},
    {"name": "run_backtest", "description": "Run one backtest (signal at close, fill at next open). Default data is SYNTHETIC. Results are not predictions.",
     "inputSchema": _schema(dict({"strategy": {"type": "string"}, "params": {"type": "object"}}, **_DATA_PROPS, **_COST_PROPS), ["strategy"])},
    {"name": "compare_strategies", "description": "Backtest several strategies (default all) on the same data and rank by Sharpe.",
     "inputSchema": _schema(dict({"strategies": {"type": "array", "items": {"type": "string"}}}, **_DATA_PROPS, **_COST_PROPS))},
    {"name": "optimize_strategy", "description": "Grid search with in-sample/out-of-sample split, or walk-forward. Results are prone to overfitting.",
     "inputSchema": _schema(dict({"strategy": {"type": "string"}, "grid": {"type": "object", "description": "param -> list of values; default = strategy grid"},
                                  "walk_forward": {"type": "boolean", "default": False}, "split": {"type": "number", "default": 0.7},
                                  "objective": {"type": "string", "enum": ["sharpe", "sortino", "calmar", "total_return"], "default": "sharpe"},
                                  "train_bars": {"type": "integer", "default": 250}, "test_bars": {"type": "integer", "default": 60}},
                                 **_DATA_PROPS, **_COST_PROPS), ["strategy"])},
    {"name": "generate_gallery", "description": "Write the static HTML strategy gallery (synthetic data) to a file inside the data directory.",
     "inputSchema": _schema({"output_path": {"type": "string", "default": "strategy-gallery.html"},
                             "seed": {"type": "integer", "default": 42}, "bars": {"type": "integer", "default": 750}})},
]


class ToolError(Exception):
    pass


def _data(a):
    return service.load_data(a.get("data_source", "synthetic"), a.get("seed", 42), a.get("regime"),
                             a.get("bars", 750), a.get("csv_path"), restrict_dir=service.data_dir())


def _costs(a):
    return service.clean_costs(a.get("fee_bps", 5.0), a.get("slippage_bps", 2.0), a.get("size_fraction", 1.0),
                               a.get("allow_short", False), a.get("atr_stop"))


def _need(a, key):
    if key not in a:
        raise ValueError("missing required argument: %s" % key)
    return a[key]


def _compact(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def call_tool(name, a):
    """Returns (summary_text, payload)."""
    if name == "list_strategies":
        rows = [{"name": n, "family": S.get(n).family, "title": S.get(n).title} for n in S.names()]
        return "%d strategies available." % len(rows), {"strategies": rows}
    if name == "describe_strategy":
        d = S.get(_need(a, "strategy")).describe()
        return "%s: %s" % (d["name"], d["description"]), d
    if name == "run_backtest":
        r = service.run(_need(a, "strategy"), _data(a), a.get("params"), _costs(a))
        return service.summarize(r), service.trim_run(r)
    if name == "compare_strategies":
        d = service.compare(a.get("strategies"), _data(a), _costs(a))
        best = d["results"][0]
        return ("Compared %d strategies on %s%s; best Sharpe: %s (%.2f). Backtests are not predictions." % (
            len(d["results"]), d["data"]["symbol"], " [SYNTHETIC]" if d["data"]["synthetic"] else "",
            best["strategy"], best["metrics"]["sharpe"]), d)
    if name == "optimize_strategy":
        d = service.do_optimize(_need(a, "strategy"), _data(a), a.get("grid"), bool(a.get("walk_forward", False)),
                                a.get("split", 0.7), a.get("objective", "sharpe"), a.get("train_bars", 250),
                                a.get("test_bars", 60), _costs(a))
        return "OVERFITTING WARNING: " + d["warning"] + " (mode: %s, %d combinations evaluated)" % (d["mode"], d["evaluated"]), d
    if name == "generate_gallery":
        path = service.safe_path(a.get("output_path", "strategy-gallery.html"), service.data_dir(), (".html",))
        path.parent.mkdir(parents=True, exist_ok=True)
        html = report.build_html(a.get("seed", 42), a.get("bars", 750))
        path.write_text(html, encoding="utf-8", newline="\n")
        return "Wrote gallery (SYNTHETIC demo data) to %s" % path, {"path": str(path), "bytes": len(html.encode("utf-8"))}
    raise KeyError(name)


def _result(id_, result):
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_, code, message):
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def handle(msg):
    """Handle one decoded JSON-RPC message; returns a response dict or None (notification)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        id_ = msg.get("id") if isinstance(msg, dict) and isinstance(msg.get("id"), (int, str)) else None
        return _error(id_, -32600, "Invalid Request")
    method, id_, params = msg["method"], msg.get("id"), msg.get("params") or {}
    is_note = "id" not in msg
    if not isinstance(params, dict):
        return None if is_note else _error(id_, -32602, "params must be an object")
    if method == "initialize":
        want = params.get("protocolVersion")
        return _result(id_, {"protocolVersion": want if want in SUPPORTED else DEFAULT_PROTOCOL,
                             "capabilities": {"tools": {}},
                             "serverInfo": {"name": "strategy-lab", "version": __version__},
                             "instructions": "Local backtesting tools. Default data is SYNTHETIC; results are not predictions or financial advice."})
    if method == "ping":
        return None if is_note else _result(id_, {})
    if method.startswith("notifications/"):
        return None
    if is_note:
        return None
    if method == "tools/list":
        return _result(id_, {"tools": TOOLS})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            return _error(id_, -32602, "Unknown tool: %s" % (name,))
        if not isinstance(args, dict):
            return _error(id_, -32602, "arguments must be an object")
        try:
            summary, payload = call_tool(name, args)
            return _result(id_, {"content": [{"type": "text", "text": summary + "\n" + _compact(payload)}]})
        except (ValueError, KeyError, OSError, TypeError) as e:
            m = str(e.args[0]) if isinstance(e, KeyError) and e.args else str(e)
            return _result(id_, {"content": [{"type": "text", "text": "Error: " + m}], "isError": True})
        except Exception:
            return _result(id_, {"content": [{"type": "text", "text": "Error: internal error"}], "isError": True})
    return _error(id_, -32601, "Method not found: %s" % method)


def serve(stdin=None, stdout=None):
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    print("strategy-lab MCP server ready (stdio)", file=sys.stderr, flush=True)
    for raw in stdin:
        if not raw.strip():
            continue
        if len(raw) > MAX_LINE:
            resp = _error(None, -32600, "Message too large")
        else:
            try:
                resp = handle(json.loads(raw.decode("utf-8")))
            except (json.JSONDecodeError, UnicodeDecodeError):
                resp = _error(None, -32700, "Parse error")
        if resp is not None:
            stdout.write((json.dumps(resp, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8"))
            stdout.flush()
