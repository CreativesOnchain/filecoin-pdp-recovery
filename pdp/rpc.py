"""Small recording JSON-RPC client. Only the read methods below can leave this process."""

import json
import time
from urllib.request import Request, urlopen
from urllib.error import URLError

ALLOWED = {
    "eth_call",
    "eth_getBalance",
    "eth_getTransactionByHash",
    "eth_chainId",
    "eth_getBlockByNumber",
    "eth_getTransactionReceipt",
    "eth_getLogs",
}


def check(condition, why):
    if not condition:
        raise ValueError(why)


def key(method, params):
    return json.dumps([method, params], sort_keys=True, separators=(",", ":"))


class Reads:
    def __init__(self, url=None, records=(), batch=8):
        self.url = url
        self.batch = batch
        self.records = {}
        self.used = set()
        for method, params, answer in records:
            k = key(method, params)
            check(k not in self.records and method in ALLOWED, "duplicate or unknown RPC read")
            self.records[k] = answer

    def export(self):
        return [json.loads(k) + [v] for k, v in self.records.items() if k in self.used]

    def request(self, queries):
        payload = [
            {"jsonrpc": "2.0", "id": i, "method": m, "params": p}
            for i, (m, p) in enumerate(queries, 1)
        ]
        body = json.dumps(payload if len(payload) > 1 else payload[0]).encode()
        for attempt in range(4):
            try:
                req = Request(self.url, body, {"Content-Type": "application/json"})
                with urlopen(req, timeout=50) as res:
                    data = json.load(res)
                if len(payload) == 1:
                    data = [data]
                check(isinstance(data, list) and len(data) == len(payload), "incomplete batch")
                answers = {}
                for row in data:
                    i = row["id"]
                    check(
                        type(i) is int
                        and 1 <= i <= len(payload)
                        and i not in answers
                        and row.get("jsonrpc") == "2.0",
                        "invalid RPC response ID",
                    )
                    m, params = queries[i - 1]
                    if (
                        m == "eth_call"
                        and params[0]["data"].startswith("0x1c5ae80f")
                        and "result" not in row
                        and row.get("error", {}).get("code") == 3
                        and row["error"].get("data") == "0x9a83803e"
                    ):
                        # Preserve the typed DataSetNotFound() revert for getNextPieceId only.
                        answers[i] = {"code": 3, "data": "0x9a83803e"}
                        continue
                    if "error" in row or row.get("result") is None:
                        raise ValueError(
                            f"{payload[i - 1]['method']} unavailable at requested height "
                            f"(RPC {row.get('error', {}).get('code')})"
                        )
                    answers[i] = row["result"]
                return [answers[i] for i in range(1, len(payload) + 1)]
            except (
                URLError,
                TimeoutError,
                ConnectionError,
                json.JSONDecodeError,
                ValueError,
            ) as exc:
                if attempt == 3:
                    raise ValueError(
                        f"RPC batch failed ({type(exc).__name__}) for {queries[0][0]}"
                    ) from None
                time.sleep(2**attempt)

    def many(self, queries):
        keys = []
        pending = {}
        for m, p in queries:
            check(m in ALLOWED, "not a supported read")
            k = key(m, p)
            keys.append(k)
            self.used.add(k)
            if k not in self.records:
                pending[k] = (m, p)
        if pending:
            check(self.url, "missing captured " + next(iter(pending.values()))[0])
            todo = list(pending)
            for offset in range(0, len(todo), self.batch):
                group = todo[offset : offset + self.batch]
                values = self.request([pending[k] for k in group])
                self.records.update(zip(group, values))
                time.sleep(0.25)
        return [self.records[k] for k in keys]

    def get(self, method, *params):
        return self.many([(method, list(params))])[0]


def call(addr, data, h):
    return "eth_call", [{"to": addr.lower(), "data": data.lower()}, hex(h)]
