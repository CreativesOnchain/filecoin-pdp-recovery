"""Regression checks over real captured RPC data. Mutations stay in memory."""

import json
import unittest
from collections import Counter
from pdp.reports import historical, ROOT
from pdp.audit import audit
from pdp.collect_history import START, STOP, IDS
from pdp.rpc import Reads, key
from pdp.chain import MOVE, PROOF, view


class Mainnet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = historical()
        cls.by_id = {s["dataset"]: s for s in cls.report["sets"]}

    def fresh(self):
        return Reads(records=json.loads((ROOT / "captures/mainnet.json").read_bytes()))

    def test_real_event_count_and_periods(self):
        periods = [p for s in self.by_id.values() for p in s["periods"]]
        self.assertEqual(
            Counter(p["proof"] for p in periods), {"SUCCESS": 232, "OVERDUE": 58, "PENDING": 25}
        )
        self.assertTrue(all(s["first_after_retarget"] for s in self.by_id.values()))
        self.assertEqual(self.report["verdict"], "INCONCLUSIVE")

    def test_first_window_decisions(self):
        self.assertEqual(
            {r["dataset"] for r in self.report["first_window"] if r["decision"] == "FAIL"},
            {550, 851, 1477, 1492, 1607},
        )
        self.assertEqual(self.report["metrics"]["expired_misses_after_retarget"], 23)

    def test_cello_same_provider_different_recovery(self):
        self.assertEqual(
            {
                i: len(s["unproven_after_change"])
                for i, s in self.by_id.items()
                if s["current"]["provider"] == 36
            },
            {1493: 0, 1477: 4, 1492: 4, 1607: 4},
        )

    def test_event_not_field_boundary(self):
        item = self.by_id[1655]
        self.assertEqual(item["moves"][0]["epoch"], 6602726)
        self.assertEqual(item["first_after_retarget"]["epoch"], 6605353)
        self.assertEqual([e["epoch"] for e in item["proofs"] if e["epoch"] < 6602726][-1], 6602473)
        self.assertEqual([r["rail"] for r in item["rails"]], [2743, 3518])
        self.assertEqual(item["rails"][0]["final"]["maps_to"], 0)

    def test_worker_rotation_is_not_retarget(self):
        self.assertEqual([i for i, s in self.by_id.items() if not s["worker_changed"]], [1225])
        self.assertTrue(all(len(s["moves"]) == 1 for s in self.by_id.values()))

    def test_no_double_count_at_rail_change(self):
        for s in self.by_id.values():
            parts = [seg for p in s["periods"] for seg in p["segments"]]
            self.assertEqual(sum(p["through"] - p["after"] for p in parts), STOP - START + 1)
            self.assertTrue(all(a["through"] == b["after"] for a, b in zip(parts, parts[1:])))

    def test_settlement_coverage(self):
        events = [
            (s["dataset"], r["rail"], e["through"])
            for s in self.by_id.values()
            for r in s["rails"]
            for e in r["settlement_events"]
        ]
        self.assertEqual(
            sorted(events),
            [
                (1225, 2160, 6597013),
                (1429, 3300, 6621807),
                (1655, 3518, 6611170),
                (1655, 3518, 6619810),
            ],
        )
        self.assertEqual(self.report["metrics"]["unreconciled_rails"], 0)
        self.assertFalse(self.by_id[851]["rails"][1]["settlement_events"])

    def test_851_timing_and_manual_scope(self):
        self.assertEqual(self.report["case851"]["bits"], [1] + [0] * 16 + [1])
        self.assertEqual(self.by_id[851]["first_after_retarget"]["epoch"], 6614498)
        self.assertEqual(self.by_id[851]["operator_action"], "REPORTED")
        self.assertEqual(self.by_id[550]["operator_action"], "UNKNOWN")

    def test_missing_move_rejected(self):
        c = self.fresh()
        for k, logs in c.records.items():
            if MOVE in k and logs:
                logs.pop()
                break
        with self.assertRaises(ValueError):
            audit(c, 314, START, STOP, IDS)

    def test_chain_or_rail_substitution(self):
        c = self.fresh()
        c.records[key(*view(314, STOP, "mapping", 3518))] = "0x" + format(1493, "064x")
        with self.assertRaisesRegex(ValueError, "mapping"):
            audit(c, 314, START, STOP, IDS)

    def test_replayed_log_rejected(self):
        c = self.fresh()
        for k, logs in c.records.items():
            if PROOF in k and logs:
                logs.append(logs[0])
                break
        with self.assertRaisesRegex(ValueError, "duplicate log"):
            audit(c, 314, START, STOP, IDS)

    def test_calibration_config(self):
        s = self.report["calibration_settings"]
        self.assertEqual(
            (s["chain"], s["period"], s["window"], s["challenge_finality"]), (314159, 240, 20, 10)
        )
        self.assertEqual(s["registration_attoFIL"], 5 * 10**18)
