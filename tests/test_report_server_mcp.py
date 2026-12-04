import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from stratlab import report, server
from stratlab import strategies as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = report.build_html(seed=5, bars=300)

    def test_cards_and_no_external_urls(self):
        data = json.loads(re.search(r"var DATA = (\{.*?\});\nvar \$", self.html, re.S).group(1).replace("<\\/", "</"))
        self.assertEqual(len(data["cards"]), len(S.names()) * 4)
        titles = {c["title"] for c in data["cards"]}
        self.assertIn("SMA crossover", titles)
        self.assertTrue(all(c["synthetic"] for c in data["cards"]))
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)
        self.assertNotRegex(self.html, r"<(script|link|img|iframe)[^>]+(src|href)=")

    def test_page_features(self):
        for needle in ("SYNTHETIC", "NOT predictions", "Not financial advice", 'id="q"', 'id="fsh"', 'id="fdd"',
                       'id="sort"', "<dialog", "<svg"):
            self.assertIn(needle, self.html)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.make_server("127.0.0.1", 0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["STRATLAB_DATA_DIR"] = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); cls.tmp.cleanup()
        os.environ.pop("STRATLAB_DATA_DIR", None)

    def get(self, path, headers=None):
        req = urllib.request.Request(self.base + path, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_index_and_headers(self):
        code, h, body = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn(b"strategy-lab", body)
        self.assertIsNone(h.get("Access-Control-Allow-Origin"))
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])

    def test_strategies(self):
        code, _, body = self.get("/api/strategies")
        d = json.loads(body)
        self.assertEqual(code, 200)
        self.assertEqual({s["name"] for s in d["strategies"]}, set(S.names()))

    def test_backtest(self):
        code, _, body = self.get('/api/backtest?strategy=sma_cross&symbol=SYN-TREND&params={"fast":5,"slow":30}&bars=300')
        d = json.loads(body)
        self.assertEqual(code, 200, d)
        self.assertEqual(d["params"]["fast"], 5)
        self.assertTrue(d["data"]["synthetic"])
        self.assertIn("sharpe", d["metrics"])

    def test_validation_errors(self):
        for q in ("/api/backtest", "/api/backtest?strategy=nope", "/api/backtest?strategy=sma_cross&params=%5B%5D",
                  "/api/backtest?strategy=sma_cross&params=%7Bbad", '/api/backtest?strategy=sma_cross&params={"fast":-1}',
                  "/api/backtest?strategy=sma_cross&bars=99999999", "/api/backtest?strategy=sma_cross&symbol=AAPL",
                  "/api/backtest?strategy=sma_cross&csv=../../etc/passwd", "/api/backtest?strategy=sma_cross&csv=%2Fetc%2Fpasswd",
                  "/api/backtest?strategy=sma_cross&fee_bps=abc"):
            code, _, body = self.get(q)
            self.assertEqual(code, 400, q)
            self.assertIn("error", json.loads(body))

    def test_limits_and_methods(self):
        self.assertEqual(self.get("/nope")[0], 404)
        self.assertEqual(self.get("/" + "a" * 3000)[0], 414)
        self.assertEqual(self.get("/", {"Host": "evil.example"})[0], 403)
        req = urllib.request.Request(self.base + "/api/strategies", data=b"x", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(cm.exception.code, 405)


class MCPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with open(os.path.join(cls.tmp.name, "m.csv"), "w") as fh:
            from stratlab import data as D
            D.write_sample_csv(fh.name, 9, "mixed", 400)
        env = dict(os.environ, STRATLAB_DATA_DIR=cls.tmp.name, PYTHONPATH=ROOT)
        cls.p = subprocess.Popen([sys.executable, "-m", "stratlab", "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, env=env, cwd=ROOT)
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.p.stdin.close(); cls.p.wait(timeout=10); cls.p.stdout.close(); cls.tmp.cleanup()

    def rpc(self, method, params=None, note=False, raw=None):
        msg = raw if raw is not None else {"jsonrpc": "2.0", "method": method}
        if raw is None:
            if not note:
                MCPTests.n += 1
                msg["id"] = MCPTests.n
            if params is not None:
                msg["params"] = params
        self.p.stdin.write((msg if isinstance(msg, str) else json.dumps(msg)).encode() + b"\n")
        self.p.stdin.flush()
        if note:
            return None
        line = self.p.stdout.readline()
        self.assertTrue(line.endswith(b"\n"))
        return json.loads(line)

    def call(self, name, args=None):
        return self.rpc("tools/call", {"name": name, "arguments": args or {}})

    def text(self, r):
        self.assertNotIn("error", r, r)
        return r["result"]["content"][0]["text"]

    def test_01_handshake(self):
        r = self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-03-26")
        self.assertIn("tools", r["result"]["capabilities"])
        self.assertEqual(r["result"]["serverInfo"]["name"], "strategy-lab")
        self.rpc("notifications/initialized", note=True)
        r = self.rpc("initialize", {"protocolVersion": "1999-01-01"})
        self.assertEqual(r["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(self.rpc("ping")["result"], {})

    def test_02_tools_list(self):
        tools = self.rpc("tools/list")["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"list_strategies", "describe_strategy", "run_backtest",
                                                       "compare_strategies", "optimize_strategy", "generate_gallery"})
        for t in tools:
            self.assertEqual(t["inputSchema"]["type"], "object")

    def test_03_tools_call(self):
        self.assertIn("buy_and_hold", self.text(self.call("list_strategies")))
        self.assertIn("fast", self.text(self.call("describe_strategy", {"strategy": "sma_cross"})))
        t = self.text(self.call("run_backtest", {"strategy": "sma_cross", "params": {"fast": 5, "slow": 30}, "bars": 300}))
        summary, payload = t.split("\n", 1)
        self.assertIn("SYNTHETIC", summary)
        self.assertIn("sharpe", json.loads(payload)["metrics"])
        t = self.text(self.call("run_backtest", {"strategy": "rsi_reversion", "data_source": "csv", "csv_path": "m.csv"}))
        self.assertNotIn("SYNTHETIC data]", t.split("\n")[0])
        self.assertIn("results", self.text(self.call("compare_strategies", {"bars": 300})))
        t = self.text(self.call("optimize_strategy", {"strategy": "sma_cross", "bars": 400}))
        self.assertIn("OVERFITTING", t)
        t = self.text(self.call("optimize_strategy", {"strategy": "sma_cross", "bars": 500, "walk_forward": True, "train_bars": 200, "test_bars": 100}))
        self.assertIn("walk_forward", t)
        t = self.text(self.call("generate_gallery", {"output_path": "out/g.html", "bars": 250}))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "out", "g.html")))

    def test_04_errors(self):
        r = self.rpc("no/such/method")
        self.assertEqual(r["error"]["code"], -32601)
        self.assertEqual(self.rpc("x", raw="{not json")["error"]["code"], -32700)
        self.assertEqual(self.rpc("x", raw={"jsonrpc": "2.0", "id": 99})["error"]["code"], -32600)
        self.assertEqual(self.call("nope")["error"]["code"], -32602)
        r = self.call("run_backtest", {"strategy": "nope"})
        self.assertTrue(r["result"]["isError"])
        r = self.call("run_backtest", {"strategy": "sma_cross", "params": {"fast": -3}})
        self.assertTrue(r["result"]["isError"])
        r = self.call("run_backtest", {})
        self.assertTrue(r["result"]["isError"])
        r = self.call("run_backtest", {"strategy": "sma_cross", "bars": 10 ** 7})
        self.assertTrue(r["result"]["isError"])
        r = self.call("optimize_strategy", {"strategy": "sma_cross", "grid": {"fast": list(range(2, 60)), "slow": list(range(60, 120))}})
        self.assertTrue(r["result"]["isError"])
        self.assertEqual(self.rpc("ping")["result"], {})  # still alive

    def test_05_path_traversal(self):
        for p in ("../secret.csv", "..\\secret.csv", "/etc/passwd", "C:\\Windows\\win.ini", "sub/../../x.csv"):
            r = self.call("run_backtest", {"strategy": "sma_cross", "data_source": "csv", "csv_path": p})
            self.assertTrue(r["result"]["isError"], p)
            self.assertIn("Error", r["result"]["content"][0]["text"])
        for p in ("../evil.html", "/tmp/evil.html", "ok.exe", "..\\evil.html"):
            r = self.call("generate_gallery", {"output_path": p, "bars": 250})
            self.assertTrue(r["result"]["isError"], p)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.tmp.name), "evil.html")))

    def test_06_unknown_notification_is_silent(self):
        self.rpc("some/notification", note=True)
        self.assertEqual(self.rpc("ping")["result"], {})


if __name__ == "__main__":
    unittest.main()
