"""Run with python -m unittest -v. All tests are offline."""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import recovery as r


def saved(height):
    return json.loads((r.SOURCE / f"{height}.json").read_text(encoding="utf-8"))


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.a = saved(r.HEIGHTS[0])
        self.b = saved(r.HEIGHTS[3])

    def parsed(self, a):
        return r.parse(a, a["block"], a["ids"], r.FIELDS)

    def test_rebuild(self):
        rows = r.replay()
        self.assertEqual(len(rows), 125)
        self.assertEqual({x["provider"] for x in rows}, {1, 2, 36, 37})
        self.assertEqual([sum(x["state"] == "advanced" and x["epoch"] == h for x in rows)
                          for h in r.HEIGHTS], [0, 4, 20, 20, 25])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"rebuilt.csv"
            with redirect_stdout(io.StringIO()):
                r.report(rows, path)
            self.assertEqual(path.read_bytes(), (r.ROOT/"pilot.csv").read_bytes())

    def test_unreadable(self):
        self.a["results"][4][0] = False
        with self.assertRaises(ValueError):
            self.parsed(self.a)

    def test_missing_subcall(self):
        self.a["results"].pop()
        with self.assertRaises(ValueError):
            self.parsed(self.a)

    def test_wrong_abi(self):
        self.a["results"][0][1] = self.a["results"][0][1][:-64]
        with self.assertRaises(ValueError):
            self.parsed(self.a)

    def test_wrong_id(self):
        self.a["results"][0] = self.a["results"][4]
        with self.assertRaises(ValueError):
            self.parsed(self.a)

    def test_wrong_target(self):
        self.a["calls"][0][0] = r.PDP
        with self.assertRaises(ValueError):
            self.parsed(self.a)

    def test_wrong_chain(self):
        self.a["chain_id"] = 314159
        with self.assertRaises(ValueError):
            self.parsed(self.a)

    def test_no_survivorship_bias(self):
        a, b = self.parsed(self.a), self.parsed(self.b)
        b.pop(550)
        with self.assertRaises(ValueError):
            r.compare({1: a, 2: b})

    def test_ended_needs_review(self):
        a, b = self.parsed(self.a), self.parsed(self.b)
        b[851]["end"] = 6611640
        row = r.compare({1: {851: a[851]}, 2: {851: b[851]}})[1]
        self.assertEqual(row["state"], "review_lifecycle")

    def test_same_provider_two_outcomes(self):
        rows = r.compare({1: self.parsed(self.a), 2: self.parsed(self.b)})
        states = {x["dataset"]: x["state"] for x in rows if x["epoch"] == 2 and x["provider"] == 36}
        self.assertEqual(states, {1493: "advanced", 1477: "unchanged", 1492: "unchanged", 1607: "unchanged"})

    def test_provider_changed(self):
        b = self.parsed(self.b)
        b[851]["provider"] = 100
        with self.assertRaises(ValueError):
            r.compare({1: self.parsed(self.a), 2: b})

    def test_empty_selection(self):
        with self.assertRaises(ValueError):
            r.observe("", [], [1, 2])

    def test_false_pass_on_changed_return(self):
        with patch("recovery.direct", return_value="0x" + "00"*32):
            with self.assertRaisesRegex(ValueError, "disagreement"):
                r.replay("mock")

    def test_full_rpc_path_on_saved_data(self):
        index = {}
        for f in r.SOURCE.glob("*.json"):
            data = json.loads(f.read_text(encoding="utf-8"))
            for (to, payload), (ok, value) in zip(data["calls"], data["results"]):
                self.assertTrue(ok)
                index[to, payload, hex(data["block"])] = value

        class Responder(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                ask = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if ask["method"] == "eth_chainId":
                    result = hex(314)
                elif ask["method"] == "eth_call":
                    call, height = ask["params"]
                    result = index[call["to"], call["data"], height]
                else:
                    raise AssertionError("Unexpected RPC call")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(dict(id=ask["id"], result=result, jsonrpc="2.0")).encode())

        with HTTPServer(("127.0.0.1", 0), Responder) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, {"FILECOIN_RPC_URL": "http://127.0.0.1:%d" % server.server_port}):
                    url = r.endpoint()
                    self.assertEqual(r.replay(url), r.replay())
                    test = r.observe(url, [550, 1493, 851], [6594000, 6611647])
                    self.assertEqual([e["state"] for e in test[-3:]], ["unchanged", "advanced", "unchanged"])
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
