"""Rebuild the published evidence offline and compare the generated reports."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from pdp import (
    balances,
    calibration,
    closeout,
    cohort,
    crosscheck,
    deposits,
    experiment,
    host_evidence,
    lifecycle,
    scheduler_result,
    treasury,
)
from pdp.history import BASE, ROOT
from pdp.reports import historical, write
from pdp.rpc import Reads, check


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(directory):
    return "".join(
        f"{digest(f)}  {f.relative_to(directory).as_posix()}\n"
        for f in sorted(directory.rglob("*"), key=lambda p: p.as_posix())
        if f.is_file()
        and "__pycache__" not in f.parts
        and "node_modules" not in f.parts
        and ".git" not in f.parts
        and f != directory / "CHECKSUMS.sha256"
    )


def run(folder, *args):
    return subprocess.run(
        [sys.executable, "-B", *args],
        cwd=folder,
        check=True,
        capture_output=True,
        encoding="utf8",
        env=dict(os.environ, PYTHONIOENCODING="utf8", PYTHON_COLORS="0", NO_COLOR="1"),
    )


def tests(folder):
    try:
        run(BASE, "recovery.py")
        run(BASE, "proof851/verify.py")
        for directory, name in (
            (BASE, "baseline-tests.txt"),
            (ROOT.parent, "checks-tests.txt"),
        ):
            r = run(directory, "-m", "unittest", "-v")
            lines = [s for s in r.stderr.splitlines() if s and not s.startswith("Ran ")]
            check(lines[-1] == "OK", "tests incomplete")
            names = sorted(
                line.split(" (")[0] for line in lines if line.endswith(" ... ok")
            )
            count = len(names)
            check(
                count > 0 and len(set(names)) == count,
                "test runner did not list every passing test",
            )
            text = "\n".join(names) + f"\n{count} tests passed\n"
            (folder / name).write_bytes(text.encode())
            print(name, count, "passed")
    except subprocess.CalledProcessError as exc:
        print(exc.stdout, exc.stderr, file=sys.stderr)
        raise


def rebuild(out):
    owned = ROOT / "owned"
    check(
        manifest(owned) == (ROOT / "owned.sha256").read_text("utf8"),
        "owned run changed",
    )
    launch = ROOT / "prelaunch"
    check(
        manifest(launch) == (ROOT / "prelaunch.sha256").read_text("utf8"),
        "prelaunch changed",
    )
    last = json.loads((launch / "wallets.json").read_bytes())
    funded = balances.audit_funds(
        Reads(records=last["rpc"]),
        json.loads((balances.LAB / "addresses.json").read_bytes()),
    )
    check(
        funded["ready"] and funded["settings"]["height"] == 4331809,
        "prelaunch balance mismatch",
    )
    cli, api = [
        json.loads((launch / f"{name}.json").read_bytes()) for name in ("cli", "api")
    ]
    check(
        cli["billing_enabled"]
        and api["billed_project"]
        and api["active"]
        and cli["quota"] == api["quota"]
        and not cli["missing_permissions"]
        and not cli["missing_services"]
        and api["task_service_agent"]
        and not any(cli["inventory"].values())
        and not any(api["inventory"].values())
        and api["queues"] == 0,
        "inconsistent prelaunch captures",
    )
    for group in (
        BASE,
        ROOT / "captures",
        balances.LAB,
        cohort.HOME,
        treasury.HOME,
        deposits.HOME,
    ):
        check(
            manifest(group)
            == (group.parent / (group.name + ".sha256")).read_text(encoding="utf8"),
            f"{group.name} files or digests changed",
        )
    out.mkdir(parents=True, exist_ok=False)
    tests(out)
    write(historical(), out / "mainnet", quiet=True)
    print("Mainnet history reproduced. Full recovery remains INCONCLUSIVE.")
    cohort.replay(out / "prospective")
    folder = out / "calibration"
    folder.mkdir()
    funds = balances.replay()
    cases = lifecycle.replay()
    cfg = json.loads((balances.LAB / "settings.json").read_bytes())
    baseline = calibration.settings(Reads(records=cfg["rpc"]), cfg["height"])
    check(
        baseline["period"] == funds["settings"]["period"] == 240
        and baseline["window"] == funds["settings"]["window"] == 20,
        "Calibration period changed",
    )
    review = json.loads((balances.LAB / "attempts.json").read_bytes())
    calibration_data = dict(
        public_examples=cases,
        funding=funds,
        rechecks=balances.rechecks(),
        settings=baseline,
        owned_experiment=review["owned_experiment"],
        resources=review["resources"],
    )
    (folder / "report.json").write_bytes(
        (json.dumps(calibration_data, indent=2) + "\n").encode()
    )
    cohort.write_csv(folder / "public-lifecycle.csv", cases)
    cohort.write_csv(folder / "balances.csv", funds["balances"])
    cohort.write_csv(folder / "attempts.csv", review["checks"])
    treasury.replay(out / "setup")
    deposits.replay(out / "deposits")
    bundle = json.loads((owned / "run.json").read_bytes())
    run = experiment.assess(bundle, Reads(records=bundle["rpc"]))
    check(run["verdict"] == "PASS", "restart verdict changed")
    write(run, out / "restart", quiet=True)
    print("Calibration: original dataset recovery PASS")
    crosscheck.replay(owned, out / "restart")
    secondary = scheduler_result.replay(owned, out / "cordon", run)
    check(secondary["verdict"] == "PASS", "scheduler-only result changed")
    print("Calibration: retrieval during a missed proof window PASS")
    closeout.replay(owned, out / "cleanup", run)
    corroboration = host_evidence.replay(owned, out / "hosts")
    check(all(row["corroborated"] for row in corroboration), "guest samples changed")
    (out / "CHECKSUMS.sha256").write_bytes(manifest(out).encode())


def check_release():
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "results"
        rebuild(dest)
        expected = ROOT.parent / "results"
        check(
            manifest(expected) == manifest(dest)
            and (expected / "CHECKSUMS.sha256").read_bytes()
            == (dest / "CHECKSUMS.sha256").read_bytes(),
            "results differ from this release",
        )
    comparison = ROOT.parent / "comparison"
    for entry in (comparison / "SHA256SUMS").read_text(encoding="utf8").splitlines():
        expected_hash, relative = entry.split("  ", 1)
        check(digest(ROOT.parent / relative) == expected_hash, f"Comparison input changed: {relative}")
    from comparison.verify import run as verify_comparison

    verify_comparison()
    print("Replay complete. All reports and test inventories match.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, help="write fresh reports to an unused directory without comparing the release")
    args = p.parse_args()
    try:
        if args.out:
            rebuild(args.out.resolve())
        else:
            check_release()
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        StopIteration,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        print("INCONCLUSIVE. Reproduction failed.", exc, file=sys.stderr)
        sys.exit(2)
