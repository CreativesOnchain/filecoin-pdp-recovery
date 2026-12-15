"""Use an existing authenticated HTTPS session inside a private lab guest."""

import http.cookiejar
import json
import os
from pathlib import Path
import ssl
import urllib.request


def invoke(payload):
    allowed = {"Version", "PDPDataSetList", "ClusterMachines", "Cordon", "Uncordon"}
    if payload["method"] not in {"CurioWeb." + m for m in allowed}:
        raise ValueError("unexpected RPC")
    if payload["method"] in ("CurioWeb.Cordon", "CurioWeb.Uncordon") and (
        os.environ.get("LAB_ROLE") != "target"
        or os.environ.get("OWN_CALIBRATION_LAB") != "approved"
    ):
        raise ValueError("target only")
    session = Path(os.environ["SKIFF_SESSION_DIR"])
    jar = http.cookiejar.MozillaCookieJar(str(session / "session"))
    jar.load(ignore_discard=True)
    context = ssl.create_default_context(cafile=str(session / "loopback.crt"))
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
        urllib.request.HTTPCookieProcessor(jar),
    )
    req = urllib.request.Request(
        "https://127.0.0.1:4701/api/webrpc/v0",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with opener.open(req, timeout=15) as response:
        return json.load(response)
