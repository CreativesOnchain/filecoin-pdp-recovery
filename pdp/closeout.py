"""Replay the owned Calibration exit receipts and summarize the recorded GCE inventory."""

from datetime import datetime
import json
from pathlib import Path

from pdp.calibration import GENESIS, NET
from pdp.chain import check_network
from pdp.cloud_guard import ROLES, HOURLY
from pdp.host_evidence import load_rows
from pdp.lifecycle import lifecycle, F, CREATE, find, call, word, words
from pdp.ledger import reconcile
from pdp.reports import table
from pdp.rpc import check, Reads


def load(path):
    return json.loads(Path(path).read_bytes())


def enrollment(c, original):
    """Was the provider approved by FWSS in the creation block?"""
    h = int(c.get("eth_getBlockByNumber", "finalized", False)["number"], 16)
    check_network(c, NET, original["stop"])
    out = []
    for s, role in zip(original["sets"], ROLES):
        row = s["initial"]
        tx = original["pair"][role]["creation"]
        n = int(c.get("eth_getTransactionReceipt", tx)["blockNumber"], 16)
        e = find(c, F, CREATE, s["dataset"], n, cutoff=h)
        check(
            e["transactionHash"] == tx
            and int(e["topics"][2], 16) == row["provider"]
            and words(e["data"])[0] == row["rail"],
            "wrong creation mapping",
        )
        flag = words(
            c.many([call(F, "0xb6133b7a" + word(row["provider"])[2:], n)])[0], 1
        )[0]
        check(flag in (0, 1), "invalid approval")
        out.append(
            dict(
                role=role,
                dataset=s["dataset"],
                provider=row["provider"],
                rail=row["rail"],
                creation=n,
                creation_tx=tx,
                approved_at_creation=flag,
            )
        )
    return out


def chain_exit(saved, original):
    c = Reads(records=saved["rpc"])
    h = saved["head"]
    check_network(c, NET, h)
    check(
        int(c.get("eth_getBlockByNumber", "finalized", False)["number"], 16) == h,
        "wrong final height",
    )
    check(len(saved["rows"]) == 2, "both receipts required")
    results = []
    for s, r in zip(original["sets"], saved["rows"]):
        i = s["dataset"]
        check(
            r["dataset"] == i and r["request"] > original["stop"],
            "substituted dataset or early exit",
        )
        row = lifecycle(
            c,
            i,
            r["request"],
            r["finalized"],
            r["deleted"],
            r["cleanup_tx"],
            cutoff=h,
            proof_lookback=720,
        )
        check(
            row == r
            and row["status"] == "CLEANED"
            and row["consent"]
            and row["end"] == row["settled_through"] == row["request"]
            and row["provider"] == s["initial"]["provider"]
            and row["rail"] == s["initial"]["rail"],
            "incomplete or mismatched service closure",
        )
        results.append(row)
    return results


def receipts(saved, events, original, closed):
    c = Reads(records=saved["rpc"])
    h = int(c.get("eth_getBlockByNumber", "finalized", False)["number"], 16)
    check_network(c, NET, h)
    check(saved["head"] == h, "final height mismatch")
    expected = {
        tx: (e["operation"], e.get("role"))
        for e in events
        for tx in e.get("public_transactions", [])
    }
    for role, row in zip(ROLES, closed):
        expected[original["pair"][role]["creation"]] = ("create", role)
        expected[row["request_tx"]] = ("termination", role)
    check(len(expected) == len(saved["rows"]), "missing transaction")
    result = []
    for row in saved["rows"]:
        tx = row["tx"]
        check(
            expected.pop(tx) == (row["operation"], row["role"]),
            "unexpected transaction",
        )
        receipt = c.get("eth_getTransactionReceipt", tx)
        block = c.get("eth_getBlockByNumber", receipt["blockNumber"], False)
        height = int(receipt["blockNumber"], 16)
        index = int(receipt["transactionIndex"], 16)
        check(
            0 <= index < len(block["transactions"])
            and block["transactions"][index] == tx == receipt["transactionHash"]
            and int(block["number"], 16) == row["epoch"] == height <= h
            and int(block["timestamp"], 16) == GENESIS + 30 * height
            and receipt["blockHash"] == block["hash"]
            and row["finalized"] is True
            and row["success"] is (int(receipt["status"], 16) == 1),
            "transaction receipt mismatch",
        )
        result.append(dict(**row, unix=GENESIS + 30 * height, block_hash=block["hash"]))
    return sorted(result, key=lambda e: (e["epoch"], e["tx"]))


