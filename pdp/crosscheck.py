"""Re-read the primary trial's fixed heights via GLIF. No new HTTP request to any storage provider."""

import argparse
import json
from pathlib import Path

from pdp.calibration import SOURCES
from pdp.experiment import assess, read_json, save
from pdp.rpc import Reads, check


def compare(original, client):
    check(original["source"] == "chainlove", "expected chain.love transcript")
    head = int(client.get("eth_getBlockByNumber", "finalized", False)["number"], 16)
    check(head >= original["stop"], f"recheck head {head} predates trial cutoff")
    primary = assess(original, Reads(records=original["rpc"]))
    second = assess(original, client)
    check(primary == second, "disagreement on historical Calibration observations")
    return dict(
        first="chainlove",
        second="glif",
        start=primary["start"],
        stop=primary["stop"],
        finalized_at_recheck=int(
            client.get("eth_getBlockByNumber", "finalized", False)["number"], 16
        ),
        verdict=second["verdict"],
        matching_review=True,
        scope="Fixed-height chain observations. Both reviews use the original local HTTP, journal and timed alert.",
    )


def replay(owned, output):
    b = read_json(owned / "observations" / "crosscheck.json")
    row = compare(read_json(owned / "run.json"), Reads(records=b["rpc"]))
    check(row == b["review"], "changed second reading")
    save(output / "crosscheck.json", row)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--collect", type=Path, help="new capture file, requires GLIF archive access"
    )
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1] / "evidence" / "owned"
    original = read_json(root / "run.json")
    c = (
        Reads(SOURCES["glif"], batch=4)
        if args.collect
        else Reads(records=read_json(root / "observations" / "crosscheck.json")["rpc"])
    )
    try:
        result = compare(original, c)
    except ValueError as exc:
        if args.collect:
            import time

            save(
                args.collect.with_name(f"recheck-failure-{time.time_ns()}.json"),
                dict(
                    observed_unix=int(time.time()),
                    source="glif",
                    reason=str(exc),
                    rpc=c.export(),
                ),
            )
        raise
    if args.collect:
        save(args.collect, dict(review=result, rpc=c.export()))
    print(json.dumps(result, indent=2))
