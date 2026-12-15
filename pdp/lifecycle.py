"""Replay selected public Calibration lifecycle examples. No signature generation or provider calls."""

import argparse
import json
from pathlib import Path
from pdp.rpc import check, Reads, call
from pdp.chain import word, read, words, logs, PROOF, SETTLE, NETWORKS, check_network
from pdp.calibration import NET, URL
from pdp.audit import accepted, block
from pdp.balances import LAB

P, F, Y, _ = NETWORKS[NET]
FINISH = "0x10c867634d8e51bbfd5ddd2e06b4f4a97a91274488ee3afbe1e146aa79e85293"
END = "0x341cedeea2157541f32a2c3ba561c2a096f12997813844db9818532104a41aa9"
FINAL = "0xeba1d176034891f68b755fb52cf844fe98a96ca13b50147fbe0e93f6cdecd9e2"
DROP = "0x14eeeef7679fcb051c6572811f61c07bedccd0f1cfc1f9b79b23e47c5c52aeb7"
LOCK = "0xcceff3285f15292e6ad0acd5900af1575f7e0debe13855d76901c33981978f79"
CREATE = "0xc90cb3863281dc6e2e16e74064ed2e0ab91144ccfe5c3492b8c33f58fe90d0db"
CASES = [
    (
        62469,
        4326815,
        4326832,
        4326849,
        "0x1087de63aeb8f683d335d7a6970159283e5be202f0f7b93d34b8b92f0866c59a",
    ),
    (
        12237,
        4327950,
        4328043,
        4328064,
        "0x5b1f7d3a036da1b1fe753a09c3a48b11ff5c12887d6917e77c161a718756f99f",
    ),
    (62531, 4328175, None, None, None),
]
H = 4329688


def only(seq):
    check(len(seq) == 1, "expected one matching event")
    return seq[0]


def txcheck(c, tx, to=None, *, cutoff=H):
    receipt = c.get("eth_getTransactionReceipt", tx)
    n = int(receipt["blockNumber"], 16)
    j = int(receipt["transactionIndex"], 16)
    b = block(c, n)
    check(
        0 <= j < len(b["transactions"])
        and b["transactions"][j] == tx == receipt["transactionHash"]
        and receipt["blockHash"] == b["hash"]
        and int(receipt["status"], 16) == 1
        and n <= cutoff,
        "unverified transaction",
    )
    for e in receipt["logs"]:
        check(
            not e["removed"]
            and all(
                e[k] == receipt[k]
                for k in (
                    "blockNumber",
                    "blockHash",
                    "transactionHash",
                    "transactionIndex",
                )
            ),
            "receipt log coordinates",
        )
    if to:
        t = c.get("eth_getTransactionByHash", tx)
        check(
            t["hash"] == tx
            and t["to"] == to == receipt["to"]
            and t["from"] == receipt["from"]
            and t["blockHash"] == b["hash"]
            and int(t["blockNumber"], 16) == n,
            "unverified call",
        )
        return n, t["input"], receipt
    return n, None, receipt


def find(c, addr, sig, k, at, idx=1, *, cutoff=H):
    q = dict(
        address=addr,
        fromBlock=hex(at),
        toBlock=hex(at),
        topics=[sig] + [None] * (idx - 1) + [word(k)],
    )
    event_log = only(c.get("eth_getLogs", q))
    n, _, receipt = txcheck(c, event_log["transactionHash"], cutoff=cutoff)
    check(
        n == at
        and receipt["logs"].count(event_log) == 1
        and event_log["topics"][0] == sig
        and event_log["topics"][idx] == word(k)
        and event_log["address"] == addr,
        "wrong contract, event or block",
    )
    return event_log


def inside(receipt, k, sig):
    return only(
        [
            event_log
            for event_log in receipt["logs"]
            if event_log["address"] == Y and event_log["topics"][:2] == [sig, word(k)]
        ]
    )


