"""Fixed-column, deterministic reports. Never use the wall clock in a replay."""

import csv
import json
from pathlib import Path
from pdp.rpc import Reads, check
from pdp.history import ROOT, verify
from pdp.case851 import examine
from pdp.collect_history import IDS, START, STOP
from pdp.audit import audit
from pdp.calibration import settings
from pdp.first_window import examine as first_window

MANUAL = {
    851: "https://github.com/filecoin-project/curio/pull/1717#issuecomment-7561064699",
    **{
        i: "https://github.com/filecoin-project/curio/issues/1714#issuecomment-7515038223"
        for i in (1477, 1492, 1607)
    },
}


def historical(root=ROOT / "captures"):
    def load(name):
        return json.loads((root / (name + ".json")).read_bytes())

    rows = verify(Reads(records=load("direct")))
    case = examine(Reads(records=load("case851")))
    cal = load("calibration")
    data = audit(Reads(records=load("mainnet")), 314, START, STOP, IDS)
    data.update(
        verdict="INCONCLUSIVE",
        case851=case,
        first_window=first_window(data["sets"], Reads(records=load("first_window"))),
        observations=rows,
        calibration_settings=settings(Reads(records=cal["rpc"]), cal["height"]),
    )
    for s in data["sets"]:
        i = s["dataset"]
        s["manual_source"] = MANUAL.get(i)
        s["operator_action"] = "REPORTED" if i in MANUAL else "UNKNOWN"
        for r in (r for r in rows if r["dataset"] == i):
            current = s["initial"]["rail"]
            for m in s["moves"]:
                if m["epoch"] <= r["epoch"]:
                    current = m["rail"]
            check(current == r["rail"], "historical checkpoint rail mismatch")
            known = [p["epoch"] for p in s["proofs"] if p["epoch"] <= r["epoch"]]
            r["latest_verified_event"] = max(known, default=None)
            r["matches_event"] = (
                r["last"] == r["latest_verified_event"] if r["last"] >= START else None
            )
        before = s["initial"]
        s["unproven_after_change"] = [
            p["deadline"]
            for p in s["periods"]
            if s["moves"]
            and p["window"] > s["moves"][-1]["epoch"]
            and p["proof"] == "OVERDUE"
        ]
        s["seconds_to_next_proof"] = (
            s["first_after_retarget"]["timestamp"] - s["moves"][-1]["timestamp"]
            if s["first_after_retarget"]
            else None
        )
        s["worker_changed"] = before["worker"] != s["current"]["worker"]
    data["metrics"] = dict(
        datasets=len(data["sets"]),
        accepted_proofs=sum(len(s["proofs"]) for s in data["sets"]),
        proven_periods=sum(
            p["service"] == "PROVEN" for s in data["sets"] for p in s["periods"]
        ),
        pending_periods=sum(
            p["service"] == "PENDING" for s in data["sets"] for p in s["periods"]
        ),
        faulted_periods=sum(
            p["service"] == "FAULTED" for s in data["sets"] for p in s["periods"]
        ),
        expired_misses_after_retarget=sum(
            len(s["unproven_after_change"]) for s in data["sets"]
        ),
        first_window_pass=sum(x["decision"] == "PASS" for x in data["first_window"]),
        worker_address_changed=sum(s["worker_changed"] for s in data["sets"]),
        positive_replacement_rails=sum(
            any(int(e["net"]) > 0 for e in s["rails"][-1]["settlement_events"])
            for s in data["sets"]
        ),
        unreconciled_rails=sum(
            not r["cursor_reconciled"] for s in data["sets"] for r in s["rails"]
        ),
    )
    check(data["metrics"]["unreconciled_rails"] == 0, "unexplained settlement movement")
    check(
        all(r["matches_event"] is not False for r in rows), "event/field disagreement"
    )
    return data


