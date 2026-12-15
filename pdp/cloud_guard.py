"""Render and inspect a short-lived GCE lab. This module cannot provision or delete resources."""

import argparse
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re
from pdp.rpc import check

ZONE = "us-central1-a"
HOURLY = 0.13402284 + 100 * 0.10 / 730 + 150 * 0.04 / 730 + 0.005
ROLES = ("target", "control")
NEED = {
    "CPUS": 8,
    "DISKS_TOTAL_GB": 300,
    "SSD_TOTAL_GB": 200,
    "IN_USE_ADDRESSES": 2,
    "INSTANCES": 2,
}
DISKS = [("boot", "pd-balanced", 100), ("pieces", "pd-standard", 150)]


def utc(t):
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def from_utc(s):
    d = datetime.fromisoformat(s)
    check(d.tzinfo is not None, "include UTC offset")
    return d.astimezone(timezone.utc)


def quota(region, project):
    check(region["name"] == "us-central1", "unexpected region")

    def spare(doc, metric):
        matches = [r["limit"] - r["usage"] for r in doc["quotas"] if r["metric"] == metric]
        check(len(matches) == 1, "quota missing: " + metric)
        return matches[0]

    available = {m: spare(region, m) for m in NEED}
    available["CPUS_ALL_REGIONS"] = spare(project, "CPUS_ALL_REGIONS")
    check(
        all(available[m] >= need for m, need in dict(NEED, CPUS_ALL_REGIONS=8).items()),
        "insufficient quota",
    )
    return available


def plan(project, nonce, start):
    check(
        re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", project)
        and re.fullmatch("[0-9a-f]{12}", nonce),
        "invalid project or unique run suffix",
    )
    zone = f"projects/{project}/zones/{ZONE}"
    label = "pdp-" + nonce
    account = f"{label}@{project}.iam.gserviceaccount.com"
    queue = dict(
        name=f"projects/{project}/locations/us-central1/queues/{label}",
        retryConfig=dict(
            maxAttempts=8,
            maxRetryDuration="900s",
            minBackoff="30s",
            maxBackoff="120s",
            maxDoublings=2,
        ),
    )
    hosts = {}

    def deletion(kind, name, hours):
        return dict(
            dispatchDeadline="30s",
            scheduleTime=utc(start + timedelta(hours=hours)),
            httpRequest=dict(
                httpMethod="DELETE",
                url=f"https://compute.googleapis.com/compute/v1/{zone}/{kind}/{name}",
                oauthToken=dict(
                    serviceAccountEmail=account, scope="https://www.googleapis.com/auth/compute"
                ),
            ),
        )

    for role in ROLES:
        name = f"{label}-{role}"
        drives = []
        tasks = [deletion("instances", name, 21)]
        for suffix, tier, size in DISKS:
            disk = f"{name}-{suffix}"
            params = dict(
                diskName=disk,
                diskType=f"{zone}/diskTypes/{tier}",
                diskSizeGb=str(size),
                labels={"lab": label},
            )
            if suffix == "boot":
                params["sourceImage"] = (
                    "projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-amd64"
                )
            drives.append(
                dict(
                    boot=suffix == "boot", autoDelete=True, deviceName=disk, initializeParams=params
                )
            )
            tasks.append(deletion("disks", disk, 22))
        instance = dict(
            name=name,
            machineType=f"{zone}/machineTypes/e2-standard-4",
            labels={"lab": label, "role": role},
            scheduling=dict(
                terminationTime=utc(start + timedelta(hours=20)),
                instanceTerminationAction="DELETE",
                provisioningModel="STANDARD",
                automaticRestart=False,
            ),
            disks=drives,
            serviceAccounts=[],
            deletionProtection=False,
            tags=dict(items=[label]),
            networkInterfaces=[
                dict(
                    subnetwork=f"projects/{project}/regions/us-central1/subnetworks/{label}",
                    accessConfigs=[
                        dict(name="External NAT", type="ONE_TO_ONE_NAT", networkTier="PREMIUM")
                    ],
                )
            ],
        )
        hosts[role] = dict(instance=instance, backup_tasks=tasks)
    return dict(
        project=project,
        nonce=nonce,
        start=utc(start),
        hard_stop=utc(start + timedelta(hours=24)),
        queue=queue,
        hosts=hosts,
        base_pair_usd_20h=round(40 * HOURLY, 2),
        authorized_usd=15,
    )


