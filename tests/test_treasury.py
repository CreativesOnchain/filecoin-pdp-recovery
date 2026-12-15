"""Use captured Calibration transactions as fixtures. No signatures or network."""

import json
import unittest

from pdp.rpc import Reads
from pdp import treasury
from pdp.calibration import GENESIS, freshness


class Funding(unittest.TestCase):
    def test_observed_rollback_in_rpc_view(self):
        r = treasury.replay()
        self.assertEqual(r["regressed_observation"]["settings"]["height"], 4331558)
        self.assertEqual(r["finalized_difference_epochs"], 62)
        self.assertEqual(
            [x["freshness"] for x in r["endpoint_comparison"]],
            ["FINALIZED_HEIGHT_REGRESSION", "CURRENT"],
        )

    def test_head_age_limits(self):
        now = GENESIS + 3000
        self.assertEqual(freshness(100, now - 1), "FUTURE_BLOCK")
        self.assertEqual(freshness(100, now + 600), "CURRENT")
        self.assertEqual(freshness(100, now + 601), "STALE_FINALIZED_HEAD")
        self.assertEqual(freshness(100, now, 101), "FINALIZED_HEIGHT_REGRESSION")

    def test_three_finalized_transfers(self):
        report = treasury.replay()
        self.assertEqual([r["tfil"] for r in report["transfers"]], [5000, 12, 12])
        self.assertEqual(report["settings"]["height"], 4331606)
        self.assertEqual([r["ready"] for r in report["balances"]], [True, True, False])
        self.assertEqual(report["available_quota_operator_record"]["CPUS_ALL_REGIONS"], 12)
        self.assertEqual(report["funding_gate"], "FAIL")
        self.assertEqual(report["owned_recovery"], "INCONCLUSIVE")

    def rejected(self, method, field, bad_value, why):
        data = json.loads((treasury.HOME / "receipts.json").read_bytes())
        target = treasury.TX["control"]
        (row,) = [r for m, p, r in data["rpc"] if m == method and p == [target]]
        row[field] = bad_value
        with self.assertRaisesRegex(ValueError, why):
            treasury.audit(Reads(records=data["rpc"]))

    def test_unfinalized_transfer(self):
        self.rejected("eth_getTransactionByHash", "blockNumber", hex(4331607), "beyond finalized")

    def test_reverted_transfer(self):
        self.rejected("eth_getTransactionReceipt", "status", "0x0", "unconfirmed")

    def test_mismatched_hash(self):
        self.rejected("eth_getTransactionReceipt", "blockHash", "0x" + "00" * 32, "unconfirmed")

    def test_other_recipient(self):
        self.rejected("eth_getTransactionByHash", "to", treasury.FAUCET, "wrong funding")

    def test_dust_payment(self):
        self.rejected("eth_getTransactionByHash", "value", "0x1", "wrong funding")

    def test_wrong_chain_id(self):
        self.rejected("eth_getTransactionByHash", "chainId", hex(314), "unconfirmed")

    def test_wrong_transaction_index(self):
        self.rejected("eth_getTransactionReceipt", "transactionIndex", "0xffff", "unconfirmed")
