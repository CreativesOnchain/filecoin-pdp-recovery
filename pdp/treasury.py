"""Check the public Calibration setup transactions and record the funding gate. Read-only."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from pdp.balances import audit_funds, LAB
from pdp.calibration import NET, SOURCES, freshness
from pdp.cloud_guard import quota
from pdp.cohort import write_csv
from pdp.rpc import Reads, check


HOME = Path(__file__).resolve().parents[1] / "evidence" / "setup"
FAUCET = "0x1ab747560defa40d27627aa507c6bd3680c28c6b"
TX = {
    "client": "0xb6e8d97072cd815e5a4e2e539dbe902a1efcd4526d77f36f6e9f34273232e62e",
    "target": "0x321f525559a21c9bad8225366fb974294e30d61abcb3bb7fc7e626aacb57a6c3",
    "control": "0x82f0d966259cff9660c05ea3b10a0a0611fc06ea4c067b7bc29a2c0972966fb1",
}


def audit(c):
    addresses = json.loads((LAB / "addresses.json").read_bytes())
    funds = audit_funds(c, addresses)
    height = funds["settings"]["height"]
    queries = [
        (m, [t])
        for t in TX.values()
        for m in ("eth_getTransactionByHash", "eth_getTransactionReceipt")
    ]
    results = c.many(queries)
    rows = []
    for i, (role, tx_hash) in enumerate(TX.items()):
        tx, receipt = results[2 * i : 2 * i + 2]
        sender = FAUCET if role == "client" else addresses["client"]["address"].lower()
        recipient = addresses[role]["address"].lower()
        value = 5000 if role == "client" else 12
        h = int(tx["blockNumber"], 16)
        check(0 < h <= height, "funding transaction beyond finalized state")
        block = c.get("eth_getBlockByNumber", hex(h), False)
        index = int(tx["transactionIndex"], 16)
        check(
            tx["hash"] == receipt["transactionHash"] == tx_hash
            and tx["blockNumber"] == receipt["blockNumber"] == block["number"] == hex(h)
            and tx["blockHash"] == receipt["blockHash"] == block["hash"]
            and tx["transactionIndex"] == receipt["transactionIndex"]
            and 0 <= index < len(block["transactions"])
            and block["transactions"][index] == tx_hash
            and int(tx["chainId"], 16) == NET
            and int(receipt["status"], 16) == 1,
            "unconfirmed funding receipt",
        )
        check(
            tx["from"].lower() == receipt["from"].lower() == sender
            and tx["to"].lower() == receipt["to"].lower() == recipient
            and int(tx["value"], 16) == value * 10**18
            and tx["input"] == "0x",
            "wrong funding transfer",
        )
        rows.append(
            dict(
                role=role,
                block=h,
                block_hash=block["hash"],
                timestamp_utc=datetime.fromtimestamp(
                    int(block["timestamp"], 16), timezone.utc
                ).isoformat(),
                tx_hash=tx_hash,
                sender=sender,
                recipient=recipient,
                tfil=value,
                gas_used=int(receipt["gasUsed"], 16),
            )
        )
    check(rows[0]["block"] < rows[1]["block"] < rows[2]["block"], "unexpected order")
    return dict(transfers=rows, **funds)


def compare(result):
    """Replay a regression and two near-simultaneous public observations. No voting."""
    floor = result["settings"]["height"]
    anchor = result["settings"]["block_hash"]
    older = json.loads((HOME / "regressed.json").read_bytes())
    old = audit_funds(
        Reads(records=older["rpc"]), json.loads((LAB / "addresses.json").read_bytes())
    )
    prior = datetime.fromisoformat(older["observed"])
    check(
        prior > datetime.fromisoformat(result["observed_utc"])
        and freshness(old["settings"]["height"], int(prior.timestamp()), floor)
        == "FINALIZED_HEIGHT_REGRESSION",
        "regression absent",
    )
    result["regressed_observation"] = dict(observed=older["observed"], status="INCONCLUSIVE", **old)
    rows = []
    for source, url in SOURCES.items():
        data = json.loads((HOME / f"quorum1-{source}.json").read_bytes())
        c = Reads(records=data["rpc"])
        observed = datetime.fromisoformat(data["observed"])
        check(data["url"] == url and int(c.get("eth_chainId"), 16) == NET, "source mismatch")
        check(prior < datetime.fromisoformat(data["start"]) <= observed, "bad clock ordering")
        top, final, known = [
            c.get("eth_getBlockByNumber", tag, False) for tag in ("latest", "finalized", hex(floor))
        ]
        h, f = int(top["number"], 16), int(final["number"], 16)
        check(
            known["hash"] == anchor == data["anchor"] and int(known["number"], 16) == floor,
            "funding block changed",
        )
        check(h == data["latest"] and f == data["finalized"] and f <= h, "inconsistent heads")
        state = freshness(f, int(observed.timestamp()), floor)
        rows.append(
            dict(
                source=source,
                observed=data["observed"],
                latest=h,
                latest_hash=top["hash"],
                finalized=f,
                lag_epochs=h - f,
                freshness=state,
                anchor_hash=anchor,
            )
        )
        if source == "chainlove":
            other = audit(c)
            check(
                state == "CURRENT"
                and other["transfers"] == result["transfers"]
                and other["balances"] == result["balances"],
                "second endpoint disagrees",
            )
    check(
        rows[0]["latest_hash"] == rows[1]["latest_hash"] and rows[0]["latest"] == rows[1]["latest"],
        "different latest blocks",
    )
    result["endpoint_comparison"] = rows
    result["finalized_difference_epochs"] = abs(rows[0]["finalized"] - rows[1]["finalized"])
    last = json.loads((HOME / "recheck.json").read_bytes())
    final_state = audit_funds(
        Reads(records=last["rpc"]), json.loads((LAB / "addresses.json").read_bytes())
    )
    last_height = final_state["settings"]["height"]
    seen = datetime.fromisoformat(last["observed"])
    check(
        last["source"] == "chainlove"
        and last["min_height"] == rows[1]["finalized"]
        and seen > datetime.fromisoformat(rows[1]["observed"])
        and last["freshness"]
        == freshness(last_height, int(seen.timestamp()), last["min_height"])
        == "CURRENT"
        and final_state["balances"] == result["balances"]
        and last_height == rows[1]["latest"]
        and final_state["settings"]["block_hash"] == rows[1]["latest_hash"],
        "unconfirmed balance recheck",
    )
    result["recheck"] = dict(observed_utc=last["observed"], **final_state)
    result["unavailable_endpoint"] = json.loads((HOME / "quorum1-drpc.json").read_bytes())


def replay(out=None):
    cloud = json.loads((HOME / "console.json").read_bytes())
    early = json.loads((HOME / "pre-funding.json").read_bytes())
    before = audit_funds(
        Reads(records=early["rpc"]), json.loads((LAB / "addresses.json").read_bytes())
    )
    data = json.loads((HOME / "receipts.json").read_bytes())
    result = audit(Reads(records=data["rpc"]))
    check(
        datetime.fromisoformat(early["observed"]) < datetime.fromisoformat(data["observed"])
        and before["settings"]["height"] < result["transfers"][0]["block"]
        and all(r["tfil_atto"] == r["test_usdfc_base"] == "0" for r in before["balances"]),
        "unexpected initial funding state",
    )
    result["pre_funding"] = dict(observed_utc=early["observed"], **before)
    result["observed_utc"] = data["observed"]
    compare(result)
    result["available_quota_operator_record"] = quota(cloud["region"], cloud["global"])
    result["funding_gate"] = "PASS" if result["ready"] else "FAIL"
    result["owned_recovery"] = "INCONCLUSIVE"
    if out:
        out.mkdir()
        write_csv(out / "transfers.csv", result["transfers"])
        write_csv(out / "endpoints.csv", result["endpoint_comparison"])
        write_csv(out / "balances.csv", result["balances"])
        write_csv(out / "attempts.csv", cloud["checks"])
        (out / "report.json").write_bytes((json.dumps(result, indent=2) + "\n").encode())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, help="write a new public RPC capture")
    parser.add_argument("--source", choices=SOURCES, default="glif")
    args = parser.parse_args()
    if args.collect:
        client = Reads(SOURCES[args.source])
        try:
            result = audit(client)
        except (ValueError, KeyError, TypeError, IndexError, OSError) as e:
            with args.collect.open("x", encoding="utf8", newline="\n") as f:
                json.dump(
                    dict(
                        observed=datetime.now(timezone.utc).isoformat(),
                        source=args.source,
                        error=type(e).__name__,
                        rpc=client.export(),
                    ),
                    f,
                    indent=1,
                )
            print("INCONCLUSIVE", str(e))
            raise SystemExit(2)
        stamp = datetime.now(timezone.utc).isoformat()
        state = freshness(
            result["settings"]["height"], int(datetime.fromisoformat(stamp).timestamp())
        )
        with args.collect.open("x", encoding="utf8", newline="\n") as f:
            json.dump(
                dict(observed=stamp, source=args.source, freshness=state, rpc=client.export()),
                f,
                indent=1,
            )
        if state != "CURRENT":
            print("INCONCLUSIVE", state)
            raise SystemExit(2)
    else:
        result = replay()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["ready"] else 1)