def summary(d):
    sets = d["sets"]
    proofs = [p for s in sets for p in s["proofs"]]
    moves = [m for s in sets for m in s["moves"]]
    settlements = [e for s in sets for r in s["rails"] for e in r["settlement_events"]]
    title = (
        "Mainnet payment rail changes" if d["chain"] == 314
        else "Calibration scheduler pause" if d.get("mode") == "scheduler-only"
        else "Calibration restart"
    )
    text = [
        "# " + title,
        "",
        f"**{d['verdict']}** for " + d.get("question", "end-to-end recovery") + ".",
        "",
        f"Chain {d['chain']}, epochs {d['start']:,} to {d['stop']:,}, {len(sets)} original datasets.",
        f"Verified {len(proofs)} accepted proofs, {len(moves)} payee retargets and "
        f"{len(settlements)} settlement events against receipts and block transactions.",
        "",
    ]
    if d["chain"] == 314:
        case = d["case851"]
        paired = sum(bool(s["first_after_retarget"]) for s in sets)
        faults = sum(len(s["unproven_after_change"]) for s in sets)
        flagged = [s["dataset"] for s in sets if s["unproven_after_change"]]
        text += [
            "This historical sample contains public chain records only. "
            "It lacks a controlled restart, direct file reads and a complete record of operator actions.",
            "",
            f"{paired} of {len(sets)} datasets have an accepted proof after their last observed rail change. "
            f"{len(flagged)} missed at least one full challenge window after that change "
            f"({faults} faulted periods). Timing alone cannot identify a cause.",
            "",
            "## What the first deadline showed",
            "",
            f"At the epoch after each first complete window, {d['metrics']['first_window_pass']} "
            "datasets had a proof receipt and a matching contract flag. The five listed below remained active on their new rails. "
            "Their first misses were visible in archived state before December 7. "
            "This analysis was retrospective.",
            "",
            "| Dataset | Provider | New rail | First missed deadline | Check epoch |",
            "|---:|---:|---:|---:|---:|",
            *[
                f"| {x['dataset']} | {x['provider']} | {x['rail']} | {x['deadline']} | {x['check_epoch']} |"
                for x in d["first_window"]
                if x["decision"] == "FAIL"
            ],
            "",
            "Provider 36 illustrates why a provider-level recovery signal can be misleading. "
            "1493 proved in its first complete window. 1477, 1492 and 1607 each missed four.",
            "",
            "## Dataset 851",
            "",
            f"FWSS marked periods {case['first_period']} and {case['final_period']} proven. "
            f"{case['interior_faults']} intervening periods were unproven after their deadlines. "
            "The last proven epochs are 17 days apart. The duration of any service outage is unknown.",
            f"The next challenge changed from {case['previous_challenge']:,} to {case['challenge']:,} "
            f"at {case['scheduled']:,}. The operator reported a manual reset.",
            "",
        ]
        hit = next(s for s in sets if s["dataset"] == 851)
        proof = next((p for p in hit["proofs"] if p["epoch"] == 6614498), None)
        if proof:
            text += [
                f"Accepted at [6,614,498](https://filecoin.blockscout.com/tx/{proof['tx']}).",
                "",
            ]
        text += [
            "## Settlement evidence",
            "",
            "Dataset 1225 settled on its original rail before retargeting. Only 1429 and 1655 "
            "show positive settlement events on replacement rails in this interval. The remaining "
            "replacement rails showed no settlement beyond their creation epoch. Their payment outcomes remain unknown.",
            "",
            "| Dataset | Rail | Settlement block | Settled through | Gross | Net |",
            "|---:|---:|---:|---:|---:|---:|",
            *[
                f"| {s['dataset']} | {r['rail']} | [{e['epoch']}](https://filecoin.blockscout.com/tx/{e['tx']}) "
                f"| {e['through']} | {e['gross']} | {e['net']} |"
                for s in sets
                for r in s["rails"]
                for e in r["settlement_events"]
            ],
            "",
            "Amounts are integer USDFC base units. This covers PDP streaming rails only.",
            "",
            "## Same IDs across rail changes",
            "",
            "Misses count only expired windows that opened strictly after the last retarget. "
            "Elapsed hours run from the retarget transaction to the next verified proof. "
            "The cursor is the final rail’s settled-through epoch. It can start at rail creation.",
            "",
            "| ID | Provider | Rails | First proof after change | Hours | Misses | Cursor | Intervention |",
            "|---:|---:|:---|---:|---:|---:|---:|:---|",
        ]
        for s in sets:
            p = s["first_after_retarget"]
            rail = s["rails"][-1]["final"]
            hours = f"{s['seconds_to_next_proof'] / 3600:.2f}" if p else "—"
            operator = (
                f"[reported]({s['manual_source']})" if s["manual_source"] else "unknown"
            )
            text.append(
                f"| {s['dataset']} | {s['current']['provider']} | "
                f"{' → '.join(str(r['rail']) for r in s['rails'])} | "
                f"{p['epoch'] if p else '—'} | {hours} | {len(s['unproven_after_change'])} | "
                f"{rail['settled_through']} | {operator} |"
            )
        text += [
            "",
            "The sample includes known incidents and cannot estimate network failure rates. "
            "Operator statements describe actions. They cannot establish that a reset was necessary.",
        ]
    elif d.get("mode") == "scheduler-only":
        text += [
            f"The operator paused new task assignments for {d['paused_seconds']} seconds. "
            f"The largest interval between scheduler samples was {d['max_gap_seconds']} seconds.",
            f"The target file comparison returned {d['target_read']}. The control returned its original file and proved.",
            "Only the scheduler was paused. "
            "The test covers one read per provider during the target window. It did not track a second recovery proof.",
            "",
        ]
        if d["detection"]:
            a = d["detection"]
            text.append(
                f"The verifier recorded the miss {a['seconds_after_deadline']} seconds after deadline {a['deadline']:,} at finalized height {a['finalized']:,}."
            )
    else:
        text += [
            f"The service interruption lasted {d['planned_stop_seconds']:,} seconds. "
            f"The target missed {d['missed_during_stop']} complete proving "
            + ("window." if d["missed_during_stop"] == 1 else "windows."),
            "The journal records no extra proving repair between restart and recovery."
            if d["intervention"] == "NONE_REPORTED" else f"Recorded intervention status: {d['intervention']}.",
            "",
        ]
        if d["detection"]:
            a = d["detection"]
            text += [
                f"The verifier recorded an overdue proof {a['seconds_after_deadline']} seconds after deadline {a['deadline']:,} at finalized height {a['finalized']:,}.",
                "",
            ]
        if d["first_recovered"]:
            p = d["first_recovered"]
            text += [
                f"The [first accepted proof](https://filecoin-testnet.blockscout.com/tx/{p['tx']}) "
                f"arrived at epoch {p['epoch']:,}, {d['seconds_from_restart']:,} seconds after restart.",
                "",
            ]
        text += [f"- {s}" for s in d["failures"] + d["limitations"]]
    if d["chain"] == 314159:
        while text and not text[-1]:
            text.pop()
        text += [
            "", "## Periods and payments", "",
            "Gross amounts are in test USDFC base units. Each amount below covers exactly one period. "
            "A pending period or a combined settlement has no separate amount here.", "",
            "| Dataset | Rail | Deadline | Proof | Gross |",
            "|---:|---:|---:|---|---:|",
        ]
        for dataset in sets:
            for rail in dataset["rails"]:
                paid = {e["through"]: e for e in rail["settlement_events"]}
                for period in dataset["periods"]:
                    due = period["deadline"]
                    item = paid.get(due)
                    if item is None or period["after"] not in paid:
                        continue
                    text.append(
                        f"| {dataset['dataset']} | {item['rail']} | {due:,} | {period['proof']} "
                        f"| [{item['gross']}](https://filecoin-testnet.blockscout.com/tx/{item['tx']}) |"
                    )
    while text and not text[-1]:
        text.pop()
    text += [
        "",
        "See [events](events.csv) for transactions and [periods](periods.csv) for deadline coverage. "
        "A payment rail can advance through a missed period with zero payment. "
        "A positive settlement may cover several periods.",
        "",
    ]
    return "\n".join(text)


