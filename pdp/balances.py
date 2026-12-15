"""Calibration treasury preflight. Public addresses only, fixed finalized state."""

from pathlib import Path
import json
import argparse
import base64
import hashlib
from datetime import datetime, timezone
from pdp.calibration import settings, SOURCES, NET, freshness
from pdp.rpc import check, Reads, call
from pdp.chain import words, word

LAB = Path(__file__).resolve().parents[1] / "evidence" / "preflight"
MINIMUM = {"target": (12, 0), "control": (12, 0), "client": (2, 5)}


def audit_funds(c, public):
    b = c.get("eth_getBlockByNumber", "finalized", False)
    h = int(b["number"], 16)
    config = settings(c, h)
    check(config["block_hash"] == b["hash"] and set(public) == set(MINIMUM), "network or roles")
    check(config["token"] == "0xb3042734b608a1b16e9e86b374a3f3e389b4cdf0", "unexpected token")
    check(words(c.many([call(config["token"], "0x313ce567", h)])[0], 1) == [18], "token precision")
    seen = set()
    rows = []
    for role, (fil, usd) in MINIMUM.items():
        a = public[role]["address"].lower()
        payload = bytes.fromhex(a[2:])
        chk = hashlib.blake2b(bytes([4, 10]) + payload, digest_size=4).digest()
        t4 = "t410f" + base64.b32encode(payload + chk).decode().rstrip("=").lower()
        check(
            a.startswith("0x")
            and len(payload) == 20
            and int(a, 16) > 0
            and a not in seen
            and t4 == public[role]["delegated"],
            "invalid or reused public address",
        )
        seen.add(a)
        gas, token = c.many(
            [
                ("eth_getBalance", [a, hex(h)]),
                call(config["token"], "0x70a08231" + word(int(a, 16))[2:], h),
            ]
        )
        x, y = int(gas, 16), words(token, 1)[0]
        rows.append(
            dict(
                role=role,
                address=a,
                t4=t4,
                tfil_atto=str(x),
                test_usdfc_base=str(y),
                required_tfil=fil,
                required_test_usdfc=usd,
                ready=x >= fil * 10**18 and y >= usd * 10**18,
            )
        )
    return dict(settings=config, balances=rows, ready=all(r["ready"] for r in rows))


def replay():
    d = json.loads((LAB / "funds.json").read_bytes())
    return audit_funds(Reads(records=d["rpc"]), json.loads((LAB / "addresses.json").read_bytes()))


def rechecks():
    public = json.loads((LAB / "addresses.json").read_bytes())
    d = json.loads((LAB / "recheck.json").read_bytes())
    funds = audit_funds(Reads(records=d["rpc"]), public)
    heads = json.loads((LAB / "heads.json").read_bytes())
    c = Reads(records=heads["rpc"])
    check(int(c.get("eth_chainId"), 16) == NET, "wrong Calibration network")
    latest, final = [c.get("eth_getBlockByNumber", tag, False) for tag in ("latest", "finalized")]
    h = int(latest["number"], 16)
    check(
        int(final["number"], 16) <= h
        and int(final["timestamp"], 16) <= int(latest["timestamp"], 16),
        "bad heads",
    )
    check(
        datetime.fromisoformat(d["observed"])
        <= datetime.fromisoformat(heads["start"])
        <= datetime.fromisoformat(heads["observed"]),
        "clocks inconsistent",
    )
    rows = []
    for role, r in public.items():
        a = r["address"].lower()
        native, usdfc = c.many(
            [
                ("eth_getBalance", [a, hex(h)]),
                call(funds["settings"]["token"], "0x70a08231" + word(int(a, 16))[2:], h),
            ]
        )
        rows.append(
            dict(
                role=role,
                address=a,
                tfil_atto=str(int(native, 16)),
                test_usdfc_base=str(words(usdfc, 1)[0]),
            )
        )
    return dict(
        earlier_observed_utc=d["observed"],
        earlier_finalized=funds["settings"]["height"],
        earlier_balances=funds["balances"],
        observed_utc=heads["observed"],
        finalized=int(final["number"], 16),
        latest=h,
        unfinalized_latest_balances=rows,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect", type=Path)
    p.add_argument("--source", choices=SOURCES, default="glif")
    p.add_argument("--min-height", type=int, default=0)
    a = p.parse_args()
    if a.collect:
        c = Reads(SOURCES[a.source])
        try:
            report = audit_funds(c, json.loads((LAB / "addresses.json").read_bytes()))
        except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
            failed = dict(
                observed=datetime.now(timezone.utc).isoformat(),
                source=a.source,
                verdict="INCONCLUSIVE",
                error=type(exc).__name__,
                rpc=c.export(),
            )
            with a.collect.open("x", encoding="utf8") as f:
                json.dump(failed, f, indent=1)
            print(json.dumps(dict(verdict="INCONCLUSIVE", reason=failed["error"])))
            raise SystemExit(2)
        observed = datetime.now(timezone.utc)
        state = freshness(report["settings"]["height"], int(observed.timestamp()), a.min_height)
        with a.collect.open("x", encoding="utf8") as f:
            json.dump(
                dict(
                    observed=observed.isoformat(),
                    source=a.source,
                    min_height=a.min_height,
                    freshness=state,
                    rpc=c.export(),
                ),
                f,
                indent=1,
            )
        if state != "CURRENT":
            print(
                json.dumps(
                    dict(verdict="INCONCLUSIVE", reason=state, height=report["settings"]["height"])
                )
            )
            raise SystemExit(2)
    else:
        report = replay()
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["ready"] else 1)
