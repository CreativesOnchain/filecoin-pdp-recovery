"""Read the contract at both sides of the reported scheduler boundary for 851."""

import json
from pathlib import Path
from pdp.rpc import Reads, call, check
from pdp.chain import NETWORKS, read, view, word, words, check_network

from pdp.history import GLIF


def examine(c):
    h = 6614498
    check_network(c, 314, h)
    pdp, fwss = NETWORKS[314][:2]
    size, window, _, _ = read(c, 314, h, "config")
    activation = read(c, 314, h, "activation", 851)[0]
    heights = [6611647, 6611674, 6611675]
    starts = [
        words(x, 1)[0]
        for x in c.many([call(fwss, "0x11d41294" + word(851)[2:], b) for b in heights])
    ]
    left = (6565538 - activation - 1) // size
    right = (h - activation - 1) // size
    bits = [
        words(x, 1)[0]
        for x in c.many([view(314, h, "proven", 851, i) for i in range(left, right + 1)])
    ]
    check(all(x in (0, 1) for x in bits), "bad FWSS bit")
    b = 6611696
    before, challenge = [
        words(x, 1)[0]
        for x in c.many([call(pdp, "0x6ba4608f" + word(851)[2:], k) for k in (b - 1, b)])
    ]
    check(challenge == starts[-1] and before != challenge, "unexpected challenge transition")
    return dict(
        activation=activation,
        length=size,
        window=window,
        window_start=dict(zip(heights, starts)),
        first_period=left,
        final_period=right,
        bits=bits,
        interior_faults=bits[1:-1].count(0),
        scheduled=b,
        challenge=challenge,
        previous_challenge=before,
    )


if __name__ == "__main__":
    import sys

    path = (Path(__file__).resolve().parents[1] / "evidence" / "captures") / "case851.json"
    if len(sys.argv) == 3 and sys.argv[1] == "--collect":
        c = Reads(GLIF)
        result = examine(c)
        with open(sys.argv[2], "x", encoding="utf8") as f:
            json.dump(c.export(), f, indent=1)
    else:
        result = examine(Reads(records=json.loads(path.read_bytes())))
    print(json.dumps(result, indent=2))
