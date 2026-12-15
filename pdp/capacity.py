"""Replay one pre-registration stability interval. No network or cloud access."""

from datetime import datetime
import json
from pathlib import Path
import sys

from pdp.rpc import check

SERVICES = {"skiff", "skiff-forest", "skiff-yugabyte"}


def ready(row):
    services = row["services"]
    return (
        row["shaped"] is True
        and row["boot_free"] > 10 * 2**30
        and row["pieces_free"] > 100 * 2**30
        and row["MemAvailableKiB"] >= 2 * 1024**2
        and row["SwapTotalKiB"] == 0
        and row.get("network") == "calibrationnet"
        and 0 <= row.get("lag_seconds", 999) <= 120
        and bool(row.get("skiff"))
        and not row.get("error")
        and set(services) == SERVICES
        and all(
            s["status"] == "running"
            and s["oom"] is False
            and (s["health"] == "healthy" or (name == "skiff" and s["health"] is None))
            for name, s in services.items()
        )
    )


def assess(rows, role):
    """Only the trailing uninterrupted series counts. Preserve earlier samples."""
    check(role in ("target", "control"), "unknown role")
    start = previous = None
    count = longest = 0
    samples = []
    for row in rows:
        check(row["role"] == role, "wrong role")
        now = datetime.fromisoformat(row["utc"])
        check(
            now.tzinfo is not None and (previous is None or now > previous),
            "clock error",
        )
        if (
            not ready(row)
            or (previous is not None and (now - previous).total_seconds() > 90)
            or (
                samples
                and (
                    row["services"] != samples[-1]["services"]
                    or row.get("epoch", -1) < samples[-1]["epoch"]
                )
            )
        ):
            samples = []
            start = None
        if ready(row):
            start = start or now
            samples.append(row)
            longest = max(longest, int((now - start).total_seconds()))
        count += 1
        previous = now
    seconds = int((previous - start).total_seconds()) if start else 0
    observed = samples[-1]["epoch"] - samples[0]["epoch"] if samples else 0
    passed = seconds >= 1800 and observed >= seconds // 30 - 4
    return dict(
        role=role,
        verdict="PASS" if passed else "INCONCLUSIVE",
        samples=count,
        longest_healthy_seconds=longest,
        trailing_seconds=seconds,
        trailing_epochs=observed,
        first_healthy_utc=samples[0]["utc"] if samples else None,
        last_sample_utc=previous.isoformat() if previous else None,
        min_available_kib=min((r["MemAvailableKiB"] for r in samples), default=None),
        max_lag_seconds=max((r["lag_seconds"] for r in samples), default=None),
    )


if __name__ == "__main__":
    doc = assess(
        [json.loads(s) for s in Path(sys.argv[2]).read_text().splitlines()], sys.argv[1]
    )
    print(json.dumps(doc, indent=2))
    sys.exit(0 if doc["verdict"] == "PASS" else 2)
