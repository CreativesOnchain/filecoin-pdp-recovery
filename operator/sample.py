"""Read only capacity and chain telemetry in the isolated Calibration guest."""

import datetime
import http.cookiejar
import json
import os
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path


def out(*args):
    return (
        subprocess.check_output(args, timeout=16, stderr=subprocess.DEVNULL)
        .decode()
        .strip()
    )


def rpc(url, method):
    payload = dict(jsonrpc="2.0", id=1, method=method, params=[])
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=12) as res:
        return json.load(res)["result"]


def version():
    """Use an existing authenticated session without modifying admin configuration."""
    session = Path(os.environ["SKIFF_SESSION_DIR"])
    jar = http.cookiejar.MozillaCookieJar(str(session / "session"))
    jar.load(ignore_discard=True)
    context = ssl.create_default_context(cafile=str(session / "loopback.crt"))
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
        urllib.request.HTTPCookieProcessor(jar),
    )
    payload = dict(jsonrpc="2.0", id=1, method="CurioWeb.Version", params=[])
    request = urllib.request.Request(
        "https://127.0.0.1:4701/api/webrpc/v0",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with opener.open(request, timeout=15) as response:
        return json.load(response)["result"]


def sample():
    r = {
        "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"
        ),
        "role": os.uname().nodename.split("-")[-1],
    }
    dev = out("ip", "-4", "route", "show", "default").split("dev ")[1].split()[0]
    r["shaped"] = "rate 800Kbit" in out("tc", "qdisc", "show", "dev", dev)
    r["tx"] = int(Path("/sys/class/net/" + dev + "/statistics/tx_bytes").read_text())
    r["rx"] = int(Path("/sys/class/net/" + dev + "/statistics/rx_bytes").read_text())
    r["load1"] = os.getloadavg()[0]
    for m in Path("/proc/meminfo").read_text().splitlines():
        k, v = m.split(":", 1)
        if k in ("MemAvailable", "SwapTotal", "SwapFree"):
            r[k + "KiB"] = int(v.split()[0])
    for k, p in [("boot", "/"), ("pieces", "/mnt/pdp-pieces")]:
        v = os.statvfs(p)
        r[k + "_free"] = v.f_bavail * v.f_frsize if os.path.ismount(p) else 0
    r["services"] = {}
    try:
        for c in ("skiff-forest", "skiff-yugabyte", "skiff"):
            meta = json.loads(out("docker", "inspect", c))[0]
            s = meta["State"]
            r["services"][c] = dict(
                id=meta["Id"],
                image=meta["Image"],
                start=s["StartedAt"],
                status=s["Status"],
                oom=s["OOMKilled"],
                restarts=meta["RestartCount"],
                health=s.get("Health", {}).get("Status"),
            )
            if c == "skiff-forest":
                ip = next(iter(meta["NetworkSettings"]["Networks"].values()))[
                    "IPAddress"
                ]
        url = "http://" + ip + ":2345/rpc/v1"
        h = rpc(url, "Filecoin.ChainHead")
        r["epoch"] = h["Height"]
        r["lag_seconds"] = int(time.time()) - int(h["Blocks"][0]["Timestamp"])
        r["network"] = rpc(url, "Filecoin.StateNetworkName")
        r["skiff"] = version()
    except Exception as e:
        r["error"] = type(e).__name__
    return r


if __name__ == "__main__":
    print(json.dumps(sample(), separators=(",", ":")))