def cloud(events, owned):
    def when(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

    def find(name, role=None):
        matches = [
            a
            for a in events
            if a["action"] == name and (not role or a.get("role") == role)
        ]
        check(matches, "missing cloud record " + name)
        return matches[-1]

    start = find("fixed deadline")
    end = find("cloud inventory")
    span = when(end["utc"]) - when(start["start"])
    check(
        0 < span <= 86400
        and when(end["utc"]) <= when(start["limit"])
        and set(end["counts"])
        >= {
            "instances",
            "disks",
            "addresses",
            "snapshots",
            "images",
            "reservations",
            "routers",
            "instanceGroups",
            "forwardingRules",
        }
        and all(v == 0 for v in end["counts"].values()),
        "cloud lifetime or inventory",
    )
    access = find("cleanup access retired")
    check(
        access["queue_present"] is False
        and access["account_present"] is False
        and access["active_lab_roles"] == 0,
        "cleanup access left",
    )
    network = find("network cleanup verified")
    check(
        network["networks"] == network["subnets"] == network["firewalls"] == 0,
        "network remains",
    )
    find("temporary ssh files removed")
    readbacks = [e for e in events if e["action"] == "machine readback"]
    check(
        len(readbacks) >= 2
        and all(
            r["scheduling"]["instanceTerminationAction"] == "DELETE"
            and r["effective"]["terminationTimestamp"] == start["VM_delete"]
            and r["auto_delete"] == [True, True]
            for r in readbacks
        ),
        "machine deadlines or disks",
    )
    rows = []
    for role in ROLES:
        host = find(role + " guarded")["host"]
        insert, remove = find("insert " + host), find("delete " + host)
        check(
            all(e["status"] == "DONE" and not e["errors"] for e in (insert, remove)),
            "unsuccessful compute operation",
        )
        absent = find("verified instance and disks absent", role)
        check(
            when(absent["utc"]) <= when(access["utc"]),
            "cleanup permissions retired first",
        )
        a, z = when(insert["start"]), when(remove["end"])
        check(when(start["start"]) <= a < z <= when(end["utc"]), "invalid timing")
        samples = load_rows(owned / (role + "-guest.jsonl"))
        sample = samples[-1]
        check(
            sample["role"] == role
            and all(e["shaped"] for e in samples)
            and sample["tx"] == max(e["tx"] for e in samples)
            and a < when(sample["utc"]) <= z,
            "missing TX counter",
        )
        counter = find("last interface counter", role)
        check(
            counter["tx_bytes"] >= sample["tx"]
            and counter["shaped"] is True
            and when(sample["utc"]) <= when(counter["measured"]) <= z,
            "final counter mismatch",
        )
        hours = (z - a) / 3600
        tx = counter["tx_bytes"] / 2**30
        rows.append(
            dict(
                role=role,
                insert=insert["start"],
                delete=remove["end"],
                hours=round(hours, 5),
                base_usd=round(hours * HOURLY, 5),
                tx_sample=counter["measured"],
                tx_bytes=counter["tx_bytes"],
                egress_estimate_usd=round(tx * 0.23, 5),
                estimated_usd=round(hours * HOURLY + tx * 0.23, 5),
            )
        )
    hours = sum(r["hours"] for r in rows)
    return dict(
        measurement="Estimated USD before tax and credits. Interface traffic includes non-billable bytes. Last sample precedes deletion.",
        start=start["start"],
        verified=end["utc"],
        seconds_to_final_inventory=int(span),
        inventory=end["counts"],
        network_removed=True,
        temporary_access_removed=True,
        subtotal_usd=round(sum(r["estimated_usd"] for r in rows), 2),
        shaped_scenario_usd=round(hours * (HOURLY + 3600 * 100000 * 0.23 / 2**30), 2),
        hourly_usd=round(HOURLY, 9),
        rows=rows,
    )


def replay(owned, output, original):
    root = owned / "observations"
    closed = load(root / "cleaned.json")
    evidence = load(root / "approval-at-creation.json")
    created = enrollment(Reads(records=evidence["rpc"]), original)
    check(created == evidence["rows"], "approval mismatch")
    scan = next(
        x
        for x in (load(f) for f in sorted(root.glob("close-scan-*.json")))
        if x["rows"] == closed
    )
    check(chain_exit(scan, original) == closed, "closing scan mismatch")
    events = load_rows(owned / "events.jsonl")
    saved_txs = load(root / "txs-final.json")
    txs = receipts(saved_txs, events, original, closed)
    last = load(root / "retired-status.json")
    withdrawn = load(root / "exit-check-withdrawn.json")
    check(
        len(withdrawn["rows"]) == 2
        and all(
            e["role"] == role
            and int(e["railId"]) == r["rail"]
            and e["status"] == "RailInactiveOrSettled"
            and int(e["funds"]["funds"]) == 0
            for role, e, r in zip(ROLES, withdrawn["rows"], closed)
        ),
        "provider exit state",
    )
    check(
        last["chain"] == NET
        and all(last["providers"][r] is None for r in ROLES)
        and not last["rails"]["items"]
        and not last["approval"]["isApproved"]
        and all(
            int(last["approval"][k]) == 0
            for k in ("lockupUsage", "rateUsage", "lockupAllowance", "rateAllowance")
        )
        and all(
            int(last["balance"][k]) == 0
            for k in ("funds", "lockupRate", "lockupCurrent")
        ),
        "SDK exit state",
    )
    cost = cloud(events, owned)
    output.mkdir()
    table(
        output / "enrollment.csv",
        "role dataset provider rail creation creation_tx approved_at_creation",
        created,
    )
    tokens = reconcile(
        dict(**load(root / "all-charges.json"), transfers=saved_txs["rpc"]),
        txs,
        original,
        closed,
        output,
    )
    table(
        output / "transactions.csv",
        "operation role epoch unix tx block_hash success finalized",
        txs,
    )
    table(
        output / "lifecycle.csv",
        "dataset provider rail request request_tx consent end lockup_remaining proof proof_tx finalized settlement_tx settled_through net_base_units deleted delete_tx cleaned cleanup_tx elapsed_seconds status",
        closed,
    )
    table(
        output / "cost.csv",
        "role insert delete hours base_usd tx_sample tx_bytes egress_estimate_usd estimated_usd",
        cost["rows"],
    )
    (output / "report.json").write_bytes(
        (
            json.dumps(
                dict(
                    closed=closed,
                    enrollment=created,
                    transactions=txs,
                    cloud=cost,
                    sdk_snapshot=last,
                    token_ledger=tokens,
                ),
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode()
    )
    return cost
