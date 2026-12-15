"""Retirement, finality and accounting regressions on the captured Calibration run."""

from pathlib import Path
import unittest

from pdp.closeout import cloud, load, load_rows, chain_exit, receipts
from pdp.ledger import charges
from pdp.experiment import assess
from pdp.rpc import Reads

OWNED = Path(__file__).resolve().parents[1] / "evidence" / "owned"
OBS = OWNED / "observations"


class ExitChecks(unittest.TestCase):
    def setUp(self):
        self.events = load_rows(OWNED / "events.jsonl")
        self.closed = load(OBS / "cleaned.json")
        bundle = load(OWNED / "run.json")
        self.original = assess(bundle, Reads(records=bundle["rpc"]))

    def test_cloud_inventory_and_budget(self):
        report = cloud(self.events, OWNED)
        self.assertEqual(report["seconds_to_final_inventory"], 58127)
        self.assertLess(report["shaped_scenario_usd"], 15)
        self.assertEqual(report["subtotal_usd"], 5.25)

    def test_disk_remaining_breaks_teardown(self):
        [e for e in self.events if e["action"] == "cloud inventory"][-1]["counts"][
            "disks"
        ] = 1
        with self.assertRaisesRegex(ValueError, "inventory"):
            cloud(self.events, OWNED)

    def test_scheduled_timer_does_not_prove_deletion(self):
        events = [e for e in self.events if not e["action"].startswith("delete pdp-")]
        with self.assertRaisesRegex(ValueError, "missing cloud record"):
            cloud(events, OWNED)

    def test_termination_is_not_complete_settlement(self):
        record = next(
            x
            for x in map(load, OBS.glob("close-scan-*.json"))
            if x["rows"] == self.closed
        )
        record["rows"][0]["settled_through"] -= 1
        with self.assertRaisesRegex(ValueError, "mismatched service closure"):
            chain_exit(record, self.original)

    def test_unconfirmed_withdrawal(self):
        txs = load(OBS / "txs-final.json")
        txs["rows"][-1]["finalized"] = False
        with self.assertRaisesRegex(ValueError, "transaction receipt mismatch"):
            receipts(txs, self.events, self.original, self.closed)

    def test_charges_include_one_time_events(self):
        data = load(OBS / "all-charges.json")
        rows = charges(
            Reads(records=data["rpc"]), 4332282, data["stop"], [71255, 71256]
        )
        self.assertEqual(
            sum(int(e["gross"]) for e in rows if e["kind"] == "one-time"),
            84000000000000000,
        )
        self.assertEqual(sum(int(e["gross"]) for e in rows), 86666719650138240)
        self.assertEqual(len(rows), 14)

    def test_reject_duplicate_charge(self):
        data = load(OBS / "all-charges.json")
        batch = next(v for m, p, v in data["rpc"] if m == "eth_getLogs" and v)
        batch.append(batch[0])
        with self.assertRaisesRegex(ValueError, "duplicate payment"):
            charges(Reads(records=data["rpc"]), 4332282, data["stop"], [71255, 71256])
