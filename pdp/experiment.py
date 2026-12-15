"""Owned Calibration runs. This client only observes. It cannot stop, fund or mutate a node."""

import argparse
import json
from pathlib import Path
import sys
import time

from pdp.audit import audit, block
from pdp.calibration import SOURCES, GENESIS, NET, freshness
from pdp.chain import NETWORKS, read, word, words
from pdp.content import ROLES, hostname, identity, measure, retrieval, cid_bytes, payload
from pdp.rpc import Reads, check

CREATED = "0x11369440e1b7135015c16acb9bc14b55b0f4b23b02010c363d34aec2e5b96281"
ACTIONS = ("stop", "restart", "manual_retry", "key_change", "repair", "upgrade", "attest_complete")


def save(path, obj):
    with path.open("x", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def read_json(path):
    return json.loads(path.read_bytes())


def validate_pair(pair):
    check(set(pair) == set(ROLES), "need target and control")
    for role, r in pair.items():
        check(
            all(r[k] == v for k, v in identity(role).items()) and r["chain"] == NET,
            "wrong content/network",
        )
        hostname(r["origin"])
        for k in ("dataset", "piece", "provider"):
            check(type(r[k]) is int and r[k] >= (0 if k == "piece" else 1), "invalid registration")
        check(words(r["creation"], 1)[0] > 0, "invalid creation transaction")
    for k in ("provider", "dataset", "origin", "creation"):
        check(pair["target"][k] != pair["control"][k], "control must be independent")


def binding(c, r, h):
    i, j = r["dataset"], r["piece"]
    receipt = c.get("eth_getTransactionReceipt", r["creation"])
    b = int(receipt["blockNumber"], 16)
    hdr = block(c, b)
    check(
        b <= h
        and int(receipt["status"], 16) == 1
        and receipt["transactionHash"] == r["creation"]
        and receipt["blockHash"] == hdr["hash"]
        and hdr["transactions"][int(receipt["transactionIndex"], 16)] == r["creation"],
        "expected original creation receipt",
    )
    ds = read(c, NET, h, "dataset", i)
    check(
        ds[12] == i
        and ds[9] == r["provider"]
        and f"0x{ds[3]:040x}" == r["payer"]
        and ds[8] == 0
        and ds[0] > 0,
        "original provider, payer or dataset mismatch",
    )
    check(
        any(
            e["address"].lower() == NETWORKS[NET][0]
            and e["topics"] == [CREATED, word(i), word(ds[5])]
            and not e["removed"]
            and e["transactionHash"] == r["creation"]
            for e in receipt["logs"]
        ),
        "DataSetCreated not in creation receipt",
    )
    raw = cid_bytes(payload(r["role"]))
    cid = read(c, NET, h, "cid", i, j)
    expected = [32, 32, len(raw)] + words("0x" + raw.hex().ljust(((len(raw) + 31) // 32) * 64, "0"))
    check(
        cid == expected and read(c, NET, h, "pieceLeaves", i, j)[0] > 0,
        "original piece missing or changed",
    )
    return ds[0]


def mark(action, now=None):
    check(action in ACTIONS, "unknown action")
    now = int(time.time()) if now is None else now
    return dict(action=action, unix=now, epoch=(now - GENESIS) // 30)


def timeline(journal):
    check(journal and all(x == mark(x["action"], x["unix"]) for x in journal), "invalid journal")
    check(all(a["unix"] < b["unix"] for a, b in zip(journal, journal[1:])), "out-of-order journal")
    actions = [x["action"] for x in journal]
    check(
        actions[:2] == ["stop", "restart"]
        and actions.count("restart") == actions.count("stop") == 1,
        "need one planned stop followed by restart",
    )
    check("attest_complete" not in actions[:-1], "attestation must be last")
    return journal[0], journal[1], actions[-1] == "attest_complete"


def detect(c, target, stop):
    """Decide the first complete window after the interruption on a fresh finalized read."""
    from pdp.chain import logs, PROOF

    check(
        int(c.get("eth_chainId"), 16) == NET and stop == mark("stop", stop["unix"]),
        "wrong detection context",
    )
    head = c.get("eth_getBlockByNumber", "finalized", False)
    h = int(head["number"], 16)
    check(
        block(c, h)["hash"] == head["hash"] and int(head["timestamp"], 16) == GENESIS + 30 * h,
        "finalized block mismatch",
    )
    i = target["dataset"]
    rail = binding(c, target, h)
    a = read(c, NET, h, "activation", i)[0]
    period, window = read(c, NET, h, "config")[:2]
    check(0 < a < stop["epoch"] and 0 < window < period, "bad schedule")
    j = (stop["epoch"] + window - a) // period
    deadline = a + (j + 1) * period
    opens = deadline - window
    check(opens > stop["epoch"], "not a complete window")
    status = "PENDING"
    if h > deadline:
        bit = read(c, NET, h, "proven", i, j)[0]
        live = read(c, NET, h, "live", i)
        check(live == [1] and bit in (0, 1), "inactive dataset or missing status")
        events = logs(c, NET, opens, deadline, PROOF, [i])
        check(len(events) == bit, "bitmap disagrees with events")
        if bit:
            from pdp.audit import accepted

            accepted(c, NET, events[0], read(c, NET, h, "config")[2])
            status = "PROVEN"
        else:
            status = "OVERDUE"
    return dict(
        dataset=i, rail=rail, period=j, opens=opens, deadline=deadline, finalized=h, status=status
    )


def decision_time(capture, target, stop, restart, data):
    decision = detect(Reads(records=capture["rpc"]), target, stop)
    observed = capture["observed_unix"]
    check(freshness(decision["finalized"], observed) == "CURRENT", "stale or future alert")
    check(
        capture["decision"] == decision and decision["status"] == "OVERDUE", "unverified detection"
    )
    check(
        GENESIS + 30 * decision["finalized"] <= observed < restart["unix"]
        and stop["unix"] < observed,
        "detection outside interruption",
    )
    s = data["sets"][0]
    check(
        decision["rail"] == s["initial"]["rail"]
        and any(
            p["period"] == decision["period"]
            and p["proof"] == "OVERDUE"
            and p["deadline"] == decision["deadline"]
            and p["window"] == decision["opens"]
            for p in s["periods"]
        ),
        "detection disagrees with final review",
    )
    return dict(
        **decision,
        observed_unix=observed,
        seconds_after_deadline=observed - GENESIS - 30 * decision["deadline"],
    )


def score(data, journal, http, pair, mode="restart"):
    """Local acceptance rule for one missed deadline followed by two recovery opportunities."""
    validate_pair(pair)
    stop, restart, complete = timeline(journal)
    check(
        data["chain"] == NET
        and data["start"] < stop["epoch"] < restart["epoch"] < data["stop"]
        and journal[-1]["epoch"] <= data["stop"],
        "journal outside observed interval",
    )
    check(
        [x["dataset"] for x in data["sets"]] == [pair[r]["dataset"] for r in ROLES],
        "substituted dataset",
    )
    target, control = data["sets"]
    issues = []
    invalid = []
    failures = []
    for role, s in zip(ROLES, data["sets"]):
        r = pair[role]
        check(
            s["initial"]["provider"] == s["current"]["provider"] == r["provider"],
            "unexpected provider ID in restart run",
        )
        if s["initial"]["worker"] != s["current"]["worker"] or s["moves"]:
            invalid.append(role + " registration changed during a restart-only trial")
        if not s["current"]["active"]:
            invalid.append(role + " registry inactive")
        if not any(p["epoch"] < stop["epoch"] for p in s["proofs"]):
            invalid.append(role + " pre-stop proof missing")
        if any(
            row["proof"] == "MISSING" and row["window"] >= data["start"] for row in s["periods"]
        ):
            invalid.append(role + " period evidence missing")
        for phase in ("before", "after"):
            v = http.get(phase, {}).get(role)
            if not v:
                (invalid if phase == "before" or role == "control" else issues).append(
                    role + " " + phase + " retrieval missing"
                )
                continue
            epoch = (v["unix"] - GENESIS) // 30
            if phase == "before":
                valid = data["start"] <= epoch < stop["epoch"]
            else:
                valid = restart["epoch"] < epoch <= data["stop"] and (
                    not complete or epoch <= journal[-1]["epoch"]
                )
            check(valid, "retrieval outside observation phase")
            status = retrieval(v, role, r["origin"])
            if status != "PASS":
                dest = (
                    failures
                    if status == "FAIL" and phase == "after" and role == "target"
                    else invalid
                    if phase == "before" or role == "control"
                    else issues
                )
                dest.append(role + " " + phase + " retrieval " + status)
    check(mode in ("restart", "cordon"), "invalid trial type")
    during = http.get("during", {})
    for role in ROLES:
        v = during.get(role)
        if not v:
            invalid.append(role + " outage probe missing")
            continue
        check(stop["unix"] < v["unix"] < restart["unix"], "outage probe outside stop")
        status = retrieval(v, role, pair[role]["origin"])
        if role == "control" and status != "PASS":
            invalid.append("control unavailable during stop")
        elif role == "target" and mode == "cordon":
            if status != "PASS":
                invalid.append("retrieval during cordon not verified")
        elif role == "target" and not (
            v.get("error") == "transport" or v["status"] in (502, 503, 504)
        ):
            invalid.append("target outage not confirmed by HTTP")
    if not complete:
        issues.append("operator journal not attested complete")
    outage = [
        p
        for p in target["periods"]
        if stop["epoch"] < p["window"] and p["deadline"] < restart["epoch"]
    ]
    if not outage or not all(p["proof"] == "OVERDUE" for p in outage):
        invalid.append("no clean induced miss")
    if mode == "cordon":
        probe = (during.get("target", {}).get("unix", 0) - GENESIS) // 30
        if not any(p["window"] <= probe <= p["deadline"] for p in outage):
            invalid.append("no exact byte sample inside missed proving window")
    opportunities = [p for p in target["periods"] if p["window"] > restart["epoch"]]
    post = next((p for p in target["proofs"] if p["epoch"] > restart["epoch"]), None)
    until = opportunities[1]["deadline"] if len(opportunities) >= 2 else None
    delay = None
    intervention = "UNKNOWN"
    if post:
        delay = post["timestamp"] - restart["unix"]
        check(delay > 0, "restart clock inconsistent")
        end = post["epoch"]
        if until and end > until:
            failures.append("recovery beyond two full windows")
        if http.get("after", {}).get("target", {}).get("unix", 0) < post["timestamp"]:
            issues.append("need a direct retrieval after first recovered proof")
        rail = next(r for r in target["rails"] if r["rail"] == post["rail"])
        matching = [
            s
            for s in rail["settlement_events"]
            if s["epoch"] >= end and s["through"] >= end and int(s["net"]) > 0
        ]
        if not (matching and rail["cursor_reconciled"] and rail["final"]["settled_through"] >= end):
            issues.append("positive settlement through recovered proof unconfirmed")
    else:
        end = until or data["stop"]
        if until and data["stop"] > until:
            failures.append("no accepted proof within two full windows")
        else:
            issues.append("recovery observation still open")
    if any(
        x["action"] in ("repair", "key_change", "manual_retry", "upgrade") and x["epoch"] <= end
        for x in journal[2:]
    ):
        intervention = "RECORDED"
        failures.append("intervention during recovery")
    elif complete and journal[-1]["epoch"] >= end:
        intervention = "NONE_REPORTED"
    if journal[-1]["epoch"] < end:
        issues.append("operator journal ends too early")
    control_periods = [
        p for p in control["periods"] if stop["epoch"] <= p["deadline"] < data["stop"]
    ]
    if (
        not control_periods
        or any(p["proof"] != "SUCCESS" for p in control_periods)
        or not any(p["epoch"] > restart["epoch"] for p in control["proofs"])
    ):
        invalid.append("unhealthy or insufficient control")
    # A failed control or missing baseline invalidates attribution even if a failure was observed.
    verdict = (
        "INCONCLUSIVE" if invalid else "FAIL" if failures else "INCONCLUSIVE" if issues else "PASS"
    )
    return dict(
        verdict=verdict,
        limitations=invalid + issues,
        failures=failures,
        intervention=intervention,
        missed_during_stop=len(outage),
        first_recovered=post,
        seconds_from_restart=delay,
        recovery_limit=until,
        planned_stop_seconds=restart["unix"] - stop["unix"],
    )


def assess(bundle, client):
    pair = bundle["pair"]
    validate_pair(pair)
    start, end = bundle["start"], bundle["stop"]
    for h in (start, end):
        for r in pair.values():
            binding(client, r, h)
    data = audit(client, NET, start, end, [pair[x]["dataset"] for x in ROLES])
    mode = bundle.get("mode", "restart")
    result = score(data, bundle["journal"], bundle["http"], pair, mode)
    alert = None
    if bundle.get("alert"):
        alert = decision_time(bundle["alert"], pair["target"], *bundle["journal"][:2], data)
    else:
        result["limitations"].append("no finalized decision recorded before restart")
        if result["verdict"] == "PASS":
            result["verdict"] = "INCONCLUSIVE"
    return dict(
        **result,
        **data,
        mode=mode,
        detection=alert,
        journal=bundle["journal"],
        http=bundle["http"],
        pair=pair,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument(
        "action",
        choices=[
            "inspect",
            "freeze",
            "watch",
            "detect",
            "before",
            "during",
            "after",
            "collect",
            "replay",
            *ACTIONS,
        ],
    )
    p.add_argument("--start", type=int)
    p.add_argument("--stop", type=int)
    p.add_argument("--out", type=Path)
    p.add_argument("--owned", action="store_true")
    p.add_argument("--mode", choices=["restart", "cordon"], default="restart")
    p.add_argument("--source", choices=SOURCES, default="glif")
    a = p.parse_args()
    url = SOURCES[a.source]
    d = a.directory
    if a.action == "inspect":
        c = Reads(url)
        check(int(c.get("eth_chainId"), 16) == NET, "wrong chain")
        h = int(c.get("eth_getBlockByNumber", "finalized", False)["number"], 16)
        check(freshness(h, int(time.time())) == "CURRENT", "stale or future inspection")
        print("Calibration finalized", h)
        if all((d / (k + ".json")).exists() for k in ROLES):
            pair = {k: read_json(d / (k + ".json")) for k in ROLES}
            validate_pair(pair)
            for role, r in pair.items():
                rail = binding(c, r, h)
                activation = read(c, NET, h, "activation", r["dataset"])[0]
                print(role, r["dataset"], "rail", rail, "activation", activation)
        return 0
    if a.action == "freeze":
        check(a.owned and a.start, "confirm owned origin and supply a finalized pre-proof height")
        pair = {k: read_json(d / (k + ".json")) for k in ROLES}
        validate_pair(pair)
        c = Reads(url)
        from pdp.chain import check_network

        check_network(c, NET, a.start)
        for r in pair.values():
            binding(c, r, a.start)
            check(
                0 < read(c, NET, a.start, "activation", r["dataset"])[0] < a.start,
                "proving not active",
            )
        save(d / "fixed.json", dict(pair=pair, start=a.start, mode=a.mode))
        return 0
    if a.action == "replay":
        bundle = read_json(d / "run.json")
        c = Reads(records=bundle["rpc"])
    else:
        bundle = read_json(d / "fixed.json")
        validate_pair(bundle["pair"])
        if a.action == "detect":
            journal = [json.loads(s) for s in (d / "journal.jsonl").read_text().splitlines()]
            check(
                len(journal) == 1 and journal[0]["action"] == "stop",
                "detect while target remains interrupted",
            )
            check(not (d / "alert.json").exists(), "alert already captured")
            c = Reads(url)
            path = d / ("probe-" + str(time.time_ns()) + ".json")
            try:
                previous = [read_json(p) for p in d.glob("probe-*.json")]
                floor = max(
                    [bundle["start"]]
                    + [probe["decision"]["finalized"] for probe in previous if "decision" in probe]
                )
                result = detect(c, bundle["pair"]["target"], journal[0])
                observed = int(time.time())
                state = freshness(result["finalized"], observed, floor)
                if state != "CURRENT":
                    save(
                        path,
                        dict(
                            observed_unix=observed,
                            source=a.source,
                            reason=state,
                            floor=floor,
                            rpc=c.export(),
                        ),
                    )
                    print(json.dumps(dict(verdict="INCONCLUSIVE", reason=state)))
                    return 2
            except Exception as exc:
                save(
                    path,
                    dict(observed_unix=int(time.time()), error=type(exc).__name__, rpc=c.export()),
                )
                raise
            captured = dict(
                observed_unix=observed, decision=result, source=a.source, rpc=c.export()
            )
            save(path, captured)
            print(json.dumps(result))
            if result["status"] == "OVERDUE":
                save(d / "alert.json", captured)
                return 0
            return 2
        if a.action == "watch":
            c = Reads(url, batch=4)
            h = int(c.get("eth_getBlockByNumber", "finalized", False)["number"], 16)
            check(freshness(h, int(time.time()), bundle["start"]) == "CURRENT", "stale watch")
            data = audit(c, NET, bundle["start"], h, [bundle["pair"][k]["dataset"] for k in ROLES])
            print("Finalized", h)
            for role, s in zip(ROLES, data["sets"]):
                row = s["periods"][-1]
                latest = s["proofs"][-1] if s["proofs"] else None
                shift = data["length"] if row["proof"] == "SUCCESS" else 0
                print(
                    role,
                    s["dataset"],
                    row["proof"],
                    "overdue deadlines",
                    [r["deadline"] for r in s["periods"] if r["proof"] == "OVERDUE"],
                    "latest receipt",
                    latest and latest["tx"],
                    "next window",
                    row["window"] + shift,
                    "deadline",
                    row["deadline"] + shift,
                    "rail",
                    s["current"]["rail"],
                    "cursor",
                    s["rails"][-1]["final"]["settled_through"],
                )
            return 0 if all(s["proofs"] and not s["missing"] for s in data["sets"]) else 2
        if a.action in ("before", "during", "after"):
            check(a.owned, "confirm ownership of both HTTPS origins")
            observations = {r: measure(r, bundle["pair"][r]["origin"]) for r in ROLES}
            save(d / (a.action + ".json"), observations)
            print(json.dumps(observations, indent=2))
            ok = {
                role: retrieval(v, role, bundle["pair"][role]["origin"])
                for role, v in observations.items()
            }
            if a.action == "during" and bundle.get("mode", "restart") == "restart":
                target = observations["target"]
                return (
                    0
                    if ok["control"] == "PASS"
                    and (target.get("error") == "transport" or target["status"] in (502, 503, 504))
                    else 2
                )
            return (
                0 if all(v == "PASS" for v in ok.values()) else (1 if "FAIL" in ok.values() else 2)
            )
        if a.action in ACTIONS:
            with (d / "journal.jsonl").open("a", encoding="utf8") as f:
                f.write(json.dumps(mark(a.action)) + "\n")
            return 0
        check(a.stop and a.stop > bundle["start"], "supply finalized stop height")
        bundle.update(
            stop=a.stop,
            alert=read_json(d / "alert.json") if (d / "alert.json").exists() else None,
            http={
                k: read_json(d / (k + ".json"))
                for k in ("before", "during", "after")
                if (d / (k + ".json")).exists()
            },
            journal=[json.loads(s) for s in (d / "journal.jsonl").read_text().splitlines()],
        )
        c = Reads(url, batch=4)
        bundle["source"] = a.source
    report = assess(bundle, c)
    if a.action == "collect":
        save(d / "run.json", dict(**bundle, rpc=c.export()))
    from pdp.reports import write

    write(report, a.out)
    return {"PASS": 0, "FAIL": 1, "INCONCLUSIVE": 2}[report["verdict"]]


def cli():
    try:
        sys.exit(main())
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        OSError,
        StopIteration,
    ) as exc:
        print("INCONCLUSIVE", str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        sys.exit(2)


if __name__ == "__main__":
    cli()