def verify_backup(plan_data, role, tasks, queue):
    check(role in ROLES, "unknown role")
    trusted = plan(plan_data["project"], plan_data["nonce"], from_utc(plan_data["start"]))
    check(plan_data == trusted, "plan changed")
    wanted = trusted["queue"]
    check(
        queue.get("state") == "RUNNING"
        and queue["name"] == wanted["name"]
        and not queue.get("httpTarget")
        and all(queue["retryConfig"].get(k) == v for k, v in wanted["retryConfig"].items()),
        "wrong queue, override or retry policy",
    )
    check(len(tasks) == 3, "missing fallback deletion")
    for t in trusted["hosts"][role]["backup_tasks"]:
        q = [x for x in tasks if x["httpRequest"]["url"] == t["httpRequest"]["url"]]
        check(
            len(q) == 1
            and q[0]["name"].startswith(queue["name"] + "/tasks/")
            and q[0]["dispatchDeadline"] == t["dispatchDeadline"]
            and from_utc(q[0]["scheduleTime"]) == from_utc(t["scheduleTime"])
            and all(q[0]["httpRequest"][k] == v for k, v in t["httpRequest"].items()),
            "unverified deletion task",
        )
    return True


def verify(plan_data, actual, role, tasks, queue):
    verify_backup(plan_data, role, tasks, queue)
    desired = plan_data["hosts"][role]["instance"]
    end = from_utc(desired["scheduling"]["terminationTime"])
    check(
        actual["name"] == desired["name"]
        and actual["status"] == "RUNNING"
        and (
            actual["machineType"] == desired["machineType"]
            or actual["machineType"].endswith("/" + desired["machineType"])
        )
        and not actual.get("serviceAccounts")
        and not actual.get("deletionProtection")
        and actual["labels"]["lab"] == desired["labels"]["lab"]
        and actual["labels"]["role"] == role,
        "wrong VM or protection",
    )
    check(
        actual["scheduling"]["instanceTerminationAction"] == "DELETE"
        and actual["scheduling"].get("automaticRestart") is False
        and "terminationTimestamp" in actual.get("resourceStatus", {}).get("scheduling", {})
        and from_utc(actual["scheduling"]["terminationTime"])
        == end
        == from_utc(actual["resourceStatus"]["scheduling"]["terminationTimestamp"]),
        "no absolute deletion timer",
    )
    check(
        len(actual["disks"]) == 2
        and all(d["autoDelete"] is True for d in actual["disks"])
        and {d["source"].split("/")[-1] for d in actual["disks"]}
        == {d["deviceName"] for d in desired["disks"]},
        "orphan risk",
    )
    return True


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="mode", required=True)
    b = s.add_parser("plan")
    for k in ["project", "nonce", "start"]:
        b.add_argument(k)
    q = s.add_parser("quota")
    q.add_argument("region", type=Path)
    q.add_argument("project", type=Path)
    for mode in ("backup", "verify"):
        v = s.add_parser(mode)
        v.add_argument("role", choices=ROLES)
        v.add_argument("plan", type=Path)
        if mode == "verify":
            v.add_argument("vm", type=Path)
        v.add_argument("tasks", type=Path)
        v.add_argument("queue", type=Path)
    a = p.parse_args()

    def load(path):
        return json.loads(path.read_bytes())

    if a.mode == "plan":
        print(json.dumps(plan(a.project, a.nonce, from_utc(a.start)), indent=2))
    elif a.mode == "quota":
        print(json.dumps(quota(load(a.region), load(a.project)), indent=2))
    elif a.mode == "backup":
        print(verify_backup(load(a.plan), a.role, load(a.tasks), load(a.queue)))
    else:
        print(verify(load(a.plan), load(a.vm), a.role, load(a.tasks), load(a.queue)))
