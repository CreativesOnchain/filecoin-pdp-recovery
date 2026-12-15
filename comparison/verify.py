"""Offline consistency checks for the companion review. Run reproduce.py first."""
import csv
from datetime import datetime
import json
from pathlib import Path
from collections import Counter

BASE = Path(__file__).resolve().parent
RESULTS = BASE.parent / "results"
GENESIS = 1667326380
PERIOD = 240
TOPIC = {
    "NextProvingPeriod": "0xc099ffec4e3e773644a4d1dda368c46af853a0eeb15babde217f53a657396e1e",
    "FaultRecord": "0xff5f076c63706be9f7eaafa8329db4a9ce9b9e3cd6e53470f05491e2043e1a81",
    "RailSettled": "0x14e2efd598f2db6bfe762fcf9a830ffdfcba170d263d4a4956f36176ba82d3f3",
}
CONTRACT = {
    "NextProvingPeriod": "0x85e366cf9dd2c0ae37e963d9556f5f4718d6417c",
    "FaultRecord": "0x02925630df557f957f70e112ba06e50965417ca0",
    "RailSettled": "0x09a0fdc2723fad1a7b8e3e00ee5df73841df55a0",
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def rows(group, name):
    with (RESULTS / group / (name + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def one(values, **fields):
    hits = [r for r in values if all(r[k] == str(v) for k, v in fields.items())]
    check(len(hits) == 1, f"Expected one record for {fields}, got {len(hits)}")
    return hits[0]


def numbers(row, names):
    return tuple(int(row[n]) for n in names.split())


def pending_estimate(height, next_deadline, period):
    # One eligible PROVING set in Dealbot's query. See comparison/README.md for pinned sources.
    if height <= next_deadline or period == 0:
        return 0
    return (height - next_deadline - 1) // period


def indexed_deadline(history, at):
    # Nonempty dataset with no deactivation before either decision.
    deadline = None
    for height in history:
        if height > at:
            break
        if deadline is None:
            deadline = height + PERIOD
        else:
            skipped = max(0, (height - deadline - 1) // PERIOD)
            deadline += PERIOD * (1 + skipped)
    check(deadline is not None, "Missing initial activation")
    return deadline


def decode(log):
    event = log["event"]
    topics = log["topics"]
    check(log["address"].lower() == CONTRACT[event] and topics[0] == TOPIC[event], "Event source mismatch")
    check(all(x is None for x in topics[2:]), "Unexpected indexed fields")
    data = bytes.fromhex(log["data"][2:])
    check(len(data) == (160 if event == "RailSettled" else 64), "Unexpected ABI length")
    return (int(topics[1], 16),) + tuple(int.from_bytes(data[i:i+32], "big") for i in range(0, len(data), 32))


def run():
    doc = json.loads((BASE / "observations.json").read_bytes())
    check(doc["chain"] == 314159, "Wrong network")
    events = {}
    for group in ("restart", "cordon"):
        for row in rows(group, "events"):
            key = (row["tx"], int(row["log_index"]))
            check(events.setdefault(key, row) == row, "Overlapping event conflict")
    counts = Counter(x["kind"] for x in events.values())
    check(counts == {"proof": 8, "settlement": 8}, "Unexpected review totals")
    print(f"Both trials together contain {counts['proof']} distinct proofs and {counts['settlement']} distinct settlements.")
    rec = doc["recovery"]
    check((rec["dataset"], rec["method"], rec["status"], rec["epoch"]) ==
          ("62863", "provePossession", "ok", 4333228), "Bad recovery input")
    one(events.values(), tx=rec["hash"], kind="proof", dataset=62863, rail=71255, epoch=rec["epoch"])
    schedule = {}
    for call in doc["history"]:
        h = call["block_number"]
        check(call["to"].lower() == CONTRACT["NextProvingPeriod"] and call["status"] == "success"
              and call["from"] == doc["address"], "Unexpected sender, contract or outcome")
        check(datetime.fromisoformat(call["timestamp"]).timestamp() == GENESIS + 30*h, "Incorrect epoch time")
        if call["method"] == "nextProvingPeriod":
            schedule[h] = call["hash"]
        else:
            one(events.values(), tx=call["hash"], epoch=h, kind="proof", dataset=62863)
    check(sorted(schedule) == [4332285, 4332535, 4333015, 4333247, 4333496], "Unexpected schedule trace")
    one(rows("restart", "identities"), epoch=4332288, dataset=62863, activation=min(schedule),
        worker=doc["address"].lower())
    decoded = {}
    for log in doc["logs"]:
        height, event = log["block_number"], log["event"]
        fields = decode(log)
        key = (height, event)
        check(key not in decoded, "Duplicate explorer event")
        decoded[key] = fields
        if event == "RailSettled":
            e = events[log["tx"], log["index"]]
            check(int(e["epoch"]) == height and fields == numbers(e, "rail gross net commission network_fee through"),
                  "Public payment log differs from archive")
        else:
            check(schedule[height] == log["tx"] and fields[0] == 62863, "Scheduling transaction mismatch")
    check(decoded[4333491, "RailSettled"] == (71255, 0, 0, 0, 0, 4333485), "Wrong target settlement")
    check(decoded[4333493, "RailSettled"] == (71256, 333339956267280, 331673256485943, 0, 1666699781337, 4333486),
          "Wrong control settlement")
    check(decoded[4333247, "NextProvingPeriod"] == (62863, 4333465, 33027), "Scheduling call mismatch")
    check(decoded[4333015, "FaultRecord"] == (62863, 1, 4332765), "Restart fault mismatch")
    check(decoded[4333496, "FaultRecord"] == (62863, 1, 4333485), "Cordon fault mismatch")

    for group, desired, later in (("restart", 1, 4333015), ("cordon", 0, 4333496)):
        d = one(rows(group, "detection"), dataset=62863, rail=71255, status="OVERDUE")
        h, due, period = numbers(d, "finalized deadline period")
        check(h == due + 3 and due == min(schedule) + (period + 1)*PERIOD, "Decision timing changed")
        check(int(d["observed_unix"]) == GENESIS + due*30 + int(d["seconds_after_deadline"]), "Lag mismatch")
        indexed = indexed_deadline(sorted(schedule), h)
        estimate = pending_estimate(h, indexed, PERIOD)
        check(estimate == desired and h < later, "Unexpected modeled gauge")
        check(decoded[later, "FaultRecord"][2] == indexed, "Prior deadline mismatch")
        for dataset, rail, state, gross, end in [(62863, 71255, "FAULTED", 0, due),
                                                  (62864, 71256, "PROVEN", 333339956267280, due+1)]:
            one(rows(group, "periods"), dataset=dataset, rail=rail, period=period, deadline=end,
                service=state, cursor="COVERED")
            one(events.values(), dataset=dataset, rail=rail, kind="settlement", through=end, gross=gross)
            one(events.values(), dataset=dataset, rail=rail, kind="settlement", through=end-PERIOD)
        print(f"{group} at {h}: indexed deadline {indexed}, modeled overdue count {estimate}, dataset overdue")
    check([pending_estimate(4333485+i, 4333485, PERIOD) for i in (0, 1, 240, 241)] == [0, 0, 0, 1],
          "Gauge boundary changed")
    http = one(rows("cordon", "retrieval"), phase="during", role="target", status=200, size=1048576, match=True)
    check(GENESIS + 30*4333465 <= int(http["unix"]) < GENESIS + 30*4333485, "Read outside window")
    old = one(rows("restart", "retrieval"), role="target", phase="before")
    check(http["sha256"] == old["sha256"] and http["path"] == old["path"], "Stored object changed")
    for dataset, prior, now, count in ((1225, 2160, 3490, 0), (1493, 2562, 3503, 0), (1655, 2743, 3518, 2)):
        hist = rows("mainnet", "events")
        one(hist, dataset=dataset, kind="retarget", rail=now, previous=prior)
        one(rows("mainnet", "first-window"), dataset=dataset, rail=now, decision="PASS")
        paid = [r for r in hist if r["kind"] == "settlement" and numbers(r, "dataset rail") == (dataset, now)]
        check(len(paid) == count and all(int(x["gross"]) > 0 for x in paid), "Replacement receipt mismatch")
        print(f"Mainnet {dataset}: {prior} to {now}, first proof passed, {count} replacement settlements")
    print("Checks passed. Modeled gauge only. No live Dealbot observations.")


if __name__ == "__main__":
    run()
