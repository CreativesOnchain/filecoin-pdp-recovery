"""Reconcile actual verifier events, FWSS periods, registry identities and Filecoin Pay state."""

from pdp.chain import NETWORKS, PROOF, MOVE, SETTLE, check, words, read, header, prefetch


def address(value):
    check(0 < value < 2**160, "invalid address")
    return f"0x{value:040x}"


def block(c, h):
    b = c.many([header(h)])[0]
    check(int(b["number"], 16) == h and words(b["hash"], 1)[0] > 0, "block mismatch")
    return b


def accepted(c, net, log, minimum):
    t = log["topics"]
    kind = {PROOF: "proof", MOVE: "retarget", SETTLE: "settlement"}[t[0]]
    check(
        len(t) == (4 if t[0] == MOVE else 2)
        and log["removed"] is False
        and log["address"].lower() == NETWORKS[net][(PROOF, MOVE, SETTLE).index(t[0])],
        "wrong event source, shape or removed log",
    )
    ident = words(t[1], 1)[0]
    h, idx, li = (int(log[k], 16) for k in ("blockNumber", "transactionIndex", "logIndex"))
    tx = log["transactionHash"]
    check(words(tx, 1)[0] > 0 and min(h, idx, li) >= 0, "bad event coordinates")
    b = block(c, h)
    r = c.get("eth_getTransactionReceipt", tx)
    check(
        b["hash"] == log["blockHash"]
        and b["transactions"][idx] == tx
        and int(r["status"], 16) == 1
        and r["logs"].count(log) == 1
        and all(
            r[k] == log[k]
            for k in ("transactionHash", "transactionIndex", "blockNumber", "blockHash")
        ),
        f"receipt or canonical block mismatch for {tx}",
    )
    e = dict(
        kind=kind,
        epoch=h,
        tx_index=idx,
        log_index=li,
        tx=tx,
        block_hash=b["hash"],
        timestamp=int(b["timestamp"], 16),
    )
    if kind == "proof":
        w = words(log["data"])
        check(
            w[0] == 32 and w[1] >= minimum > 0 and len(w) == 2 + 2 * w[1],
            "malformed proof challenges",
        )
        e.update(dataset=ident, challenges=w[1])
    elif kind == "retarget":
        old, new, cache_old, cache_new = words(log["data"], 4)
        check(old > 0 and new > 0 and old != new, "invalid retarget")
        e.update(
            dataset=ident,
            previous=old,
            rail=new,
            cache_old=cache_old,
            cache_new=cache_new,
            from_payee=address(words(t[2], 1)[0]),
            to_payee=address(words(t[3], 1)[0]),
        )
    else:
        gross, net_pay, commission, fee, through = words(log["data"], 5)
        check(net_pay + commission + fee == gross and 0 < through <= h, "invalid settlement")
        e.update(
            rail=ident,
            gross=str(gross),
            net=str(net_pay),
            commission=str(commission),
            network_fee=str(fee),
            through=through,
        )
    return e


def state(c, net, i, h):
    def get(name, *args):
        return read(c, net, h, name, *args)

    d = get("dataset", i)
    check(
        d[12] == i and d[0] > 0 and d[9] > 0 and get("mapping", d[0]) == [i],
        f"dataset or reverse mapping mismatch for {i}",
    )
    check(
        d[8] == 0
        and get("live", i) == [1]
        and get("leaves", i)[0] > 0
        and address(get("listener", i)[0]) == NETWORKS[net][1],
        f"lifecycle/listener review for {i}",
    )
    reg = get("provider", d[9])
    check(reg[:3] == [32, d[9], 64] and reg[7] in (0, 1), "unknown registry layout")
    return dict(
        epoch=h,
        dataset=i,
        provider=d[9],
        creation_worker=address(d[5]),
        worker=address(reg[3]),
        registered_payee=address(reg[4]),
        active=bool(reg[7]),
        payer=address(d[3]),
        rail=d[0],
        payee=address(d[4]),
        activation=get("activation", i)[0],
    )


def rail_state(c, net, h, rail, payer, payee):
    v = read(c, net, h, "rail", rail)
    check(
        address(v[1]) == payer
        and address(v[2]) == payee
        and address(v[3]) == address(v[4]) == NETWORKS[net][1]
        and v[8] <= h,
        f"rail association or cursor invalid for {rail}",
    )
    return dict(
        epoch=h,
        rail=rail,
        payee=payee,
        token=address(v[0]),
        rate=str(v[5]),
        settled_through=v[8],
        end=v[9],
        maps_to=read(c, net, h, "mapping", rail)[0],
    )


def position(e):
    return e["epoch"], e["tx_index"], e["log_index"]


def classify(bit, deadline, as_of, proof, full_window=True):
    check(bit in (0, 1, None), "invalid proven bit")
    if bit is None or (proof and not bit):
        return "MISSING", "UNKNOWN"
    if bit:
        return ("SUCCESS" if proof else "MISSING"), "PROVEN"
    if deadline >= as_of:
        return "PENDING", "PENDING"
    return ("OVERDUE" if full_window else "MISSING"), "FAULTED"


