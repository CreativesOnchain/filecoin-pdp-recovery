"""Mutate recorded public ERC-20 logs, keeping the original data intact."""

import json
import unittest

from pdp import deposits


class TokenEvidence(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((deposits.HOME / "token-final-1-glif.json").read_bytes())
        self.logs = next(v for m, _, v in self.d["rpc"] if m == "eth_getLogs")
        self.receipt = next(v for m, _, v in self.d["rpc"] if m == "eth_getTransactionReceipt")

    def test_two_finalized_deposits(self):
        r = deposits.replay()
        self.assertEqual(r["funding_gate"], "PASS")
        self.assertEqual(r["owned_recovery"], "INCONCLUSIVE")
        self.assertEqual([x["epoch"] for x in r["transfers"]], [4331787, 4331790])
        self.assertEqual(r["selected"]["finalized_units"], str(30 * 10**18))

    def test_pending_is_not_a_shortfall(self):
        d = json.loads((deposits.HOME / "token-pending-1-chainlove.json").read_bytes())
        status = deposits.verify(d)["observation"]
        self.assertEqual(status["funding_gate"], "INCONCLUSIVE")
        self.assertEqual(status["latest_units"], str(30 * 10**18))
        self.assertEqual(status["finalized_units"], "0")

    def test_wrong_token_contract(self):
        self.logs[0]["address"] = "0x" + "aa" * 20
        with self.assertRaisesRegex(ValueError, "wrong token"):
            deposits.verify(self.d)

    def test_wrong_wallet(self):
        self.logs[0]["topics"][2] = self.logs[0]["topics"][1]
        with self.assertRaisesRegex(ValueError, "recipient"):
            deposits.verify(self.d)

    def test_duplicate_token_transfer(self):
        self.logs[1] = self.logs[0]
        with self.assertRaisesRegex(ValueError, "repeated"):
            deposits.verify(self.d)

    def test_reverted_token_transaction(self):
        self.receipt["status"] = "0x0"
        with self.assertRaisesRegex(ValueError, "receipt"):
            deposits.verify(self.d)

    def test_altered_amount(self):
        self.logs[0]["data"] = "0x" + "0" * 63 + "1"
        with self.assertRaisesRegex(ValueError, "receipt"):
            deposits.verify(self.d)

    def test_short_read_cannot_pass(self):
        self.logs.pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            deposits.verify(self.d)
