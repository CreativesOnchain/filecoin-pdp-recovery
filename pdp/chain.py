"""Pinned FWSS 1.7, PDPVerifier 3.6, Filecoin Pay V1 and registry read surface."""

import re
from pdp.rpc import call, check

# Order: verifier, FWSS proxy, Filecoin Pay, service provider registry.
NETWORKS = {
    314: (
        "0xbadd0b92c1c71d02e7d520f64c0876538fa2557f",
        "0x8408502033c418e1bbc97ce9ac48e5528f371a9f",
        "0x23b1e018f08bb982348b15a86ee926eebf7f4daa",
        "0xf55ddbf63f1b55c3f1d4fa7e339a68ab7b64a5eb",
    ),
    314159: (
        "0x85e366cf9dd2c0ae37e963d9556f5f4718d6417c",
        "0x02925630df557f957f70e112ba06e50965417ca0",
        "0x09a0fdc2723fad1a7b8e3e00ee5df73841df55a0",
        "0x839e5c9988e4e9977d40708d0094103c0839ac9d",
    ),
}
PROOF = "0x1acf7df9f0c1b0208c23be6178950c0273f89b766805a2c0bd1e53d25c700e50"
MOVE = "0xf6b507eb98b8a2f3a3e5cfce700916663d769f4afc8aca899b0820a2727a1930"
SETTLE = "0x14e2efd598f2db6bfe762fcf9a830ffdfcba170d263d4a4956f36176ba82d3f3"
ABI = {
    "live": (0, "ca759f27", 1),
    "leaves": (0, "a531998c", 1),
    "listener": (0, "2b3129bb", 1),
    "cid": (0, "25bbbedf", None),
    "pieceLeaves": (0, "0cd7b880", 1),
    "finality": (0, "f83758fe", 1),
    "dataset": (1, "bdaac056", 13),
    "mapping": (1, "2ad6e6b5", 1),
    "config": (1, "ea0f9354", 4),
    "activation": (1, "725e3216", 1),
    "proven": (1, "698762cb", 1),
    "rail": (2, "22e440b3", 12),
    "provider": (3, "5c42d079", None),
}


def word(i):
    check(type(i) is int and 0 <= i < 2**256, "invalid uint256")
    return f"0x{i:064x}"


def words(blob, count=None):
    check(
        isinstance(blob, str)
        and re.fullmatch(r"0x(?:[A-Fa-f0-9]{64})+", blob)
        and (count is None or len(blob) == 2 + 64 * count),
        "unexpected ABI result",
    )
    return [int(blob[i : i + 64], 16) for i in range(2, len(blob), 64)]


def view(net, h, name, *ids):
    index, selector, _ = ABI[name]
    return call(NETWORKS[net][index], "0x" + selector + "".join(word(i)[2:] for i in ids), h)


def read(client, net, h, name, *ids):
    return words(client.many([view(net, h, name, *ids)])[0], ABI[name][2])


def header(h):
    return "eth_getBlockByNumber", [hex(h), False]


def check_network(c, net, stop):
    check(int(c.get("eth_chainId"), 16) == net, "wrong chain")
    final = c.get("eth_getBlockByNumber", "finalized", False)
    check(
        int(final["number"], 16) >= stop and words(final["hash"], 1)[0] > 0,
        "observation beyond finalized chain",
    )


def logs(c, net, lo, hi, topic, ids):
    # Range is inclusive. Never infer absence by looking only at the last query.
    addr = NETWORKS[net][(PROOF, MOVE, SETTLE).index(topic)]
    keys = [word(i) for i in sorted(set(ids))]
    qs = [
        (
            "eth_getLogs",
            [
                dict(
                    address=addr,
                    fromBlock=hex(h),
                    toBlock=hex(min(h + 359, hi)),
                    topics=[topic, keys],
                )
            ],
        )
        for h in range(lo, hi + 1, 360)
    ]
    result = []
    for (_, (q,)), batch in zip(qs, c.many(qs)):
        check(isinstance(batch, list) and len(batch) < 1000, "truncated or invalid logs")
        for e in batch:
            check(
                e["address"].lower() == addr
                and e["topics"][0] == topic
                and e["topics"][1] in keys
                and int(q["fromBlock"], 16) <= int(e["blockNumber"], 16) <= int(q["toBlock"], 16),
                "log outside query",
            )
            result.append(e)
    return result


def prefetch(c, net, start, stop, ids):
    """Gather exact reads needed for both independent replay and experiment analysis."""
    check_network(c, net, stop)
    for h in [start, stop]:
        c.many(
            [header(h), view(net, h, "config"), view(net, h, "finality")]
            + [
                view(net, h, k, i)
                for i in ids
                for k in ("dataset", "activation", "leaves", "live", "listener")
            ]
        )
        ds = [read(c, net, h, "dataset", i) for i in ids]
        c.many(
            [
                view(net, h, k, v)
                for r in ds
                for k, v in (("provider", r[9]), ("mapping", r[0]), ("rail", r[0]))
            ]
        )
    length = read(c, net, stop, "config")[0]
    check(length > 0, "zero period")
    bits = []
    for i in ids:
        a = read(c, net, stop, "activation", i)[0]
        check(0 < a < start, "need a pre-incident active data set")
        bits += [
            view(net, stop, "proven", i, j)
            for j in range((start - a - 1) // length, (stop - a - 1) // length + 1)
        ]
    c.many(bits)
    moves = logs(c, net, start + 1, stop, MOVE, ids)
    rails = {read(c, net, start, "dataset", i)[0] for i in ids}
    rails.update(words(log["data"], 4)[1] for log in moves)
    c.many([view(net, stop, k, r) for r in sorted(rails) for k in ("rail", "mapping")])
    events = (
        moves + logs(c, net, start, stop, PROOF, ids) + logs(c, net, start, stop, SETTLE, rails)
    )
    c.many([("eth_getTransactionReceipt", [e["transactionHash"]]) for e in events])
    c.many([header(int(e["blockNumber"], 16)) for e in events])
    return events