def periods(c, net, d, start, stop, length, window, proofs, rails):
    a, i = d["activation"], d["dataset"]
    index = {}
    for p in proofs:
        j = (p["epoch"] - a - 1) // length
        check(
            j not in index and p["epoch"] >= a + (j + 1) * length - window,
            f"duplicate or out of window proof for {i}",
        )
        index[j] = p
    rows = []
    for j in range((start - a - 1) // length, (stop - a - 1) // length + 1):
        end = a + (j + 1) * length
        p = index.get(j)
        bit = read(c, net, stop, "proven", i, j)[0]
        status, service = classify(bit, end, stop, p, start <= end - window)
        # Intersect each rail's rate interval (left, right] with the observation.
        # New rails are initialized through their creation block, with no payout.
        segments = []
        for r in rails:
            left = max(end - length, r["after"], start - 1)
            right = min(end, r["through"], stop)
            if left >= right:
                continue
            cursor = r["final"]["settled_through"]
            segments.append(
                dict(
                    rail=r["rail"],
                    after=left,
                    through=right,
                    cursor_covers=cursor >= right,
                    status="COVERED"
                    if cursor >= right
                    else "PARTIAL"
                    if cursor > left
                    else "OUTSTANDING",
                )
            )
        rows.append(
            dict(
                dataset=i,
                period=j,
                after=end - length,
                window=end - window,
                deadline=end,
                proof=status,
                service=service,
                accepted=p["epoch"] if p else None,
                tx=p["tx"] if p else None,
                segments=segments,
            )
        )
    return rows


def analyze_set(c, net, i, start, stop, length, window, events):
    first, last = [state(c, net, i, h) for h in (start, stop)]
    check(
        first["activation"] == last["activation"] and first["payer"] == last["payer"],
        f"activation or payer changed for {i}",
    )
    moves = [e for e in events if e.get("dataset") == i and e["kind"] == "retarget"]
    proofs = [e.copy() for e in events if e.get("dataset") == i and e["kind"] == "proof"]
    rail = first["rail"]
    payee = first["payee"]
    after = start - 1
    rails = []
    for move in moves + [None]:
        end = move["epoch"] if move else stop
        final = rail_state(c, net, stop, rail, first["payer"], payee)
        check(final["maps_to"] == (0 if move else i), "old/current rail mapping mismatch")
        initial = rail_state(c, net, start, rail, first["payer"], payee) if not rails else None
        settlements = [e for e in events if e["kind"] == "settlement" and e["rail"] == rail]
        cursor = initial["settled_through"] if initial else after
        for s in settlements:
            check(
                s["epoch"] >= after
                and (s["through"] > cursor or s["epoch"] == start)
                and s["through"] <= final["settled_through"],
                "settlement cursor disagreement",
            )
            cursor = s["through"]
        rails.append(
            dict(
                rail=rail,
                after=after,
                through=end,
                initial=initial,
                final=final,
                settlement_events=settlements,
                cursor_reconciled=cursor == final["settled_through"],
            )
        )
        if move:
            check(
                move["previous"] == rail and move["from_payee"] == payee, "broken retarget history"
            )
            rail, payee, after = move["rail"], move["to_payee"], end
    check((rail, payee) == (last["rail"], last["payee"]), "unexplained change")
    for p in proofs:
        p["rail"] = first["rail"]
        for m in moves:
            if position(m) < position(p):
                p["rail"] = m["rail"]
    rows = periods(c, net, first, start, stop, length, window, proofs, rails)
    post = next((p for p in proofs if moves and position(p) > position(moves[-1])), None)
    return dict(
        dataset=i,
        initial=first,
        current=last,
        moves=moves,
        rails=rails,
        proofs=proofs,
        periods=rows,
        first_after_retarget=post,
        missed=sum(r["proof"] == "OVERDUE" for r in rows),
        missing=sum(r["proof"] == "MISSING" for r in rows),
    )


def audit(c, net, start, stop, ids):
    check(
        0 < start < stop
        and 0 < len(ids) <= 25
        and len(set(ids)) == len(ids)
        and all(type(i) is int and i > 0 for i in ids),
        "invalid interval or data sets",
    )
    logs = prefetch(c, net, start, stop, ids)
    for h in (start, stop):
        block(c, h)
    config = read(c, net, stop, "config")[:3]
    length, window, minimum = config
    check(
        0 < window < length and minimum > 0 and read(c, net, start, "config")[:3] == config,
        "period parameters changed",
    )
    events = sorted((accepted(c, net, e, minimum) for e in logs), key=position)
    check(len({position(e) for e in events}) == len(events), "duplicate log")
    sets = [analyze_set(c, net, i, start, stop, length, window, events) for i in ids]
    rails = [r["rail"] for s in sets for r in s["rails"]]
    check(len(set(rails)) == len(rails), "rail reused")
    return dict(
        chain=net,
        start=start,
        stop=stop,
        length=length,
        window=window,
        minimum_challenges=minimum,
        sets=sets,
    )
