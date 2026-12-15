"""Check the first fully exposed challenge window with only state available at its close."""

from pathlib import Path
import json
from pdp.chain import view, words, check_network
from pdp.rpc import check, Reads
from pdp.history import ROOT, GLIF
from pdp.collect_history import IDS, START, STOP
from pdp.audit import audit


def examine(sets, c):
    targets = []
    for s in sets:
        i = s["dataset"]
        (move,) = s["moves"]
        period = next(p for p in s["periods"] if p["window"] > move["epoch"])
        targets.append((i, move, period))
    check_network(c, 314, max(p["deadline"] + 1 for i, m, p in targets))
    qs = []
    for i, m, p in targets:
        h = p["deadline"] + 1
        qs.extend(
            [
                view(314, h, "proven", i, p["period"]),
                view(314, h, "dataset", i),
                view(314, h, "live", i),
                view(314, h, "leaves", i),
            ]
        )
    response = c.many(qs)
    results = []
    for j, (i, m, p) in enumerate(targets):
        bitmap, ds, live, leaves = response[4 * j : 4 * j + 4]
        bit = words(bitmap, 1)[0]
        d = words(ds, 13)
        check(
            d[12] == i
            and d[0] == m["rail"]
            and not d[8]
            and words(live, 1) == [1]
            and words(leaves, 1)[0] > 0,
            "lifecycle changed at first decision",
        )
        check(
            (bit, p["proof"]) in ((1, "SUCCESS"), (0, "OVERDUE")), "early read / event disagreement"
        )
        results.append(
            dict(
                dataset=i,
                provider=d[9],
                rail=m["rail"],
                retarget=m["epoch"],
                opens=p["window"],
                deadline=p["deadline"],
                check_epoch=p["deadline"] + 1,
                proven=bit,
                decision="PASS" if bit else "FAIL",
                tx=p["tx"],
            )
        )
    return results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path)
    args = parser.parse_args()
    folder = ROOT / "captures"
    data = audit(
        Reads(records=json.loads((folder / "mainnet.json").read_bytes())), 314, START, STOP, IDS
    )
    c = (
        Reads(GLIF)
        if args.collect
        else Reads(records=json.loads((folder / "first_window.json").read_bytes()))
    )
    results = examine(data["sets"], c)
    if args.collect:
        with args.collect.open("x", encoding="utf8") as f:
            json.dump(c.export(), f, indent=1)
    print(
        "First-window misses",
        [(r["dataset"], r["check_epoch"]) for r in results if not r["proven"]],
    )