def lifecycle(c, i, t, s, d, cleanup, *, cutoff=H, proof_lookback=239):
    check(0 < proof_lookback <= 720, "invalid prior proof range")
    before = read(c, NET, t - 1, "dataset", i)
    rail = before[0]
    provider = before[9]
    v = read(c, NET, t - 1, "rail", rail)
    check(
        before[12] == i
        and before[1:3] == [0, 0]
        and not before[8]
        and v[6] == 86400
        and not v[9],
        "unexpected baseline",
    )
    service = find(c, F, FINISH, i, t, 2, cutoff=cutoff)
    check(words(service["data"], 3) == [rail, 0, 0], "unexpected rail")
    _, data, rec = txcheck(c, service["transactionHash"], F, cutoff=cutoff)
    end = words(inside(rec, rail, END)["data"], 1)[0]
    check(
        end == read(c, NET, t, "dataset", i)[8] and int(data[10:74], 16) == i,
        "end mismatch",
    )
    consent = data[:10] == "0xd0e3c954" and int(data[138:202], 16) > 0
    if consent:
        check(
            words(inside(rec, rail, LOCK)["data"], 4)[:2] == [86400, 0] and t == end,
            "lockup was not cleared",
        )
    else:
        check(
            data[:10] == "0xb997a71e" and end == t + 86400, "unexpected unassisted call"
        )

    def approval(h):
        return words(c.many([call(F, "0xb6133b7a" + word(provider)[2:], h)])[0], 1)[0]

    result = dict(
        dataset=i,
        provider=provider,
        rail=rail,
        approved_before_end_request=approval(t - 1),
        request=t,
        request_tx=service["transactionHash"],
        method=data[:10],
        consent=consent,
        end=end,
        lockup_remaining=end - t,
        creation=None,
        creation_tx=None,
        approved_at_creation=None,
        proof=None,
        proof_tx=None,
        finalized=None,
        settlement_tx=None,
        settled_through=None,
        net_base_units=None,
        deleted=None,
        delete_tx=None,
        cleaned=None,
        cleanup_tx=None,
        elapsed_seconds=None,
        status="OPEN",
    )
    if i == 62469:
        created = find(c, F, CREATE, i, 4326811)
        check(
            int(created["topics"][2], 16) == provider
            and words(created["data"])[0] == rail,
            "wrong created provider",
        )
        result.update(
            creation=4326811,
            creation_tx=created["transactionHash"],
            approved_at_creation=approval(4326811),
        )
    else:
        # Proof submissions can occur in the termination block itself. Use the last
        # strictly earlier proof so the prior state supports it independently.
        candidates = logs(c, NET, t - proof_lookback, t, PROOF, [i])
        p = max(
            (e for e in candidates if int(e["blockNumber"], 16) < t),
            key=lambda e: int(e["blockNumber"], 16),
            default=None,
        )
        check(p is not None, "missing prior accepted proof in the selected interval")
        event = accepted(c, NET, p, 5)
        a = read(c, NET, t - 1, "activation", i)[0]
        j = (event["epoch"] - a - 1) // 240
        check(
            j >= 0
            and read(c, NET, t - 1, "proven", i, j) == [1]
            and event["epoch"] >= a + 240 * (j + 1) - 20,
            "missing proof",
        )
        result.update(proof=event["epoch"], proof_tx=event["tx"])
    if not cleanup:
        check(
            end > cutoff
            and read(c, NET, cutoff, "live", i) == [1]
            and read(c, NET, cutoff, "rail", rail)[9] == end,
            "missing outstanding rail",
        )
        return result
    fin = find(c, Y, FINAL, rail, s, cutoff=cutoff)
    receipt = c.get("eth_getTransactionReceipt", fin["transactionHash"])
    payment = accepted(c, NET, inside(receipt, rail, SETTLE), 5)
    check(payment["through"] == end and payment["rail"] == rail, "settlement gap")
    drop = find(c, P, DROP, i, d, cutoff=cutoff)
    n, calldata, _ = txcheck(c, cleanup, P, cutoff=cutoff)
    check(
        end <= s <= d <= n <= cutoff
        and calldata.startswith("0xb24b2241" + word(i)[2:])
        and int(calldata[74:138], 16) > 0,
        "wrong cleanup order or calldata",
    )

    def pieces(h):
        return c.many([call(P, "0x1c5ae80f" + word(i)[2:], h)])[0]

    check(
        read(c, NET, d, "live", i) == [0]
        and words(pieces(n - 1), 1)[0] > 0
        and pieces(n) == {"code": 3, "data": "0x9a83803e"},
        "cleanup unverified",
    )
    result.update(
        finalized=s,
        settlement_tx=payment["tx"],
        settled_through=payment["through"],
        net_base_units=payment["net"],
        deleted=d,
        delete_tx=drop["transactionHash"],
        cleaned=n,
        cleanup_tx=cleanup,
        elapsed_seconds=int(block(c, n)["timestamp"], 16)
        - int(block(c, t)["timestamp"], 16),
        status="CLEANED",
    )
    return result


def replay(c=None):
    if c is None:
        c = Reads(records=json.loads((LAB / "lifecycle.json").read_bytes()))
    check_network(c, NET, H)
    check(read(c, NET, H, "config")[:3] == [240, 20, 5], "unexpected epoch parameters")
    return [lifecycle(c, *case) for case in CASES]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect", type=Path)
    args = p.parse_args()
    client = Reads(URL) if args.collect else None
    if args.collect:
        dest = args.collect
        part = dest.with_suffix(".part")
        if part.exists():
            client = Reads(URL, json.loads(part.read_bytes()))
        try:
            rows = replay(client)
        except Exception:
            part.write_text(json.dumps(client.export()), encoding="utf8")
            raise
        with dest.open("x", encoding="utf8") as f:
            json.dump(client.export(), f, indent=1)
    else:
        rows = replay()
    print(json.dumps(rows, indent=2))
