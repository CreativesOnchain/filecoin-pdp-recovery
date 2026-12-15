"""Replay test USDFC transfers into the dedicated client. No wallet access."""

import json
from datetime import datetime, timezone
from pathlib import Path

from pdp.audit import block
from pdp.balances import LAB, audit_funds
from pdp.calibration import NET, SOURCES, freshness
from pdp.chain import word, words
from pdp.cohort import write_csv
from pdp.rpc import Reads, call, check

HOME = Path(__file__).resolve().parents[1] / "evidence" / "deposits"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
START = 4331627


def verify(d):
    c = Reads(records=d["rpc"])
    public = json.loads((LAB / "addresses.json").read_bytes())
    to = public["client"]["address"].lower()
    funds = audit_funds(c, public)
    token = funds["settings"]["token"]
    h = funds["settings"]["height"]
    now = datetime.fromisoformat(d["observed"])
    top = c.get("eth_getBlockByNumber", "latest", False)
    tip = int(top["number"], 16)
    check(d["source"] in SOURCES and int(c.get("eth_chainId"), 16) == NET, "unexpected chain")
    check(d["finalized"] == h <= tip == d["latest"] and START <= h, "invalid heads")
    destination = word(int(to, 16))
    total = int(c.many([call(token, "0x70a08231" + destination[2:], tip)])[0], 16)
    final = int(next(r["test_usdfc_base"] for r in funds["balances"] if r["role"] == "client"))
    check(
        str(total) == d["latest_usdfc"] and str(final) == d["finalized_usdfc"], "balance mismatch"
    )
    logs = c.get(
        "eth_getLogs",
        dict(
            address=token,
            fromBlock=hex(START),
            toBlock=hex(tip),
            topics=[TRANSFER, None, destination],
        ),
    )
    transfers = []
    seen = set()
    for e in logs:
        t = e["topics"]
        check(
            len(t) == 3
            and t[0] == TRANSFER
            and t[2] == destination
            and e["address"].lower() == token
            and e["removed"] is False,
            "wrong token or recipient",
        )
        sender = words(t[1], 1)[0]
        amount = words(e["data"], 1)[0]
        tx = e["transactionHash"]
        epoch, pos, log_index = [
            int(e[k], 16) for k in ("blockNumber", "transactionIndex", "logIndex")
        ]
        check(
            0 < sender < 2**160
            and amount > 0
            and START <= epoch <= tip
            and (tx, log_index) not in seen
            and log_index >= 0,
            "invalid or repeated deposit",
        )
        seen.add((tx, log_index))
        b = block(c, epoch)
        r = c.get("eth_getTransactionReceipt", tx)
        check(
            int(r["status"], 16) == 1
            and b["hash"] == e["blockHash"]
            and 0 <= pos < len(b["transactions"])
            and b["transactions"][pos] == tx
            and r["logs"].count(e) == 1
            and all(
                r[k] == e[k]
                for k in ("transactionHash", "transactionIndex", "blockNumber", "blockHash")
            ),
            "deposit receipt or block mismatch",
        )
        transfers.append(
            dict(
                epoch=epoch,
                tx=tx,
                block_hash=b["hash"],
                log_index=log_index,
                utc=datetime.fromtimestamp(int(b["timestamp"], 16), timezone.utc).isoformat(),
                sender=f"0x{sender:040x}",
                recipient=to,
                units=str(amount),
            )
        )
    transfers.sort(key=lambda x: (x["epoch"], x["log_index"]))
    check(
        len(transfers) == 2 and all(int(t["units"]) == 15 * 10**18 for t in transfers),
        "incomplete observed transfer set",
    )
    check(
        sum(int(t["units"]) for t in transfers) == total
        and sum(int(t["units"]) for t in transfers if t["epoch"] <= h) == final,
        "deposits and balances disagree",
    )
    state = freshness(h, int(now.timestamp()))
    complete = h >= transfers[-1]["epoch"]
    gate = (
        "INCONCLUSIVE"
        if state != "CURRENT" or not complete
        else ("PASS" if funds["ready"] else "FAIL")
    )
    return dict(
        transfers=transfers,
        funds=funds,
        observation=dict(
            utc=d["observed"],
            source=d["source"],
            latest=tip,
            finalized=h,
            latest_units=str(total),
            finalized_units=str(final),
            freshness=state,
            funding_gate=gate,
        ),
    )


def replay(out=None):
    results = [verify(json.loads(p.read_bytes())) for p in sorted(HOME.glob("*.json"))]
    results.sort(key=lambda r: r["observation"]["utc"])
    check(
        len(results) >= 4 and {r["observation"]["source"] for r in results} == set(SOURCES),
        "missing captures",
    )
    check(all(r["transfers"] == results[0]["transfers"] for r in results), "conflicting transfers")
    ready = [r for r in results if r["observation"]["funding_gate"] == "PASS"]
    check(
        {r["observation"]["source"] for r in ready} == set(SOURCES)
        and all(r["funds"] == ready[0]["funds"] for r in ready),
        "no matching finalized balance covering both transfers",
    )
    chosen = max(ready, key=lambda r: r["observation"]["finalized"])
    data = dict(
        funding_gate="PASS",
        owned_recovery="INCONCLUSIVE",
        observations=[r["observation"] for r in results],
        transfers=chosen["transfers"],
        selected=chosen["observation"],
        funds=chosen["funds"],
    )
    if out:
        out.mkdir()
        write_csv(out / "transfers.csv", data["transfers"])
        write_csv(out / "observations.csv", data["observations"])
        write_csv(out / "balances.csv", data["funds"]["balances"])
        (out / "report.json").write_bytes((json.dumps(data, indent=2) + "\n").encode())
    return data


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
