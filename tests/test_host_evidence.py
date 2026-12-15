"""Synthetic guest records test the corroboration checks, never the live verdict."""

import unittest
from datetime import datetime, timezone
from tests.test_capacity import example
from pdp.host_evidence import summarize, GENESIS


def trace(role):
    rows = []
    for n in range(17):
        r = example(n)
        for k, item in r["services"].items():
            item.update(image="test-" + k, start="2022-11-01T00:00:00+00:00")
        r.update(
            role=role,
            utc=datetime.fromtimestamp(GENESIS + 60 * n, timezone.utc).isoformat(),
        )
        if role == "target":
            if 1 <= n < 16:
                r["services"]["skiff"]["status"] = "exited"
            if n == 16:
                r["services"]["skiff"]["start"] = datetime.fromtimestamp(
                    GENESIS + 930, timezone.utc
                ).isoformat()
        rows.append(r)
    return rows


def result(rows):
    return summarize(
        rows,
        rows[0]["role"],
        [
            dict(action="stop", unix=GENESIS + 30),
            dict(action="restart", unix=GENESIS + 925),
        ],
        dict(opens=6, deadline=26),
    )


class GuestTests(unittest.TestCase):
    def test_two_different_roles(self):
        for role in ("target", "control"):
            self.assertTrue(result(trace(role))["corroborated"])

    def test_control_crash_and_replaced_target(self):
        control = trace("control")
        control[9]["services"]["skiff"]["status"] = "exited"
        self.assertFalse(result(control)["corroborated"])
        target = trace("target")
        target[-1]["services"]["skiff"]["id"] = "other"
        self.assertFalse(result(target)["corroborated"])

    def test_no_long_gap_or_chain_failure(self):
        rows = trace("target")
        self.assertFalse(result(rows[:3] + rows[7:])["corroborated"])
        rows[8]["lag_seconds"] = 800
        self.assertFalse(result(rows)["corroborated"])

    def test_already_running(self):
        rows = trace("target")
        rows[-1]["services"]["skiff"]["start"] = rows[0]["utc"]
        self.assertFalse(result(rows)["corroborated"])
