"""Read Calibration settings only. No provider interaction."""

import json
from pathlib import Path
from pdp.chain import NETWORKS, check_network, read, words, header
from pdp.rpc import Reads, check, call

URL = "https://api.calibration.node.glif.io/rpc/v1"
NET = 314159
GENESIS = 1667326380
SOURCES = {"glif": URL, "chainlove": "https://calibration.filecoin.chain.love/rpc/v1"}


def freshness(height, observed_unix, floor=0):
    """Live operations policy. One 20-epoch challenge window is the maximum data age."""
    age = observed_unix - (GENESIS + 30 * height)
    if height < floor:
        return "FINALIZED_HEIGHT_REGRESSION"
    if age < 0:
        return "FUTURE_BLOCK"
    if age > 600:
        return "STALE_FINALIZED_HEAD"
    return "CURRENT"


def settings(c, h):
    check_network(c, NET, h)
    block = c.many([header(h)])[0]
    check(int(block["number"], 16) == h, "unexpected block")
    p, f, _, r = NETWORKS[NET]
    period, window, n, _ = read(c, NET, h, "config")
    fee, deposit, prices = c.many(
        [call(r, "0x64b4f751", h), call(p, "0x56cba7ea", h), call(f, "0xb7029144", h)]
    )
    price = words(prices, 16)
    return dict(
        chain=NET,
        height=h,
        block_hash=block["hash"],
        timestamp=int(block["timestamp"], 16),
        period=period,
        window=window,
        challenges=n,
        challenge_finality=read(c, NET, h, "finality")[0],
        registration_attoFIL=words(fee, 1)[0],
        cleanup_attoFIL=words(deposit, 1)[0],
        token=f"0x{price[0]:040x}",
        monthly_base=price[2],
        create=price[5],
        add_one=price[6] + price[7],
        reserve=price[10],
        lockup_epochs=price[12],
    )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect", type=Path)
    p.add_argument("--height", type=int)
    args = p.parse_args()
    if args.collect:
        c = Reads(URL)
        h = args.height or int(c.get("eth_getBlockByNumber", "finalized", False)["number"], 16)
        values = settings(c, h)
        with args.collect.open("x", encoding="utf8") as f:
            json.dump({"height": h, "rpc": c.export()}, f, indent=1)
    else:
        d = json.loads(
            (Path(__file__).resolve().parents[1] / "evidence" / "captures").joinpath("calibration.json").read_bytes()
        )
        values = settings(Reads(records=d["rpc"]), d["height"])
    print(json.dumps(values, indent=2))
