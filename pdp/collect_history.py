"""Fixed mainnet interval. A partial download is never a completed capture."""

import json
from pathlib import Path

from pdp.chain import prefetch
from pdp.history import GLIF, BASE
from pdp.rpc import Reads, check

START, STOP = 6594000, 6628000
IDS = json.loads((BASE / "evidence/6594000.json").read_bytes())["ids"]


class Download(Reads):
    def request(self, queries):
        print(len(self.records), queries[0][0], str(queries[0][1])[:100], flush=True)
        try:
            return super().request(queries)
        except ValueError:
            if len(queries) == 1:
                raise
            mid = len(queries) // 2
            return self.request(queries[:mid]) + self.request(queries[mid:])


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    dest = parser.parse_args().destination
    check(not dest.exists(), "supply a new capture path")
    part = dest.with_suffix(".partial")
    client = Download(GLIF, json.loads(part.read_bytes()) if part.exists() else [])
    try:
        events = prefetch(client, 314, START, STOP, IDS)
    except Exception:
        part.write_text(json.dumps(client.export()), encoding="utf8")
        raise
    with dest.open("x", encoding="utf8") as f:
        json.dump(client.export(), f, indent=1)
    print(len(events), "log candidates")
