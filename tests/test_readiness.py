"""Negative safeguards, fixed public Calibration checks and mainnet enrollment replay."""

import copy
import json
import unittest
from datetime import datetime, timezone, timedelta
from pdp import balances
from pdp import lifecycle
from pdp import cohort
from pdp import cloud_guard as g
from pdp.rpc import Reads
from pdp.content import hostname
from pdp.collect_history import IDS


class Readiness(unittest.TestCase):
    def test_addresses_and_balances(self):
        data = balances.replay()
        self.assertEqual(data["settings"]["chain"], 314159)
        self.assertFalse(data["ready"])
        self.assertEqual([x["role"] for x in data["balances"]], ["target", "control", "client"])

    def test_latest_and_finalized_cash_check(self):
        d = balances.rechecks()
        self.assertLessEqual(d["earlier_finalized"], d["finalized"])
        self.assertEqual(d["latest"], 4329848)
        for row in d["earlier_balances"] + d["unfinalized_latest_balances"]:
            self.assertEqual((row["tfil_atto"], row["test_usdfc_base"]), ("0", "0"))

    def test_reassigned_faucet_recipient(self):
        addresses = json.loads((balances.LAB / "addresses.json").read_bytes())
        addresses["client"] = addresses["target"]
        c = Reads(records=json.loads((balances.LAB / "funds.json").read_bytes())["rpc"])
        with self.assertRaises(ValueError):
            balances.audit_funds(c, addresses)

    def test_read_only_mode(self):
        with self.assertRaises(ValueError):
            Reads().get("eth_sendRawTransaction", "0x")

    def test_live_lifecycle_examples(self):
        fast, proven, open_case = lifecycle.replay()
        self.assertEqual((fast["approved_at_creation"], fast["elapsed_seconds"]), (0, 1590))
        self.assertTrue(
            proven["proof"] < proven["request"] == proven["end"] == proven["settled_through"]
        )
        self.assertGreater(int(proven["net_base_units"]), 0)
        self.assertEqual(proven["elapsed_seconds"], 3990)
        self.assertEqual((open_case["status"], open_case["lockup_remaining"]), ("OPEN", 86400))

    def test_cleanup_requires_exact_revert(self):
        d = json.loads((balances.LAB / "lifecycle.json").read_bytes())
        for m, p, r in d:
            if isinstance(r, dict) and r.get("data") == "0x9a83803e":
                r["data"] = "0x"
        with self.assertRaises(ValueError):
            lifecycle.replay(Reads(records=d))

    def test_wrong_settlement_receipt(self):
        d = json.loads((balances.LAB / "lifecycle.json").read_bytes())
        for m, p, r in d:
            if m == "eth_getTransactionReceipt" and any(
                event_log["topics"][0] == lifecycle.FINAL
                for event_log in r["logs"]
                if event_log.get("topics")
            ):
                r["status"] = "0x0"
        with self.assertRaises(ValueError):
            lifecycle.replay(Reads(records=d))

    def test_new_mainnet_preselection(self):
        d = cohort.frozen_group()
        rows = d["group"]["sets"]
        self.assertEqual([x["dataset"] for x in rows], [1590, 1534, 1940, 1941, 1928])
        self.assertTrue(
            all(x["opens"] > d["freeze_head"] and x["dataset"] not in IDS for x in rows)
        )

    def test_observed_cohort(self):
        rows, pending = cohort.replay()
        self.assertFalse(pending)
        self.assertEqual([x["decision"] for x in rows], ["PASS"] * 5)
        self.assertEqual([x["receipt_observation_lag_s"] for x in rows], [738, 740, 749, 749, 632])
        self.assertTrue(
            all(
                x["opens"] <= x["accepted"] <= x["deadline"] and x["accepted"] <= x["height"]
                for x in rows
            )
        )

    def test_altered_final_proof_rejected(self):
        frozen = cohort.frozen_group()
        shots = [
            json.loads(p.read_bytes())
            for p in sorted((cohort.HOME / "observations").glob("*.json"))
        ]
        changes = 0
        for method, _, r in shots[-1]["rpc"]:
            if method == "eth_getTransactionReceipt":
                r["status"] = "0x0"
                changes += 1
        self.assertGreater(changes, 0)
        with self.assertRaises(ValueError):
            cohort.summarize(frozen, shots)

    def test_window_selection_boundary(self):
        self.assertEqual(cohort.window(1000, 3808), (3820, 0))
        self.assertEqual(cohort.window(1000, 3809), (6700, 1))

    def test_late_freeze_cannot_pass(self):
        d = dict(dataset=1, opens=10)
        self.assertEqual(cohort.evaluate(None, d, 10, 50)[:2], ("INCONCLUSIVE", "LATE_FREEZE"))

    def test_missing_mainnet_record(self):
        f = cohort.frozen_group()
        with self.assertRaises(ValueError):
            cohort.observe(f, Reads(), {1590})

    def test_ip_origins(self):
        self.assertEqual(hostname("https://34.22.11.14"), "34.22.11.14")
        for bad in ["127.0.0.1", "169.254.169.254", "10.2.3.4", "224.1.2.3", "34.22.11.14:443"]:
            with self.assertRaises(ValueError):
                hostname("https://" + bad)


