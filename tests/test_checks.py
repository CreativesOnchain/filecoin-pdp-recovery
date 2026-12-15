"""Synthetic unit and integration inputs only. No fixtures here are mainnet or Calibration evidence."""

import copy
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

from pdp.rpc import Reads, key
from pdp.chain import PROOF, MOVE, SETTLE, NETWORKS, view, header, word
from pdp.content import payload, identity, ROLES, cid_bytes, cid_string, measure, retrieval, hostname
from pdp.experiment import GENESIS, CREATED, assess, mark, score, NET
from pdp.audit import accepted, classify
from pdp.reports import write
from pdp.history import ROOT, verify


def abi(*w):
    return "0x" + "".join(word(i)[2:] for i in w)


def fixture():
    """Two disjoint owned-provider identities. Exercise the same RPC replay path as the live runner."""
    p, f, pay, reg = NETWORKS[NET]
    start, end = 1001, 1750
    pair = {}
    c = Reads()
    http = {"before": {}, "after": {}}
    all_logs = []

    def put(query, val):
        c.records[key(*query)] = val

    def timestamp(h):
        return GENESIS + 30 * h

    def addblock(h):
        b = dict(number=hex(h), hash=word(h + 100000), timestamp=hex(timestamp(h)), transactions=[])
        put(header(h), b)
        return b

    for h in (start, end):
        addblock(h)
        put(view(NET, h, "config"), abi(240, 20, 5, h + 220))
        put(view(NET, h, "finality"), abi(10))
    put(("eth_getBlockByNumber", ["finalized", False]), addblock(end + 1))
    put(("eth_chainId", []), hex(NET))

    def emit(h, addr, topics, data):
        tx = word(10000 + h)
        b = addblock(h)
        b["transactions"].append(tx)
        e = dict(
            address=addr,
            topics=topics,
            blockNumber=hex(h),
            blockHash=b["hash"],
            transactionHash=tx,
            transactionIndex="0x0",
            logIndex="0x0",
            removed=False,
            data=data,
        )
        put(("eth_getTransactionReceipt", [tx]), dict(e, status="0x1", logs=[copy.deepcopy(e)]))
        all_logs.append(e)
        return tx

    for i, role in enumerate(ROLES, 1):
        rail = 40 + i
        payer = 700
        worker = 800 + i
        create = emit(900 + i, p, [CREATED, word(i), word(worker)], "0x")
        origin = "https://" + role + ".example"
        v = identity(role)
        pair[role] = dict(
            **v,
            chain=NET,
            dataset=i,
            provider=i + 30,
            payer=f"0x{payer:040x}",
            piece=0,
            origin=origin,
            creation=create,
        )
        for phase, h in (("before", 1250), ("after", 1730)):
            http[phase][role] = dict(
                role=role,
                origin=origin,
                unix=timestamp(h),
                status=200,
                path="/public/" + v["cid"],
                size=v["size"],
                sha256=v["sha256"],
                match=True,
            )
        raw = cid_bytes(payload(role))
        for h in (start, end):

            def add(name, val, *params):
                put(view(NET, h, name, *params), val)

            add("dataset", abi(rail, 0, 0, payer, worker, worker, 0, i, 0, i + 30, 0, 0, i), i)
            add("mapping", abi(i), rail)
            add(
                "rail",
                abi(
                    99,
                    payer,
                    worker,
                    int(f, 16),
                    int(f, 16),
                    7,
                    86400,
                    0,
                    1000 if h == start else 1720,
                    0,
                    0,
                    int(f, 16),
                ),
                rail,
            )
            add("activation", abi(1000), i)
            add("leaves", abi(32768), i)
            add("live", abi(1), i)
            add("listener", abi(int(f, 16)), i)
            add("cid", abi(32, 32, len(raw)) + raw.hex().ljust(128, "0"), i, 0)
            add("pieceLeaves", abi(32768), i, 0)
            add("provider", abi(32, i + 30, 64, worker, worker, 160, 192, 1, 0, 0), i + 30)
        for j in range(4):
            ok = j in (0, 2) or i == 2 and j == 1
            put(view(NET, end, "proven", i, j), abi(int(ok)))
            if ok:
                emit(1224 + 240 * j + i, p, [PROOF, word(i)], abi(32, 5, *([0, 10] * 5)))
        emit(1724 + i, pay, [SETTLE, word(rail)], abi(100, 95, 2, 3, 1720))
    for sig, addr, ids in [(PROOF, p, [1, 2]), (MOVE, f, [1, 2]), (SETTLE, pay, [41, 42])]:
        for lo in range(start + int(sig == MOVE), end + 1, 360):
            hi = min(end, lo + 359)
            q = dict(
                address=addr, fromBlock=hex(lo), toBlock=hex(hi), topics=[sig, list(map(word, ids))]
            )
            put(
                ("eth_getLogs", [q]),
                [
                    e
                    for e in all_logs
                    if e["topics"][0] == sig and lo <= int(e["blockNumber"], 16) <= hi
                ],
            )
    http["during"] = copy.deepcopy(http["before"])
    for item in http["during"].values():
        item.update(unix=timestamp(1400))
    http["during"]["target"].update(
        status=None, match=None, error="transport", size=None, sha256=None
    )
    journal = [
        mark(name, timestamp(h))
        for name, h in [("stop", 1270), ("restart", 1510), ("attest_complete", 1740)]
    ]
    # Independent finalized read while the target is still down.
    tip = 1484
    snap = copy.deepcopy(c)
    snap.records[key("eth_getBlockByNumber", ["finalized", False])] = addblock(tip)
    snap.records[key(*header(tip))] = c.records[key(*header(tip))]
    for name, ids in [
        ("dataset", [1]),
        ("cid", [1, 0]),
        ("pieceLeaves", [1, 0]),
        ("activation", [1]),
        ("config", []),
        ("proven", [1, 1]),
        ("live", [1]),
    ]:
        snap.records[key(*view(NET, tip, name, *ids))] = c.records[key(*view(NET, end, name, *ids))]
    q = dict(address=p, fromBlock=hex(1460), toBlock=hex(1480), topics=[PROOF, [word(1)]])
    snap.records[key("eth_getLogs", [q])] = []
    from pdp.experiment import detect

    decision = detect(snap, pair["target"], journal[0])
    alert = dict(observed_unix=timestamp(1500), rpc=snap.export(), decision=decision)
    return (
        dict(pair=pair, start=start, stop=end, journal=journal, http=http, alert=alert),
        c,
        all_logs,
    )


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = fixture()

    def setUp(self):
        self.b, self.c, self.events = copy.deepcopy(self.base)

    def test_integrated_pass_and_deterministic_exports(self):
        d = assess(self.b, self.c)
        self.assertEqual(
            (d["verdict"], d["seconds_from_restart"], d["missed_during_stop"]),
            ("PASS", 195 * 30, 1),
        )
        self.assertEqual(d["sets"][0]["periods"][1]["service"], "FAULTED")
        self.assertEqual(d["sets"][0]["periods"][-1]["service"], "PENDING")
        from contextlib import redirect_stdout
        import io

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            x, y = Path(tmp) / "a", Path(tmp) / "b"
            write(d, x)
            write(assess(self.b, Reads(records=self.c.export())), y)
            self.assertEqual(
                {p.name: p.read_bytes() for p in x.iterdir()},
                {p.name: p.read_bytes() for p in y.iterdir()},
            )

    def test_deadline_detection_lag(self):
        self.assertEqual(assess(self.b, self.c)["detection"]["seconds_after_deadline"], 600)

    def test_missing_live_detection(self):
        self.b.pop("alert")
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_stale_alert(self):
        self.b["alert"]["observed_unix"] = self.b["journal"][1]["unix"] - 1
        with self.assertRaisesRegex(ValueError, "stale"):
            assess(self.b, self.c)

    def test_posthoc_detection(self):
        self.b["alert"]["observed_unix"] = self.b["journal"][1]["unix"]
        with self.assertRaises(ValueError):
            assess(self.b, self.c)

    def test_mismatched_decision(self):
        self.b["alert"]["decision"]["deadline"] += 1
        with self.assertRaises(ValueError):
            assess(self.b, self.c)

    def test_cordon_requires_in_window_bytes_and_separate_mode(self):
        during = copy.deepcopy(self.b["http"]["before"]["target"])
        self.b["http"]["during"]["target"] = during
        during["unix"] = GENESIS + 30 * 1470
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")
        self.b["mode"] = "cordon"
        self.assertEqual(assess(self.b, self.c)["verdict"], "PASS")
        during["unix"] = GENESIS + 30 * 1440
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_deadline_inclusive(self):
        self.assertEqual(classify(0, 100, 100, None), ("PENDING", "PENDING"))
        self.assertEqual(classify(0, 100, 101, None), ("OVERDUE", "FAULTED"))
        self.assertEqual(classify(1, 100, 102, None), ("MISSING", "PROVEN"))
        self.assertEqual(classify(None, 100, 102, None), ("MISSING", "UNKNOWN"))
        self.assertEqual(classify(0, 100, 102, None, False), ("MISSING", "FAULTED"))

    def test_no_settlement_from_field_alone(self):
        for k, v in self.c.records.items():
            if SETTLE in k:
                v.clear()
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_wrong_rail_does_not_count(self):
        for k, v in self.c.records.items():
            if SETTLE in k:
                v[:] = [e for e in v if e["topics"][1] == word(42)]
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_content_changed(self):
        self.b["http"]["after"]["target"].update(sha256="0" * 64, match=False)
        self.assertEqual(assess(self.b, self.c)["verdict"], "FAIL")

    def test_no_evidence_of_interruption(self):
        self.b["http"].pop("during")
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_outage_probe_control(self):
        self.b["http"]["during"]["control"]["status"] = 504
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_unknown_action_history(self):
        self.b["journal"].pop()
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_manual_recovery(self):
        self.b["journal"].insert(2, mark("manual_retry", GENESIS + 30 * 1600))
        self.assertEqual(assess(self.b, self.c)["verdict"], "FAIL")

    def test_control_failure(self):
        self.b["http"]["after"]["control"]["status"] = 503
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_replacement_dataset_is_rejected(self):
        self.b["pair"]["target"]["dataset"] = 101
        with self.assertRaises(ValueError):
            assess(self.b, self.c)

    def test_same_provider_control_rejected(self):
        self.b["pair"]["target"]["provider"] = 32
        with self.assertRaises(ValueError):
            assess(self.b, self.c)

    def test_wrong_cid_on_original_id(self):
        self.c.records[key(*view(NET, 1750, "cid", 1, 0))] = abi(32, 32, 1, 0)
        with self.assertRaisesRegex(ValueError, "piece"):
            assess(self.b, self.c)

    def test_empty_or_ended_set(self):
        self.c.records[key(*view(NET, 1750, "leaves", 1))] = abi(0)
        with self.assertRaisesRegex(ValueError, "lifecycle"):
            assess(self.b, self.c)

    def test_unfinalized(self):
        self.c.records[key("eth_getBlockByNumber", ["finalized", False])]["number"] = "0x123"
        with self.assertRaisesRegex(ValueError, "finalized"):
            assess(self.b, self.c)

    def test_missing_range(self):
        self.c.records.pop(next(k for k in self.c.records if PROOF in k))
        with self.assertRaisesRegex(ValueError, "missing captured"):
            assess(self.b, self.c)

    def test_invalid_logs(self):
        e = next(e for e in self.events if e["topics"][0] == PROOF)
        for change in [
            dict(removed=True),
            dict(address=NETWORKS[314][0]),
            dict(data="0x"),
            dict(topics=[PROOF, word(2)]),
            dict(blockHash=word(0)),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                accepted(self.c, NET, dict(e, **change), 5)

    def test_bad_receipt(self):
        e = next(e for e in self.events if e["topics"][0] == PROOF)
        r = self.c.records[key("eth_getTransactionReceipt", [e["transactionHash"]])]
        r["status"] = "0x0"
        with self.assertRaisesRegex(ValueError, "receipt"):
            assess(self.b, self.c)

    def test_reorg(self):
        self.c.records[key(*header(1705))]["hash"] = word(55555)
        with self.assertRaisesRegex(ValueError, "block mismatch"):
            assess(self.b, self.c)

    def test_bitmap_without_event(self):
        for k, v in self.c.records.items():
            if PROOF in k:
                v[:] = [e for e in v if e["blockNumber"] != hex(1705)]
        self.assertEqual(assess(self.b, self.c)["verdict"], "INCONCLUSIVE")

    def test_malformed_abi_challenges(self):
        e = next(e for e in self.events if e["topics"][0] == PROOF)
        e["data"] = abi(32, 5, 0, 1)
        self.c.records[key("eth_getTransactionReceipt", [e["transactionHash"]])]["logs"] = [e]
        with self.assertRaisesRegex(ValueError, "challenges"):
            assess(self.b, self.c)

    def test_interval_still_open(self):
        d = assess(self.b, self.c)
        d["sets"][0]["proofs"].pop()
        self.assertEqual(
            score(d, self.b["journal"], self.b["http"], self.b["pair"])["verdict"], "INCONCLUSIVE"
        )

    def test_expired_two_opportunities(self):
        d = assess(self.b, self.c)
        d["stop"] = 2000
        d["sets"][0]["proofs"].pop()
        d["sets"][1]["periods"][-1]["proof"] = "SUCCESS"
        self.b["journal"][-1] = mark("attest_complete", GENESIS + 30 * 1990)
        self.assertEqual(
            score(d, self.b["journal"], self.b["http"], self.b["pair"])["verdict"], "FAIL"
        )

    def test_published_sdk_vectors(self):
        self.assertEqual(
            json.loads((ROOT / "captures/vectors.json").read_bytes()), list(map(identity, ROLES))
        )
        self.assertEqual(
            cid_string(cid_bytes(bytes(127))),
            "bafkzcibcaabdomn3tgwgrh3g532zopskstnbrd2n3sxfqbze7rxt7vqn7veigmy",
        )

    def test_origin_restrictions(self):
        for url in (
            "http://a.example",
            "https://a.example/test",
            "https://a.example:123",
            "https://user@localhost",
            "https://a.example?query",
        ):
            with self.assertRaises(ValueError):
                hostname(url)

    def test_loopback_bytes_corruption_and_redirect(self):
        origin = "https://test.example"

        class Server(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(self.server.status)
                self.end_headers()
                self.wfile.write(self.server.data)

        with HTTPServer(("127.0.0.1", 0), Server) as server:
            for status, data, want in [
                (200, payload("target"), "PASS"),
                (200, payload("control"), "FAIL"),
                (200, b"short", "FAIL"),
                (302, b"", "INCONCLUSIVE"),
            ]:
                server.status = status
                server.data = data
                thread = threading.Thread(target=server.handle_request, daemon=True)
                thread.start()
                result = measure(
                    "target", origin, HTTPConnection(*server.server_address, timeout=3)
                )
                thread.join()
                self.assertEqual(retrieval(result, "target", origin), want)

    def test_full_independent_comparison(self):
        d = json.loads((ROOT / "captures/direct.json").read_bytes())
        self.assertEqual(len(verify(Reads(records=d))), 129)
        d[1][2] = abi(0)
        with self.assertRaisesRegex(ValueError, "disagreement"):
            verify(Reads(records=d))


if __name__ == "__main__":
    unittest.main()
