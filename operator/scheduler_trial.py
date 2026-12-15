"""A separate, single-window Skiff scheduler test for an owned target.

Run inside the target guest with its authenticated local call adapter. No signer.
This checks sampled HTTP availability during a pause. Recovery is a separate assessment.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pdp.calibration import GENESIS
from pdp.experiment import mark, validate_pair
from pdp.rpc import check


def run(folder, deadline, call):
    frozen = json.loads((folder / "fixed.json").read_bytes())
    validate_pair(frozen["pair"])
    check(
        frozen["mode"] == "cordon"
        and os.environ.get("LAB_ROLE") == "target"
        and os.environ.get("OWN_CALIBRATION_LAB") == "approved",
        "wrong host or mode",
    )
    target = frozen["pair"]["target"]
    check(
        target["origin"] == "https://" + os.environ["SKIFF_HTTP_DOMAIN"],
        "wrong endpoint",
    )
    due = GENESIS + 30 * deadline
    check(720 < due - time.time() < 2100, "outside pre-pause interval")
    inventory = call("PDPDataSetList", [50, 0, "", "", True])
    check(
        inventory["total"] == 1 and inventory["items"][0]["id"] == target["dataset"],
        "unexpected dataset",
    )
    journal = folder / "journal.jsonl"
    check(
        not journal.exists() and not (folder / "alert.json").exists(), "existing trial"
    )

    def note(action):
        with journal.open("a", encoding="utf8") as f:
            f.write(json.dumps(mark(action)) + "\n")

    def state():
        machines = call("ClusterMachines", [])
        check(
            len(machines) == 1 and not machines[0]["Restarting"],
            "need a single stable scheduler",
        )
        m = machines[0]
        row = dict(
            unix=int(time.time()),
            machine=m["ID"],
            cordoned=m["Unschedulable"],
            running=m["RunningTasks"] if m["Unschedulable"] else None,
            contact=m["SinceContact"],
        )
        with (folder / "scheduler.jsonl").open("a", encoding="utf8") as f:
            f.write(json.dumps(row) + "\n")
        return row

    before = state()
    check(not before["cordoned"], "target already paused")
    args = [before["machine"]]
    try:
        call("Cordon", args)
        for _ in range(18):
            time.sleep(10)
            s = state()
            if s["cordoned"] and s["running"] == 0:
                break
        else:
            raise ValueError("could not drain active work")
        check(time.time() < due - 630, "missed pre-window cutoff")
        note("stop")
        attempt = 0
        while time.time() < due + 1000:
            s = state()
            check(s["cordoned"] and s["running"] == 0, "unplanned activity")
            if not attempt or time.time() >= due - 20:
                source = "chainlove" if attempt % 2 == 0 else "glif"
                attempt += 1
                result = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(ROOT / "experiment.py"),
                        str(folder),
                        "detect",
                        "--source",
                        source,
                    ],
                    timeout=120,
                )
                if result.returncode == 0:
                    # Write an independent post-decision state sample before lifting the pause.
                    time.sleep(2)
                    state()
                    break
            time.sleep(30)
    finally:
        if journal.exists():
            note("restart")
        call("Uncordon", args)
        check(not state()["cordoned"], "scheduler remains paused")


if __name__ == "__main__":
    from scheduler_client import invoke

    def local(method, params):
        answer = invoke(
            dict(jsonrpc="2.0", id=1, method="CurioWeb." + method, params=params)
        )
        check("result" in answer, "admin call failed")
        return answer["result"]

    run(Path(sys.argv[1]), int(sys.argv[2]), local)
