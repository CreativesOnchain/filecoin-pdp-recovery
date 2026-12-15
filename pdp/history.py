"""Reissue each original read individually and verify the full saved comparison offline."""

import csv
import json
from pathlib import Path
from pdp.rpc import Reads, check, call

ROOT = Path(__file__).resolve().parents[1] / "evidence"
BASE = ROOT / "baseline"
GLIF = "https://api.node.glif.io/rpc/v1"


def verify(client):
    check(int(client.get("eth_chainId"), 16) == 314, "wrong chain")
    from evidence.baseline import recovery

    recovery.check_hashes()
    rows = []
    count = 0
    for path in sorted((BASE / "evidence").glob("*.json")):
        d = json.loads(path.read_bytes())
        h = d["block"]
        vals = client.many([call(a, b, h) for a, b in d["calls"]])
        check([[True, v.lower()] for v in vals] == d["results"], f"disagreement at {h}")
        count += len(vals)
        if d["columns"] == ["dataset"]:
            discovery = {k: int(v, 16) for k, v in zip(d["ids"], vals) if int(v, 16)}
            continue
        for n, ident in enumerate(d["ids"]):
            rail, last, live, leaves = vals[4 * n : 4 * n + 4]
            raw = bytes.fromhex(rail[2:])
            check(len(raw) == 416, "unknown data set ABI")
            fields = [int.from_bytes(raw[j : j + 32], "big") for j in range(0, 416, 32)]
            check(
                fields[12] == ident
                and int(live, 16) == 1
                and int(leaves, 16) > 0
                and fields[8] == 0
                and fields[0] > 0
                and fields[9] > 0,
                "identity or lifecycle",
            )
            rows.append(
                dict(
                    epoch=h,
                    dataset=ident,
                    rail=fields[0],
                    provider=fields[9],
                    last=int(last, 16),
                    leaves=int(leaves, 16),
                    payee=f"0x{fields[4]:040x}",
                    creation_provider=f"0x{fields[5]:040x}",
                )
            )
    check(count == 552 and len(discovery) == 19, "wrong number of reads")
    check(
        dict(
            (r["rail"], r["dataset"]) for r in rows if r["epoch"] == 6597632 and r["provider"] == 1
        )
        == discovery,
        "rail discovery disagrees",
    )
    by_id = {(r["epoch"], r["dataset"]): r for r in rows}
    with (BASE / "pilot.csv").open(newline="") as f:
        saved = list(csv.DictReader(f))
    js = json.loads((BASE / "pilot.json").read_bytes())["observations"]
    check(
        json.loads(
            (BASE / "index.html")
            .read_text(encoding="utf8")
            .split("const series=")[1]
            .split(";\n")[0]
        )
        == js,
        "HTML disagrees",
    )
    check(
        [{k: str(v) for k, v in r.items()} for d in js for r in d["cases"]] == saved
        and len(saved) == 125,
        "CSV/JSON disagreement",
    )
    for s in saved:
        row = by_id[int(s["epoch"]), int(s["dataset"])]
        for k in ("rail", "provider", "last", "leaves"):
            check(row[k] == int(s["current_rail" if k == "rail" else k]), "published mismatch")
    proof = json.loads((BASE / "proof851/blockscout.json").read_bytes())
    methods = {
        "getDataSetLastProvenEpoch": "04595c1a",
        "dataSetLive": "ca759f27",
        "getNextChallengeEpoch": "6ba4608f",
    }
    calls = proof["calls"]
    extra = client.many(
        [
            call(proof["contract"], "0x" + methods[c["method"]] + f"{851:064x}", c["block"])
            for c in calls
        ]
    )
    check(
        len(extra) == 6
        and all(
            len(v) == 66 and int(v, 16) == int(c["data"]["result"]) for c, v in zip(calls, extra)
        ),
        "851 changed",
    )
    check(
        by_id[6602725, 1655]["rail"] == 2743
        and by_id[6602726, 1655]["rail"] == 3518
        and by_id[6602726, 1655]["last"] == 6602473,
        "boundary changed",
    )
    return rows


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect", type=Path, help="write a new GLIF comparison")
    args = p.parse_args()
    if args.collect:
        client = Reads(GLIF)
        rows = verify(client)
        with args.collect.open("x", encoding="utf8") as f:
            json.dump(client.export(), f, indent=1)
    else:
        client = Reads(records=json.loads((ROOT / "captures/direct.json").read_bytes()))
        rows = verify(client)
    print(
        f"Matched 552 original batch entries and six 851 reads. {len(client.used) - 1} unique calls."
    )
