"""Independent question about a sampled read while the original target could not schedule work."""

from datetime import datetime
import json

from pdp.audit import audit
from pdp.calibration import NET, GENESIS
from pdp.content import ROLES, retrieval
from pdp.experiment import binding, decision_time, timeline, validate_pair
from pdp.reports import write, table
from pdp.rpc import Reads, check


def stamp(h):
    return GENESIS + 30 * h


def pause(samples, stop, restart, opened, deadline):
    """Allow time for the initial drain. Require samples on both sides of the entire window."""
    check(stop < opened < deadline < restart, "incomplete pause")
    check(
        len(samples) >= 4 and len({s["machine"] for s in samples}) == 1, "wrong machine"
    )
    check(
        samples[0]["cordoned"] is False and samples[0]["unix"] < stop, "already paused"
    )
    check(
        samples[-1]["cordoned"] is False and samples[-1]["unix"] >= restart,
        "scheduler restoration unconfirmed",
    )
    gaps = [v["unix"] - u["unix"] for u, v in zip(samples, samples[1:])]
    check(
        min(gaps) >= 0 and max(gaps) <= 120, "scheduler samples unordered or too sparse"
    )
    drained = [s for s in samples[1:-1] if stop <= s["unix"] <= restart]
    check(
        drained and drained[0]["unix"] < opened and drained[-1]["unix"] > deadline,
        "missing window boundary",
    )
    check(
        all(
            s["cordoned"] is True and type(s["running"]) is int and s["running"] == 0
            for s in drained
        ),
        "work or release during pause",
    )
    return max(gaps)


def read_between(row, role, origin, lo, hi):
    # Client starts are rounded down to seconds. Include the entire measured response.
    check(
        type(row["elapsed_ms"]) is int
        and row["elapsed_ms"] >= 0
        and lo <= row["unix"]
        and (row["unix"] + 1) * 1000 + row["elapsed_ms"] < hi * 1000,
        "read outside phase",
    )
    return retrieval(row, role, origin)


def evaluate(b, c):
    plan = b["plan"]
    pair = b["pair"]
    validate_pair(pair)
    check(b["mode"] == "cordon" and len(b["journal"]) == 2, "not an isolated pause")
    stop, restart, _ = timeline(b["journal"])
    start, end = b["start"], b["stop"]
    check(
        stamp(start)
        < datetime.fromisoformat(plan["utc"].replace("Z", "+00:00")).timestamp()
        < stop["unix"]
        < restart["unix"]
        < stamp(end),
        "trial not fixed before pause",
    )
    ids = [pair[role]["dataset"] for role in ROLES]
    check(ids == [plan["target"], plan["control"]], "replacement dataset")
    for role in ROLES:
        check(
            binding(c, pair[role], start) == binding(c, pair[role], end), "rail changed"
        )
    data = audit(c, NET, start, end, ids)
    lo, hi = stamp(plan["opens"]), stamp(plan["deadline"])
    gap = pause(b["samples"], stop["unix"], restart["unix"], lo, hi)
    http = b["http"]
    during = {}
    paid = {}
    for role, s in zip(ROLES, data["sets"]):
        check(
            s["initial"]["worker"] == s["current"]["worker"]
            and not s["moves"]
            and s["initial"]["active"]
            and s["current"]["active"],
            "worker or rail drift",
        )
        deadline = plan["deadline" if role == "target" else "control_deadline"]
        p = {v["deadline"]: v for v in s["periods"]}
        previous, observed = p[deadline - data["length"]], p[deadline]
        check(
            previous["proof"] == "SUCCESS" and previous["accepted"] < stop["epoch"],
            "no prior accepted proof",
        )
        check(
            observed["proof"] == ("OVERDUE" if role == "target" else "SUCCESS"),
            "need target miss and control success",
        )
        origin = pair[role]["origin"]
        check(
            read_between(
                http["before"][role],
                role,
                origin,
                stamp(previous["accepted"]),
                stop["unix"],
            )
            == "PASS",
            "missing baseline read",
        )
        during[role] = read_between(http["during"][role], role, origin, lo, hi)
        check(
            read_between(
                http["after"][role], role, origin, b["samples"][-1]["unix"], stamp(end)
            )
            == "PASS",
            "post-pause read missing",
        )
        rail = s["rails"][0]
        payments = {e["through"]: e for e in rail["settlement_events"]}
        check(
            rail["cursor_reconciled"]
            and previous["deadline"] in payments
            and deadline in payments,
            "missing payment boundaries",
        )
        paid[role] = payments[deadline]
    check(during["control"] == "PASS", "control read unavailable")
    detection = decision_time(b["alert"], pair["target"], stop, restart, data)
    check(
        detection["opens"] == plan["opens"]
        and detection["deadline"] == plan["deadline"],
        "detector selected different window",
    )
    return dict(
        **data,
        mode="scheduler-only",
        question="a byte-verified direct read during a missed target proving window",
        verdict=during["target"],
        target_read=during["target"],
        max_gap_seconds=gap,
        paused_seconds=restart["unix"] - stop["unix"],
        pair=pair,
        http=http,
        journal=b["journal"],
        payments=paid,
        detection=detection,
    )


def replay(owned, output, original):
    source = owned / "cordon"
    b = json.loads((source / "test.json").read_bytes())
    check(b["pair"] == original["pair"], "different pair from primary test")
    for k, path in (("samples", "scheduler"), ("journal", "journal")):
        check(
            b[k]
            == [
                json.loads(line)
                for line in (source / (path + ".jsonl")).read_bytes().splitlines()
            ],
            "log mismatch",
        )
    check(
        b["plan"] == json.loads((source / "precommit.json").read_bytes()),
        "changed selection",
    )
    result = evaluate(b, Reads(records=b["rpc"]))
    write(result, output, quiet=True)
    table(
        output / "scheduler.csv", "unix machine cordoned running contact", b["samples"]
    )
    return result
