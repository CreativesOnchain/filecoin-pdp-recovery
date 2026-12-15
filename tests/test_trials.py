"""Regression tests. Synthetic timing fixtures here do not constitute field evidence."""

import unittest
from pathlib import Path

from pdp.content import retrieval
from pdp.crosscheck import compare
from pdp.experiment import read_json
from pdp.lifecycle import lifecycle
from pdp.rpc import Reads
from pdp.scheduler_result import pause, read_between, evaluate

OWNED = Path(__file__).resolve().parents[1] / "evidence" / "owned"


class TrialChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = read_json(OWNED / "run.json")
        cls.other = read_json(OWNED / "observations" / "crosscheck.json")

    def test_other_endpoint_agrees(self):
        observed = compare(self.b, Reads(records=self.other["rpc"]))
        self.assertEqual(observed, self.other["review"])
        self.assertEqual(observed["verdict"], "PASS")

    def test_reject_stale_second_read(self):
        c = Reads(
            records=[
                [
                    "eth_getBlockByNumber",
                    ["finalized", False],
                    {"number": hex(self.b["stop"] - 1)},
                ]
            ]
        )
        with self.assertRaisesRegex(ValueError, "predates"):
            compare(self.b, c)

    def test_prior_proof_search_bounded(self):
        with self.assertRaisesRegex(ValueError, "prior proof range"):
            lifecycle(None, 1, 2, 3, 4, None, proof_lookback=721)

    def test_accepted_control_and_isolated_fault(self):
        trial = read_json(OWNED / "cordon" / "test.json")
        result = evaluate(trial, Reads(records=trial["rpc"]))
        self.assertEqual(result["verdict"], "PASS")
        self.assertEqual(result["payments"]["target"]["gross"], "0")
        self.assertEqual(result["payments"]["control"]["gross"], "333339956267280")
        self.assertEqual(result["detection"]["seconds_after_deadline"], 286)

    def test_read_cannot_stand_in_for_the_control(self):
        trial = read_json(OWNED / "cordon" / "test.json")
        trial["http"]["during"]["control"] = trial["http"]["during"]["target"]
        with self.assertRaisesRegex(ValueError, "original test content"):
            evaluate(trial, Reads(records=trial["rpc"]))

    def test_reject_post_release_alert(self):
        trial = read_json(OWNED / "cordon" / "test.json")
        trial["alert"]["observed_unix"] = trial["journal"][1]["unix"]
        with self.assertRaisesRegex(ValueError, "outside interruption"):
            evaluate(trial, Reads(records=trial["rpc"]))

    def test_in_window_wrong_bytes_fail_this_question(self):
        trial = read_json(OWNED / "cordon" / "test.json")
        trial["http"]["during"]["target"].update(sha256="00" * 32, match=False)
        result = evaluate(trial, Reads(records=trial["rpc"]))
        self.assertEqual(result["verdict"], "FAIL")

    def test_missing_response_does_not_pass(self):
        trial = read_json(OWNED / "cordon" / "test.json")
        trial["http"]["during"]["target"].update(error="transport", match=None)
        result = evaluate(trial, Reads(records=trial["rpc"]))
        self.assertEqual(result["verdict"], "INCONCLUSIVE")

    def samples(self):
        return [
            dict(unix=n, machine=1, cordoned=0 < n < 840, running=0)
            for n in range(0, 841, 60)
        ]

    def test_window_fully_drained(self):
        self.assertEqual(pause(self.samples(), 60, 830, 120, 720), 60)

    def test_interrupted_drain_invalid(self):
        for override in [
            dict(running=1),
            dict(cordoned=False),
            dict(machine=2),
            dict(running=False),
        ]:
            with self.subTest(override=override):
                rows = self.samples()
                rows[6].update(override)
                with self.assertRaises(ValueError):
                    pause(rows, 60, 830, 120, 720)

    def test_missing_pause_evidence(self):
        rows = self.samples()
        for samples in (rows[:-1], rows[2:], rows[:4] + rows[8:]):
            with self.assertRaises(ValueError):
                pause(samples, 60, 830, 120, 720)

    def test_complete_body_within_window(self):
        row = self.b["http"]["before"]["target"]
        start = row["unix"]
        origin = row["origin"]
        self.assertEqual(
            read_between(row, "target", origin, start, start + 120), "PASS"
        )
        with self.assertRaisesRegex(ValueError, "outside phase"):
            read_between(dict(row, elapsed_ms=3000), "target", origin, start, start + 2)
        damaged = dict(row, sha256="00" * 32, match=False)
        self.assertEqual(
            read_between(damaged, "target", origin, start, start + 120), "FAIL"
        )
        self.assertEqual(
            retrieval(dict(row, status=503), "target", origin), "INCONCLUSIVE"
        )
