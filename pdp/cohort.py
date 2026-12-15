"""Prospective cohort 1. See prospective/rule.md for the prior decision rule."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256

from pdp.rpc import Reads, check
from pdp.chain import read, view, words, PROOF, logs
from pdp.audit import block, accepted, state
from pdp.history import GLIF, ROOT
from pdp.collect_history import IDS

HOME = ROOT / "prospective"
ANCHOR = 6630379
NET = 314


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def store(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=1)
        f.write("\n")


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def height(c, tag):
    return int(c.get("eth_getBlockByNumber", tag, False)["number"], 16)


def window(a, h):
    n = (h + 12 + 60 - a + 2879) // 2880
    return a + 2880 * n - 60, n - 1


def choose(c):
    check(
        int(c.get("eth_chainId"), 16) == NET and height(c, "finalized") >= ANCHOR, "chain or anchor"
    )
    block(c, ANCHOR)
    check(read(c, NET, ANCHOR, "config")[:3] == [2880, 60, 5], "config changed")
    ids = [i for i in range(1501, 2101) if i not in IDS]
    acts = c.many([view(NET, ANCHOR, "activation", i) for i in ids])
    h = height(c, "latest")
    check(h >= ANCHOR, "stale head")
    schedule = sorted(
        (window(a, h)[0], i, a) for i, x in zip(ids, acts) if 0 < (a := words(x, 1)[0]) < ANCHOR
    )
    selection = []
    for opens, i, a in schedule:
        d = read(c, NET, ANCHOR, "dataset", i)
        if d[12] == i and d[0] and d[9] and not d[8]:
            selection.append(
                dict(
                    dataset=i,
                    provider=d[9],
                    rail=d[0],
                    activation=a,
                    period=window(a, h)[1],
                    opens=opens,
                    deadline=opens + 60,
                )
            )
        if len(selection) == 5:
            break
    return dict(
        rule_sha256=digest(HOME / "rule.md"),
        anchor=ANCHOR,
        schedule_head=h,
        candidates=len(ids),
        activated=len(schedule),
        sets=selection,
    )


def freeze():
    path = HOME / "freeze.json"
    check(not path.exists(), "already enrolled")
    c = Reads(GLIF)
    tail = Reads(GLIF)
    start = now()
    try:
        group = choose(c)
        end = height(tail, "latest")
        frozen = dict(
            start=start,
            frozen=now(),
            freeze_head=end,
            group=group,
            selection=c.export(),
            tail=tail.export(),
        )
        store(path, frozen)
        print(frozen["frozen"], end, group)
    except Exception as exc:
        store(
            HOME / ("failure-" + str(int(datetime.now().timestamp())) + ".json"),
            dict(
                start=start,
                ended=now(),
                error=type(exc).__name__,
                selection=c.export(),
                tail=tail.export(),
            ),
        )
        raise


def frozen_group():
    d = json.loads((HOME / "freeze.json").read_bytes())
    group = choose(Reads(records=d["selection"]))
    check(group == d["group"] and len(group["sets"]) == 5, "frozen IDs or rule changed")
    tail = Reads(records=d["tail"])
    h = height(tail, "latest")
    check(h == d["freeze_head"] >= group["schedule_head"], "bad freeze header")
    anchor_time = int(tail.get("eth_getBlockByNumber", "latest", False)["timestamp"], 16)
    start = datetime.fromisoformat(d["start"])
    end = datetime.fromisoformat(d["frozen"])
    check(start <= end and anchor_time <= end.timestamp(), "inconsistent enrollment clock")
    check(
        all(end.timestamp() < anchor_time + 30 * (x["opens"] - h) for x in group["sets"]),
        "late wall-clock enrollment",
    )
    return d


def evaluate(c, entry, prior, h):
    i = entry["dataset"]
    opens = entry["opens"]
    if prior >= opens:
        return "INCONCLUSIVE", "LATE_FREEZE", None
    if h < opens:
        return "INCONCLUSIVE", "NOT_OPEN", None
    check(read(c, NET, h, "config")[:3] == [2880, 60, 5], "changed proving configuration")
    for height_ in (ANCHOR, h):
        s = state(c, NET, i, height_)
        check(
            s["active"]
            and all(s[k] == entry[k] for k in ("dataset", "provider", "activation", "rail")),
            "identity or active state changed",
        )
    bit = read(c, NET, h, "proven", i, entry["period"])[0]
    proofs = logs(c, NET, opens, min(h, entry["deadline"]), PROOF, [i])
    check(len(proofs) == bit and bit in (0, 1), "bit and event mismatch")
    if bit:
        event = accepted(c, NET, proofs[0], 5)
        return "PASS", "ACCEPTED", event
    if h > entry["deadline"]:
        return "FAIL", "OVERDUE", None
    return "INCONCLUSIVE", "PENDING", None


def observe(frozen, c, requested):
    check(int(c.get("eth_chainId"), 16) == NET, "wrong chain")
    h = height(c, "finalized")
    check(
        h >= ANCHOR
        and block(c, h)["hash"] == c.get("eth_getBlockByNumber", "finalized", False)["hash"],
        "header mismatch",
    )
    rows = []
    for entry in frozen["group"]["sets"]:
        if entry["dataset"] not in requested:
            continue
        try:
            verdict, reason, e = evaluate(c, entry, frozen["freeze_head"], h)
        except (ValueError, IndexError, KeyError, TypeError, AttributeError) as exc:
            verdict, reason, e = "INCONCLUSIVE", "UNVERIFIED: " + str(exc)[:110], None
        rows.append(
            dict(
                **entry,
                height=h,
                decision=verdict,
                reason=reason,
                accepted=e["epoch"] if e else None,
                tx=e["tx"] if e else None,
                timestamp=e["timestamp"] if e else None,
            )
        )
    return rows


def write_csv(path, rows):
    with path.open("x", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def summarize(frozen, shots):
    pending = {e["dataset"] for e in frozen["group"]["sets"]}
    history = []
    latest = {}
    clock = datetime.fromisoformat(frozen["frozen"])
    for shot in shots:
        start = datetime.fromisoformat(shot["started"])
        finish = datetime.fromisoformat(shot["ended"])
        check(clock <= start <= finish, "out-of-order observation")
        clock = finish
        if "error" in shot:
            continue
        rows = observe(frozen, Reads(records=shot["rpc"]), pending)
        check(rows == shot["rows"], "altered prospective observation")
        for row in rows:
            i = row["dataset"]
            row["checked_utc"] = shot["ended"]
            t = row["timestamp"]
            check(row["height"] >= latest.get(i, {}).get("height", 0), "finality regressed")
            row["receipt_observation_lag_s"] = (
                int(datetime.fromisoformat(shot["ended"]).timestamp()) - t if t else None
            )
            check(t is None or row["receipt_observation_lag_s"] >= 0, "negative lag")
            history.append(row)
            latest[i] = row
            if row["decision"] != "INCONCLUSIVE":
                pending.discard(i)
    return history, list(latest.values()), pending


def replay(out=None):
    frozen = frozen_group()
    shots = [json.loads(p.read_bytes()) for p in sorted((HOME / "observations").glob("*.json"))]
    history, last, pending = summarize(frozen, shots)
    if out:
        out.mkdir(exist_ok=False, parents=True)
        check(len(last) == 5, "incomplete observation inventory")
        write_csv(out / "observations.csv", history)
        write_csv(out / "windows.csv", last)
        report = dict(
            rule=frozen["group"]["rule_sha256"],
            frozen=frozen["frozen"],
            freeze_head=frozen["freeze_head"],
            scope="first scheduled proof only",
            enrollment_candidates=frozen["group"]["candidates"],
            positive_activations=frozen["group"]["activated"],
            counts={
                v: sum(r["decision"] == v for r in last) for v in ("PASS", "FAIL", "INCONCLUSIVE")
            },
            read_failures=sum("error" in x for x in shots),
            rows=last,
        )
        (out / "report.json").write_bytes((json.dumps(report, indent=2) + "\n").encode())
    return last, pending


def watch():
    import time

    frozen = frozen_group()
    d = HOME / "observations"
    d.mkdir(exist_ok=True)
    group = frozen["group"]["sets"]
    first = min(x["opens"] for x in group)
    last = max(x["deadline"] for x in group)
    b = frozen["tail"][0][2]
    origin = int(b["timestamp"], 16) - 30 * int(b["number"], 16)
    end_time = origin + 30 * (last + 60)
    _, pending = replay()
    while pending and time.time() < end_time:
        start = now()
        c = Reads(GLIF)
        try:
            rows = observe(frozen, c, pending)
            shot = dict(started=start, ended=now(), rpc=c.export(), rows=rows)
            print(start, [(x["dataset"], x["height"], x["reason"]) for x in rows], flush=True)
            for x in rows:
                if x["decision"] != "INCONCLUSIVE":
                    pending.discard(x["dataset"])
            if rows and rows[0]["height"] > last + 8:
                pending.clear()
        except (ValueError, TypeError, IndexError, AttributeError, KeyError, OSError) as e:
            shot = dict(started=start, ended=now(), rpc=c.export(), error=type(e).__name__)
            print("RPC error recorded", start, flush=True)
        store(d / (str(time.time_ns()) + ".json"), shot)
        if pending:
            next_open = min(e["opens"] for e in group if e["dataset"] in pending)
            time.sleep(min(1000, max(110, origin + 30 * max(first, next_open) + 480 - time.time())))
    print("Observation cycle finished", now(), flush=True)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["freeze", "watch", "replay"])
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.mode == "freeze":
        freeze()
    elif args.mode == "watch":
        watch()
    else:
        print(json.dumps(replay(args.out)[0], indent=2))
