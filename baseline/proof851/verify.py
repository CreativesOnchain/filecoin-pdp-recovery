"""Compare six Filecoin mainnet historical reads for PDP data set 851."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen


VERIFIER = "0xBADd0B92C1c71d02E7d520f64c0876538fa2557F"
DATA_SET = 851
CHAIN_ID = 314
GENESIS = 1598306400
EPOCH_SECONDS = 30
LAST = "getDataSetLastProvenEpoch"
LIVE = "dataSetLive"
NEXT = "getNextChallengeEpoch"
# Generated selectors from Curio's PDPVerifier.go. All inputs are uint256.
SELECTORS = {LAST: "04595c1a", LIVE: "ca759f27", NEXT: "6ba4608f"}
EXPECTED = [
    (6597247, LAST, 6565538),
    (6611647, LAST, 6565538),
    (6611647, LIVE, True),
    (6611696, NEXT, 6614494),
    (6614497, LAST, 6565538),
    (6614498, LAST, 6614498),
]


def rpc(url, request_id, method, params):
    query = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    req = Request(url, data=json.dumps(query).encode(), headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=30) as response:
        body = json.load(response)
    if body.get("error") or "result" not in body or body.get("id") != request_id:
        raise ValueError(f"{method} failed at request {request_id}. Check historical coverage.")
    return body["result"]


def read(url, request_id, height, method):
    calldata = "0x" + SELECTORS[method] + format(DATA_SET, "064x")
    result = rpc(url, request_id, "eth_call", [{"to": VERIFIER, "data": calldata}, hex(height)])
    if not isinstance(result, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", result):
        raise ValueError(f"Expected one ABI word for {method} at {height}")
    value = int(result, 16)
    if method == LIVE:
        if value not in (0, 1):
            raise ValueError("Invalid ABI boolean")
        return bool(value)
    return value


def timestamp(height):
    t = datetime.fromtimestamp(GENESIS + EPOCH_SECONDS * height, timezone.utc)
    return t.strftime("%Y-%m-%d %H:%M:%S UTC")


def verify(url=None):
    capture = json.loads(Path(__file__).with_name("blockscout.json").read_text(encoding="utf-8"))
    if (capture["chain_id"], capture["contract"], capture["data_set"]) != (CHAIN_ID, VERIFIER, DATA_SET):
        raise ValueError("Unexpected chain, verifier or data set")
    if len(capture["calls"]) != len(EXPECTED):
        raise ValueError("Wrong number of reads")
    if url and int(rpc(url, 0, "eth_chainId", []), 16) != CHAIN_ID:
        raise ValueError("Expected Filecoin mainnet, chain 314")
    for i, (expected_height, method, expected) in enumerate(EXPECTED, 1):
        row = capture["calls"][i - 1]
        if (row["block"], row["method"]) != (expected_height, method):
            raise ValueError(f"Unexpected call {i}")
        value = row["data"]["result"]
        if type(value) is not type(expected) or value != expected:
            raise ValueError(f"Saved value differs at request {i}")
        if url:
            live = read(url, i, expected_height, method)
            if type(live) is not type(expected) or live != expected:
                raise ValueError(f"Historical state differs for {method} at {expected_height}: {live!r}")
        print(f"{expected_height}   {timestamp(expected_height)}   {method}(851) = {value}")
    gap = capture["calls"][-1]["data"]["result"] - capture["calls"][-2]["data"]["result"]
    print(f"Last-proven field advanced by {gap:,} epochs ({gap * EPOCH_SECONDS / 86400:g} days).")
    print("Six historical RPC reads matched." if url else "Six saved values matched. Offline check only.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", help="Repeat each call using FILECOIN_RPC_URL")
    args = parser.parse_args()
    endpoint = os.environ.get("FILECOIN_RPC_URL") if args.online else None
    if args.online and not endpoint:
        parser.error("Set FILECOIN_RPC_URL to a Filecoin mainnet RPC with historical state.")
    try:
        verify(endpoint)
    except (KeyError, OSError, ValueError, TypeError, RuntimeError) as exc:
        sys.exit(f"Verification failed. {exc}")