def table(path, fields, rows):
    with path.open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=fields.split(), extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def write(d, folder, *, quiet=False):
    md = summary(d)
    if not quiet:
        plain = str.maketrans({"→": "->", "–": "-", "—": "-", "’": chr(39), "·": "|"})
        print(md.translate(plain))
    if not folder:
        return
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "report.json").write_bytes(
        (json.dumps(d, indent=2, sort_keys=True) + "\n").encode()
    )
    (folder / "report.md").write_bytes(md.encode())
    if d["chain"] == 314159:
        table(
            folder / "detection.csv",
            "dataset rail period opens deadline finalized status observed_unix seconds_after_deadline",
            [d["detection"]] if d["detection"] else [],
        )
        table(folder / "journal.csv", "action epoch unix", d["journal"])
        table(
            folder / "retrieval.csv",
            "phase role origin path unix status size sha256 match error",
            [
                dict(phase=phase, **v)
                for phase, items in d["http"].items()
                for v in items.values()
            ],
        )
    events = []
    rails = []
    periods = []
    for s in d["sets"]:
        events.extend(s["moves"] + s["proofs"])
        for r in s["rails"]:
            events.extend(dict(e, dataset=s["dataset"]) for e in r["settlement_events"])
            rails.append(
                dict(
                    dataset=s["dataset"],
                    after=r["after"],
                    through=r["through"],
                    reconciled=r["cursor_reconciled"],
                    **r["final"],
                )
            )
        for row in s["periods"]:
            for seg in row["segments"]:
                periods.append(
                    dict(
                        **row,
                        rail=seg["rail"],
                        charge_after=seg["after"],
                        charge_through=seg["through"],
                        cursor=seg["status"],
                    )
                )
    events.sort(key=lambda e: (e["epoch"], e["tx_index"], e["log_index"]))
    table(
        folder / "events.csv",
        "epoch tx_index log_index kind dataset rail previous tx block_hash "
        "challenges from_payee to_payee through gross net commission network_fee",
        events,
    )
    table(
        folder / "rails.csv",
        "dataset rail after through payee token rate maps_to settled_through end reconciled",
        rails,
    )
    table(
        folder / "periods.csv",
        "dataset period after window deadline proof service accepted tx rail "
        "charge_after charge_through cursor",
        periods,
    )
    table(
        folder / "identities.csv",
        "dataset epoch provider creation_worker worker registered_payee active payer payee rail activation",
        [s[phase] for s in d["sets"] for phase in ("initial", "current")],
    )
    if "first_window" in d:
        table(
            folder / "first-window.csv",
            "dataset provider rail retarget opens deadline check_epoch proven decision tx",
            d["first_window"],
        )
    if "observations" in d:
        table(
            folder / "checkpoints.csv",
            "epoch dataset provider rail last latest_verified_event matches_event "
            "leaves payee creation_provider",
            d["observations"],
        )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    try:
        write(historical(), args.out)
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        OSError,
        StopIteration,
    ) as exc:
        print("INCONCLUSIVE. Replay incomplete.", exc)
        raise SystemExit(2)
