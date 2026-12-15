"""Constructed telemetry. No running node is assumed by these tests."""

from datetime import datetime, timedelta, timezone
import unittest

from pdp.capacity import SERVICES, assess


def example(i):
    return dict(
        role="target",
        utc=(
            datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i)
        ).isoformat(),
        shaped=True,
        boot_free=30 * 2**30,
        pieces_free=120 * 2**30,
        MemAvailableKiB=4 * 1024**2,
        SwapTotalKiB=0,
        network="calibrationnet",
        lag_seconds=15,
        epoch=100 + i * 2,
        skiff="example",
        services={
            k: dict(
                id=k,
                status="running",
                health=None if k == "skiff" else "healthy",
                oom=False,
                restarts=0,
            )
            for k in SERVICES
        },
    )


class StabilityTest(unittest.TestCase):
    def test_half_hour(self):
        self.assertEqual(
            assess([example(i) for i in range(31)], "target")["verdict"], "PASS"
        )

    def test_absent_or_stale(self):
        for change in (
            dict(network="mainnet"),
            dict(lag_seconds=180),
            dict(shaped=False),
            dict(services={}),
            dict(skiff=None),
            dict(MemAvailableKiB=8000),
            dict(pieces_free=0),
            dict(error="timeout"),
        ):
            with self.subTest(change=change):
                rows = [example(i) for i in range(31)]
                rows[15].update(change)
                self.assertEqual(assess(rows, "target")["trailing_seconds"], 840)

    def test_gaps_and_restarts(self):
        rows = [example(i) for i in range(31)]
        self.assertEqual(
            assess(rows[:5] + rows[6:], "target")["verdict"], "INCONCLUSIVE"
        )
        rows[19]["services"]["skiff"]["restarts"] = 1
        self.assertEqual(assess(rows, "target")["trailing_seconds"], 600)

    def test_wrong_host_or_clock(self):
        for rows in (
            [example(2), example(2)],
            [example(1), dict(example(2), role="control")],
        ):
            with self.assertRaises(ValueError):
                assess(rows, "target")

    def test_stuck_head(self):
        rows = [dict(example(i), epoch=100) for i in range(32)]
        self.assertEqual(assess(rows, "target")["verdict"], "INCONCLUSIVE")
