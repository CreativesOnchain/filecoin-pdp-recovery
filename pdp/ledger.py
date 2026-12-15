"""Account for every base unit of the lab's test USDFC deposit. No mainnet or live signing."""

from pdp.audit import accepted
from pdp.chain import check_network, SETTLE, word, words
from pdp.lifecycle import txcheck, Y, NET, only
from pdp.reports import table
from pdp.rpc import check, Reads

ONE = "0x70358589bc618854360f545817cd39ae53b440c5c6ef7bb83db1c86f3496f723"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


def charges(c, start, stop, rails):
    check_network(c, NET, stop)
    out = []
    for sig in (ONE, SETTLE):
        queries = [
            (
                "eth_getLogs",
                [
                    dict(
                        address=Y,
                        fromBlock=hex(n),
                        toBlock=hex(min(n + 299, stop)),
                        topics=[sig, [word(i) for i in rails]],
                    )
                ],
            )
            for n in range(start, stop + 1, 300)
        ]
        for batch, (_, [q]) in zip(c.many(queries), queries):
            for e in batch:
                i = words(e["topics"][1], 1)[0]
                tx = e["transactionHash"]
                epoch, _, r = txcheck(c, tx, cutoff=stop)
                check(
                    e["address"] == Y
                    and i in rails
                    and e["topics"] == [sig, word(i)]
                    and int(q["fromBlock"], 16) <= epoch <= int(q["toBlock"], 16)
                    and r["logs"].count(e) == 1,
                    "wrong lab payment",
                )
                if sig == ONE:
                    net, commission, fee = words(e["data"], 3)
                    row = dict(
                        rail=i,
                        kind="one-time",
                        tx=tx,
                        epoch=epoch,
                        through=None,
                        log_index=int(e["logIndex"], 16),
                        gross=str(net + commission + fee),
                        net=str(net),
                        commission=str(commission),
                        network_fee=str(fee),
                    )
                else:
                    row = accepted(c, NET, e, 5)
                out.append(row)
    check(
        len(set((e["tx"], e["log_index"]) for e in out)) == len(out),
        "duplicate payment",
    )
    return sorted(out, key=lambda e: (e["epoch"], e["log_index"]))


def reconcile(saved, txs, original, closed, output):
    client = Reads(records=saved["rpc"])
    rails = [e["rail"] for e in closed]
    start = min(e["epoch"] for e in txs if e["operation"] == "create")
    rows = charges(client, start, saved["stop"], rails)
    check(
        saved["stop"] >= max(r["finalized"] for r in closed),
        "scan ends before finalization",
    )
    transfers = Reads(records=saved["transfers"])
    token = original["sets"][0]["rails"][0]["final"]["token"]
    payer = original["sets"][0]["initial"]["payer"]

    def amount(action, role, a, b):
        row = only(
            [
                e
                for e in txs
                if e["operation"] == action and e["role"] == role and e["success"]
            ]
        )
        r = transfers.get("eth_getTransactionReceipt", row["tx"])
        event = only(
            [
                e
                for e in r["logs"]
                if e["address"] == token
                and e["topics"] == [TRANSFER, word(int(a, 16)), word(int(b, 16))]
            ]
        )
        check(
            not event["removed"]
            and event["transactionHash"] == row["tx"]
            and event["blockHash"] == row["block_hash"],
            "wrong transfer",
        )
        return words(event["data"], 1)[0]

    deposit = amount("fund", None, payer, Y)
    client_return = amount("withdraw", "client", Y, payer)
    withdrawn = {}
    for role, s, r in zip(("target", "control"), original["sets"], closed):
        rail = s["initial"]["rail"]
        events = [e for e in rows if e["rail"] == rail]
        check(
            events[-1]["tx"] == r["settlement_tx"]
            and events[-1]["through"] == r["end"],
            "missing terminal settlement",
        )
        withdrawn[role] = amount("withdraw", role, Y, s["initial"]["payee"])
        check(
            withdrawn[role] == sum(int(e["net"]) for e in events),
            "unexplained provider withdrawal",
        )
    total = sum(int(e["gross"]) for e in rows)
    fee = sum(int(e["network_fee"]) for e in rows)
    commission = sum(int(e["commission"]) for e in rows)
    check(
        deposit == 5 * 10**18 == client_return + total
        and total == sum(withdrawn.values()) + fee + commission,
        "unexplained token movement",
    )
    table(
        output / "charges.csv",
        "epoch rail kind through gross net commission network_fee tx log_index",
        rows,
    )
    return dict(
        deposit=str(deposit),
        client_return=str(client_return),
        provider_returns={k: str(v) for k, v in withdrawn.items()},
        gross=str(total),
        network_fee=str(fee),
        commission=str(commission),
        unexplained="0",
    )