class CloudConfiguration(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.plan = g.plan("example-1234", "12ab12ab12ab", self.start)
        self.spec = self.plan["hosts"]["target"]
        self.tasks = copy.deepcopy(self.spec["backup_tasks"])
        self.queue = copy.deepcopy(self.plan["queue"])
        self.queue["state"] = "RUNNING"
        for i, task in enumerate(self.tasks):
            task["name"] = self.queue["name"] + f"/tasks/{i}"
        self.vm = copy.deepcopy(self.spec["instance"])
        self.vm.update(
            resourceStatus=dict(
                scheduling=dict(terminationTimestamp=self.vm["scheduling"]["terminationTime"])
            ),
            status="RUNNING",
        )
        for d in self.vm["disks"]:
            d["source"] = "disks/" + d["deviceName"]

    def test_same_cutoff_for_both(self):
        for h in self.plan["hosts"].values():
            self.assertEqual(
                g.from_utc(h["instance"]["scheduling"]["terminationTime"]),
                self.start + timedelta(hours=20),
            )
            self.assertEqual(len(h["backup_tasks"]), 3)
            for t in h["backup_tasks"]:
                self.assertEqual(t["httpRequest"]["httpMethod"], "DELETE")
                self.assertLess(g.from_utc(t["scheduleTime"]), self.start + timedelta(hours=24))
            self.assertNotIn("natIP", h["instance"]["networkInterfaces"][0]["accessConfigs"][0])
        self.assertTrue(g.verify(self.plan, self.vm, "target", self.tasks, self.queue))

    def test_backup_before_vm(self):
        self.assertTrue(g.verify_backup(self.plan, "target", self.tasks, self.queue))

    def test_paused_queue(self):
        self.queue["state"] = "PAUSED"
        with self.assertRaises(ValueError):
            g.verify_backup(self.plan, "target", self.tasks, self.queue)

    def test_queue_override(self):
        self.queue["httpTarget"] = {"httpMethod": "POST"}
        with self.assertRaises(ValueError):
            g.verify_backup(self.plan, "target", self.tasks, self.queue)

    def test_unbounded_queue_retries(self):
        self.queue["retryConfig"]["maxAttempts"] = -1
        with self.assertRaises(ValueError):
            g.verify_backup(self.plan, "target", self.tasks, self.queue)

    def test_unrelated_queue(self):
        self.tasks[2]["name"] = "another-queue/tasks/1"
        with self.assertRaises(ValueError):
            g.verify_backup(self.plan, "target", self.tasks, self.queue)

    def test_missing_effective_deadline(self):
        self.vm["terminationTimestamp"] = self.vm["scheduling"]["terminationTime"]
        del self.vm["resourceStatus"]
        with self.assertRaises(ValueError):
            g.verify(self.plan, self.vm, "target", self.tasks, self.queue)

    def test_no_stopped_machine_substitution(self):
        self.vm["scheduling"]["instanceTerminationAction"] = "STOP"
        with self.assertRaises(ValueError):
            g.verify(self.plan, self.vm, "target", self.tasks, self.queue)

    def test_no_orphan_disk(self):
        self.vm["disks"][1]["autoDelete"] = False
        with self.assertRaises(ValueError):
            g.verify(self.plan, self.vm, "target", self.tasks, self.queue)

    def test_wrong_deletion_target(self):
        self.tasks[1]["httpRequest"]["url"] += "-unrelated"
        with self.assertRaises(ValueError):
            g.verify(self.plan, self.vm, "target", self.tasks, self.queue)

    def test_cannot_move_cutoff(self):
        self.vm["resourceStatus"]["scheduling"]["terminationTimestamp"] = self.plan["hard_stop"]
        with self.assertRaises(ValueError):
            g.verify(self.plan, self.vm, "target", self.tasks, self.queue)

    def test_quota_shortfall(self):
        region = dict(
            name="us-central1", quotas=[dict(metric=m, usage=0, limit=n) for m, n in g.NEED.items()]
        )
        global_ = dict(quotas=[dict(metric="CPUS_ALL_REGIONS", usage=0, limit=8)])
        self.assertEqual(g.quota(region, global_)["CPUS"], 8)
        region["quotas"][0]["usage"] = 1
        with self.assertRaises(ValueError):
            g.quota(region, global_)
