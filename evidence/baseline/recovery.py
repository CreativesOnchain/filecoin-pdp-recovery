"""Rebuild a fixed Filecoin mainnet comparison or collect your own pair of observations."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "evidence"
FWS = "0x8408502033C418E1bbC97cE9ac48E5528F371A9f"
PDP = "0xBADd0B92C1c71d02E7d520f64c0876538fa2557F"
MULTI = "0xcA11bde05977b3631167028862bE2a173976CA11"
# First four bytes of keccak256 over the ABI signature, each takes one uint256.
METHODS = {"dataset": (FWS, "2ad6e6b5"),  # railToDataSet
           "rail": (FWS, "bdaac056"),     # getDataSet
           "last": (PDP, "04595c1a"),     # getDataSetLastProvenEpoch
           "live": (PDP, "ca759f27"),     # dataSetLive
           "leaf": (PDP, "a531998c")}     # getDataSetLeafCount
FIELDS = ["rail", "last", "live", "leaf"]
HEIGHTS = [6594000, 6597632, 6602726, 6611647, 6628000]
EXTRA = [1225, 1493, 1655, 1477, 1492, 1607]
CHECK = [550, 851, 1477, 1492, 1607]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def utc(h):
    return datetime.fromtimestamp(1598306400 + 30*h, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def call(col, ident):
    addr, selector = METHODS[col]
    return [addr, "0x" + selector + format(ident, "064x")]


def decode(blob, count):
    require(isinstance(blob, str) and re.fullmatch("0x[0-9a-fA-F]{%d}" % (64 * count), blob),
            "Unexpected return length or ABI. Do not interpret as zero.")
    return [int(blob[i:i+64], 16) for i in range(2, len(blob), 64)]


def parse(capture, height, ids, columns, *, batched=True):
    require(bool(ids) and len(set(ids)) == len(ids) and all(i > 0 for i in ids), "Bad or empty ID set")
    require((capture["chain_id"], capture["block"]) == (314, height), "Wrong chain or height")
    if batched:
        require((capture["contract"], capture["method"]) == (MULTI, "tryAggregate"), "Wrong batch source")
    require((capture["ids"], capture["columns"]) == (ids, columns), "Cohort or field list changed")
    require(capture["calls"] == [call(col, i) for i in ids for col in columns], "Call mismatch")
    results = capture["results"]
    require(len(results) == len(ids)*len(columns), "Missing or extra return data")
    out = {}
    for n, ident in enumerate(ids):
        values = {}
        for j, col in enumerate(columns):
            ok, blob = results[n*len(columns) + j]
            require(ok is True, f"Unreadable {col} for {ident} at {height}")
            words = decode(blob, 13 if col == "rail" else 1)
            if col == "rail":
                require(words[12] == ident and words[9] > 0, "Unresolved data set or provider")
                values.update(rail=words[0], provider=words[9], end=words[8])
            else:
                values[col] = words[0]
        if "last" in values:
            require(0 <= values["last"] <= height and values["live"] in (0, 1), "Bad verifier state")
        out[ident] = values
    return out


def compare(samples):
    heights = list(samples)
    require(len(heights) >= 2 and heights == sorted(heights), "Need increasing heights")
    first = samples[heights[0]]
    require(first and all(set(s) == set(first) for s in samples.values()), "Missing data set")
    rows = []
    previous = first
    for h, sample in samples.items():
        for ident, x in sample.items():
            baseline = first[ident]
            require(x["provider"] == baseline["provider"], "Provider ID changed. Review attribution.")
            require(x["last"] >= previous[ident]["last"], "Last-proven field decreased")
            if not x["live"] or not x["leaf"] or not x["rail"] or x["end"] or not x["last"]:
                state = "review_lifecycle"
            elif not baseline["live"] or not baseline["leaf"] or not baseline["rail"] or baseline["end"] or not baseline["last"]:
                state = "review_baseline"
            elif h == heights[0]:
                state = "baseline"
            else:
                state = "advanced" if x["last"] > baseline["last"] else "unchanged"
            rows.append(dict(epoch=h, utc=utc(h), provider=x["provider"], dataset=ident,
                             initial_rail=baseline["rail"], current_rail=x["rail"], live=x["live"],
                             leaves=x["leaf"], end_epoch=x["end"], initial_last=baseline["last"],
                             last=x["last"], state=state))
        previous = sample
    return rows


def check_hashes():
    lines = (ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    expected = {"evidence/" + str(h) + ".json" for h in HEIGHTS + [6602725]}
    expected.update(["evidence/6597632-discovery.json", "proof851/blockscout.json"])
    entries = dict(line.split("  ", 1)[::-1] for line in lines)
    require(set(entries) == expected and len(lines) == len(entries), "Incomplete hash manifest")
    for name, digest in entries.items():
        require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == digest, f"Changed capture {name}")


def rpc(url, method, params):
    body = json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params)).encode()
    with urlopen(Request(url, body, {"Content-Type": "application/json"}), timeout=35) as response:
        result = json.load(response)
    require(result.get("id") == 1 and "result" in result and not result.get("error"),
            f"{method} failed. Check the network, contract version and archive coverage.")
    return result["result"]


def endpoint():
    url = os.environ.get("FILECOIN_RPC_URL", "")
    require(url.startswith(("https://", "http://")), "Set FILECOIN_RPC_URL to a Filecoin archive RPC")
    require(int(rpc(url, "eth_chainId", []), 16) == 314, "Expected mainnet, chain ID 314")
    return url


def direct(url, h, request):
    addr, calldata = request
    return rpc(url, "eth_call", [dict(to=addr, data=calldata), hex(h)])


def load_capture(h, ids, columns, url=None, suffix=""):
    record = json.loads((SOURCE/f"{h}{suffix}.json").read_text(encoding="utf-8"))
    rows = parse(record, h, ids, columns)
    if url:
        for req, (_, saved) in zip(record["calls"], record["results"]):
            require(direct(url, h, req).lower() == saved.lower(), f"RPC disagreement at {h} for {req}")
    return rows


def replay(url=None):
    check_hashes()
    mapping = load_capture(6597632, list(range(3204, 3485, 8)), ["dataset"], url, "-discovery")
    pairs = [(k, v["dataset"]) for k, v in mapping.items() if v["dataset"]]
    require(len(pairs) == 19, "Unexpected sampling frame")
    ids = [i for _, i in pairs] + EXTRA
    snapshots = {h: load_capture(h, ids, FIELDS, url) for h in HEIGHTS}
    for rail, i in pairs:
        x = snapshots[6597632][i]
        require(x["rail"] == rail and x["provider"] == 1, "Rail mapping mismatch")
    partial = load_capture(6602725, [1225, 1493, 1655, 851], FIELDS, url)
    require((partial[1655]["rail"], snapshots[6602726][1655]["rail"]) == (2743, 3518),
            "Boundary for data set 1655 no longer matches")
    rows = compare(snapshots)
    require(all(r["live"] and r["leaves"] and not r["end_epoch"] for r in rows), "Lifecycle change")
    for h in HEIGHTS[2:]:
        now = [r for r in rows if r["epoch"] == h]
        require(all(r["current_rail"] != r["initial_rail"] for r in now), "Expected rail transition")
        require(sorted(r["dataset"] for r in now if r["state"] == "unchanged") ==
                (CHECK if h != HEIGHTS[-1] else []), "Unexpected unchanged set")
    for i in ids:
        if i not in CHECK:
            require(snapshots[6611647][i]["last"] > 6602726, "Expected progress after December 4")
        require(snapshots[6628000][i]["last"] > 6611647, "Expected progress after December 7")
    require(all(r["state"] == "advanced" for r in rows[-len(ids):]), "Unresolved comparison")
    return rows


def observe(url, ids, heights):
    require(0 < len(ids) <= 25 and len(set(ids)) == len(ids) and all(0 < i < 2**256 for i in ids),
            "Use 1 to 25 distinct positive data set IDs")
    require(0 < heights[0] < heights[1], "Supply two increasing positive block heights")
    samples = {}
    for h in heights:
        calls = [call(c, i) for i in ids for c in FIELDS]
        # Same schema as the historical batches, collected one view at a time.
        rec = dict(chain_id=314, block=h, ids=ids,
                   columns=FIELDS, calls=calls, results=[[True, direct(url, h, req)] for req in calls])
        samples[h] = parse(rec, h, ids, FIELDS, batched=False)
    return compare(samples)


def report(rows, path=None):
    if path:
        with open(path, "x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    for h in sorted({r["epoch"] for r in rows}):
        group = [r for r in rows if r["epoch"] == h]
        ids = [r["dataset"] for r in group if r["state"] == "unchanged"]
        if all(r["state"] == "baseline" for r in group):
            print(f"{utc(h)} UTC | {h} | {len(group)} sets | baseline")
            continue
        advanced = sum(r["state"] == "advanced" for r in group)
        review = sum(r["state"].startswith("review") for r in group)
        print(f"{utc(h)} UTC | {h} | {len(group)} sets | {advanced} advanced | {review} review | "
              f"{len(ids)} unchanged {ids if ids else ''}".strip())
    print("Compared with the first height. No inference of accepted proofs, retrieval or payout.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", help="Write a new CSV, refusing to overwrite an existing file")
    parser.add_argument("--online", action="store_true", help="Check all 552 saved subcalls at their original heights")
    parser.add_argument("--ids", type=int, nargs="+", help="Observe an explicit set of live mainnet IDs")
    parser.add_argument("--heights", type=int, nargs=2, metavar=("BEFORE", "AFTER"))
    args = parser.parse_args()
    if bool(args.ids) != bool(args.heights) or (args.ids and args.online):
        parser.error("Use --ids with --heights, separately from --online")
    if args.ids:
        rows = observe(endpoint(), args.ids, args.heights)
    else:
        rows = replay(endpoint() if args.online else None)
        print("Archive values matched." if args.online else "Saved observations verified offline.")
    report(rows, args.csv)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, AttributeError, IndexError) as err:
        sys.exit(f"Check incomplete: {err}")
