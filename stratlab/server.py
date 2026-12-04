"""Local HTTP server: serves the gallery and a small read-only JSON API.

Defaults: binds 127.0.0.1, no CORS headers, GET only, bounded URL length, validated inputs,
Host-header check on loopback binds (DNS-rebinding guard). There is no authentication - do not
expose it to untrusted networks.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import report, service
from . import strategies as S

MAX_URL = 2048
MAX_PARAMS_JSON = 1000
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"


class Handler(BaseHTTPRequestHandler):
    server_version = "stratlab"
    sys_version = ""

    def log_message(self, fmt, *args):
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, separators=(",", ":")))

    def _err(self, code, msg):
        self._json(code, {"error": msg})

    def _method_not_allowed(self):
        self.send_response(405)
        self.send_header("Allow", "GET")
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _method_not_allowed

    def do_GET(self):
        if len(self.path) > MAX_URL:
            return self._err(414, "URL too long")
        if self.server.loopback_only:
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0] if not (self.headers.get("Host") or "").endswith("]") \
                else (self.headers.get("Host") or "")
            if host not in LOOPBACK_HOSTS:
                return self._err(403, "unexpected Host header")
        u = urlsplit(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query, max_num_fields=20).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self._send(200, self.server.gallery(), "text/html; charset=utf-8")
            if u.path == "/api/health":
                return self._json(200, {"ok": True})
            if u.path == "/api/strategies":
                return self._json(200, {"strategies": [S.get(n).describe() for n in S.names()],
                                        "symbols": ["SYN-TREND", "SYN-RANGE", "SYN-VOL", "SYN-MIX"],
                                        "disclaimer": service.DISCLAIMER})
            if u.path == "/api/backtest":
                return self._json(200, self._backtest(q))
            return self._err(404, "not found")
        except (ValueError, KeyError) as e:
            return self._err(400, str(e.args[0]) if isinstance(e, KeyError) else str(e))
        except Exception:  # never leak internals
            return self._err(500, "internal error")

    def _backtest(self, q):
        name = q.get("strategy")
        if not name:
            raise ValueError("strategy is required")
        raw = q.get("params", "{}")
        if len(raw) > MAX_PARAMS_JSON:
            raise ValueError("params too long")
        try:
            params = json.loads(raw)
        except json.JSONDecodeError:
            raise ValueError("params must be a JSON object")
        if not isinstance(params, dict):
            raise ValueError("params must be a JSON object")
        def fnum(key, default, cast=float):
            try:
                return cast(q[key]) if key in q else default
            except ValueError:
                raise ValueError("%s must be a number" % key)
        data = service.load_data("csv" if "csv" in q else "synthetic", fnum("seed", 42, int), q.get("regime"),
                                 fnum("bars", 750, int), q.get("csv"), q.get("symbol"), restrict_dir=service.data_dir())
        costs = service.clean_costs(fnum("fee_bps", 5.0), fnum("slippage_bps", 2.0), fnum("size_fraction", 1.0),
                                    q.get("allow_short") == "true", fnum("atr_stop", None))
        r = service.run(name, data, params, costs)
        full = q.get("full") == "true"
        out = {k: v for k, v in r.items() if k not in ("trades", "equity", "dates", "positions")}
        out["equity"] = [round(e, 2) for e in r["equity"][::max(1, len(r["equity"]) // 300)]]
        out["trades_total"] = len(r["trades"])
        if full:
            out["trades"] = r["trades"][:500]
        return out


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, verbose=False):
        super().__init__(addr, Handler)
        self.verbose = verbose
        self.loopback_only = addr[0] in ("127.0.0.1", "localhost", "::1")
        self._html = None
        self._lock = threading.Lock()

    def gallery(self):
        with self._lock:
            if self._html is None:
                self._html = report.build_html()
            return self._html


def make_server(host="127.0.0.1", port=8765, verbose=False):
    return Server((host, port), verbose)


def serve(host="127.0.0.1", port=8765):
    srv = make_server(host, port, True)
    print("strategy-lab gallery: http://%s:%d/  (Ctrl+C to stop; synthetic demo data)" % (host, srv.server_address[1]))
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("WARNING: bound to a non-loopback address; there is no authentication.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
