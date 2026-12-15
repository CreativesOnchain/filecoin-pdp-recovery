"""Two public, deterministic test payloads. No input path and no customer data."""

import base64
import hashlib
import http.client
import ipaddress
import re
import time
from functools import lru_cache
from urllib.parse import urlsplit
from pdp.rpc import check

ROLES = ("target", "control")
SIZE = 1 << 20


@lru_cache
def payload(role):
    check(role in ROLES, "unknown test role")
    return hashlib.shake_256(("Filecoin recovery checks v1/" + role).encode()).digest(SIZE)


def varint(x):
    return bytes([x]) if x < 128 else bytes([128 + x % 128]) + varint(x >> 7)


@lru_cache(maxsize=4)
def cid_bytes(data):
    """PieceCIDv2, limited to small test vectors. FR32 packs four 254-bit fields per 127 bytes."""
    check(127 <= len(data) <= SIZE, "outside test payload size")
    height = ((len(data) + 126) // 127 - 1).bit_length() + 2
    pad = (127 << (height - 2)) - len(data)
    raw = data + bytes(pad)
    nodes = []
    for offset in range(0, len(raw), 127):
        n = int.from_bytes(raw[offset : offset + 127], "little")
        for _ in range(4):
            nodes.append((n & ((1 << 254) - 1)).to_bytes(32, "little"))
            n >>= 254
    while len(nodes) > 1:
        level = []
        for i in range(0, len(nodes), 2):
            h = hashlib.sha256(nodes[i] + nodes[i + 1]).digest()
            level.append(h[:-1] + bytes([h[-1] & 63]))
        nodes = level
    digest = varint(pad) + bytes([height]) + nodes[0]
    return bytes.fromhex("01559120") + varint(len(digest)) + digest


def cid_string(raw):
    return "b" + base64.b32encode(raw).decode().rstrip("=").lower()


@lru_cache
def identity(role):
    data = payload(role)
    return dict(
        role=role,
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        cid=cid_string(cid_bytes(data)),
    )


def hostname(origin):
    parts = urlsplit(origin)
    host = parts.hostname
    try:
        ip = ipaddress.IPv4Address(host or "")
        valid = ip.is_global and not ip.is_multicast and str(ip) == host
    except ValueError:
        valid = bool(
            host and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)
        )
    check(
        host and origin == "https://" + host and len(host) <= 253 and valid,
        "use an owned bare HTTPS origin, no paths or credentials",
    )
    return host


def measure(role, origin, connection=None):
    """No redirects, proxies, range requests or fallback. Never retain untrusted response bytes."""
    host = hostname(origin)
    path = "/public/" + identity(role)["cid"]
    conn = connection or http.client.HTTPSConnection(host, timeout=30)
    started = time.monotonic_ns()
    row = dict(
        role=role,
        origin=origin,
        path=path,
        unix=int(time.time()),
        status=None,
        size=None,
        sha256=None,
        match=None,
    )
    try:
        conn.request(
            "GET", path, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"}
        )
        response = conn.getresponse()
        row["status"] = response.status
        if (
            response.status == 200
            and response.getheader("Content-Encoding", "identity") == "identity"
        ):
            body = response.read(SIZE + 1)
            row.update(
                size=len(body), sha256=hashlib.sha256(body).hexdigest(), match=body == payload(role)
            )
    except (OSError, http.client.HTTPException):
        row["error"] = "transport"
    finally:
        conn.close()
    row["elapsed_ms"] = (time.monotonic_ns() - started) // 1_000_000
    return row


def retrieval(row, role, origin):
    target = identity(role)
    check(
        row["role"] == role
        and row["origin"] == origin
        and row["path"] == "/public/" + target["cid"],
        "retrieval not bound to original test content",
    )
    if "error" in row or row["status"] != 200 or row["match"] is None:
        return "INCONCLUSIVE"
    ok = row["size"] == SIZE and row["sha256"] == target["sha256"]
    check(row["match"] is ok, "conflicting HTTP comparison")
    return "PASS" if ok else "FAIL"


if __name__ == "__main__":
    import json

    print(json.dumps(list(map(identity, ROLES)), indent=2))
