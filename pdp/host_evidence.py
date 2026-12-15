"""Cross-check the controlled restart against independent guest samples and Docker output."""

from datetime import datetime
import json
from pdp.calibration import GENESIS
from pdp.capacity import assess, ready
from pdp.content import retrieval
from pdp.rpc import check
from pdp.reports import table


def stamp(row):
    return int(datetime.fromisoformat(row["utc"]).timestamp())


def load_rows(path):
    return [json.loads(s) for s in path.read_bytes().splitlines()]


def summarize(rows, role, journal, alert):
    start, end = (r["unix"] for r in journal[:2])
    check(
        [r["action"] for r in journal[:2]] == ["stop", "restart"] and end > start,
        "bad journal",
    )
    opens = GENESIS + 30 * alert["opens"]
    closes = GENESIS + 30 * alert["deadline"]
    check(start < opens < closes < end, "window not inside stop interval")
    check(all(r["role"] == role for r in rows), "wrong telemetry source")
    check(all(stamp(a) < stamp(b) for a, b in zip(rows, rows[1:])), "out of order")
    before = [r for r in rows if stamp(r) < start][-1]
    middle = [r for r in rows if start < stamp(r) < end]
    window = [r for r in middle if opens <= stamp(r) <= closes]
    after = next(r for r in rows if stamp(r) > end and ready(r))
    points = [before, *middle, after]
    gap = max(stamp(b) - stamp(a) for a, b in zip(points, points[1:]))
    check(window and ready(before), "missing pre-stop or in-window observation")
    services = before["services"]
    same = all(
        all(
            r["services"][k]["id"] == services[k]["id"]
            and r["services"][k]["image"] == services[k]["image"]
            for k in services
        )
        for r in points
    )
    dependencies = all(
        all(r["services"][k] == services[k] for k in ("skiff-forest", "skiff-yugabyte"))
        and r.get("network") == "calibrationnet"
        and 0 <= r.get("lag_seconds", 999) <= 120
        for r in points
    )
    if role == "target":
        available = all(s["services"]["skiff"]["status"] == "exited" for s in middle)
        started = datetime.fromisoformat(
            after["services"]["skiff"]["start"]
        ).timestamp()
        transition = end <= started <= stamp(after) + 1 and started > start
    else:
        available = all(ready(s) for s in middle)
        transition = all(r["services"]["skiff"] == services["skiff"] for r in points)
    return dict(
        role=role,
        container=services["skiff"]["id"],
        image=services["skiff"]["image"],
        samples_during=len(middle),
        samples_in_window=len(window),
        max_gap_seconds=gap,
        first_healthy_after=after["utc"],
        same_containers=same,
        dependencies_healthy=dependencies,
        expected_state=available,
        expected_start_time=transition,
        corroborated=all((gap <= 150, same, dependencies, available, transition)),
    )


def replay(folder, out):
    def load(name):
        return json.loads((folder / name).read_bytes())

    trial = load("run.json")
    alert = trial["alert"]["decision"]
    in_window = load("in-window.json")
    [early_path] = (folder / "observations").glob("early-restart-http-*.json")
    early_read = json.loads(early_path.read_bytes())
    probes = []
    records = []
    samples = []
    for role in ("target", "control"):
        early = load_rows(folder / (role + "-capacity.jsonl"))
        score = assess(early, role)
        check(score["verdict"] == "PASS", "stability interval not verified")
        data = load_rows(folder / (role + "-guest.jsonl"))
        row = summarize(data, role, trial["journal"], alert)
        probe = in_window[role]
        check(
            alert["opens"] <= (probe["unix"] - GENESIS) // 30 <= alert["deadline"],
            "out of window sample",
        )
        status = retrieval(probe, role, trial["pair"][role]["origin"])
        check(
            probe["status"] == 502 if role == "target" else status == "PASS",
            "unexpected in-window observation",
        )
        restored = early_read[role]
        check(
            retrieval(restored, role, trial["pair"][role]["origin"]) == "PASS"
            and trial["journal"][1]["unix"] < restored["unix"]
            and restored["unix"] + restored["elapsed_ms"] / 1000 + 1
            < trial["http"]["after"][role]["unix"],
            "unconfirmed early read",
        )
        for label, response in (
            ("inside_window", probe),
            ("early_after_restart", restored),
        ):
            probes.append(dict(phase=label, **response))
        row.update(
            early_capacity=score, window_http=probe["status"], window_bytes=status
        )
        records.append(row)
        for s in data:
            service = s["services"]["skiff"]
            samples.append(
                dict(
                    role=role,
                    utc=s["utc"],
                    epoch=s.get("epoch"),
                    lag_seconds=s.get("lag_seconds"),
                    state=service["status"],
                    started=service["start"],
                    restarts=service["restarts"],
                    memory_available_kib=s["MemAvailableKiB"],
                    boot_free=s["boot_free"],
                    pieces_free=s["pieces_free"],
                    tx_bytes=s["tx"],
                    rx_bytes=s["rx"],
                )
            )
    out.mkdir()
    table(
        out / "samples.csv",
        "role utc epoch lag_seconds state started restarts memory_available_kib boot_free pieces_free tx_bytes rx_bytes",
        samples,
    )
    table(
        out / "extra-reads.csv",
        "phase role origin path unix elapsed_ms status size sha256 match",
        probes,
    )
    (out / "report.json").write_bytes((json.dumps(records, indent=2) + "\n").encode())
    return records
