"""Khata (credit ledger) logic. Money is whole paise. Dates are ISO strings (YYYY-MM-DD).

A customer's balance is never stored. It is always purchases minus payments, so it
cannot drift out of step. Payments settle the oldest purchases first, and that split
is worked out each time from the entries, so editing or deleting an entry stays correct.
"""
from datetime import date

OVERDUE_DAYS = 30


def days_between(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def effective(entries):
    """Entries that count. A 'reversal' entry points at an earlier entry (reverses=id). Both stay in the
    history, but neither counts towards the balance, as if the mistake had never been made."""
    undone = {e.get("reverses") for e in entries if e["type"] == "reversal"}
    return [e for e in entries if e["type"] in ("purchase", "payment") and e["id"] not in undone]


def allocate(entries, today, limit=0):
    """entries: dicts with id, type ('purchase', 'payment' or 'reversal'), date, amount. Returns the account state."""
    entries = effective(entries)
    ordered = sorted(entries, key=lambda e: (e["date"], e["id"]))
    pool = sum(e["amount"] for e in ordered if e["type"] == "payment")
    bought = sum(e["amount"] for e in ordered if e["type"] == "purchase")
    purchases = []
    for e in ordered:
        if e["type"] != "purchase":
            continue
        paid = min(e["amount"], pool)
        pool -= paid
        remaining = e["amount"] - paid
        purchases.append({"id": e["id"], "date": e["date"], "amount": e["amount"], "paid": paid,
                          "remaining": remaining, "note": e.get("note", ""),
                          "age": days_between(e["date"], today) if remaining > 0 else 0})
    paid_total = sum(e["amount"] for e in ordered if e["type"] == "payment")
    balance = bought - paid_total
    open_ages = [p["age"] for p in purchases if p["remaining"] > 0]
    oldest = max(open_ages) if open_ages else 0
    return {"purchases": purchases, "bought": bought, "paid": paid_total, "balance": max(balance, 0),
            "advance": max(-balance, 0), "oldest_days": oldest,
            "over_limit": bool(limit) and balance > limit,
            "overdue": oldest > OVERDUE_DAYS}


def ageing(purchases):
    """Outstanding money by how long it has been owed."""
    b = {"0-7": 0, "8-30": 0, "31+": 0}
    for p in purchases:
        if p["remaining"] <= 0:
            continue
        k = "0-7" if p["age"] <= 7 else "8-30" if p["age"] <= 30 else "31+"
        b[k] += p["remaining"]
    return b


def mode_family(mode):
    """Only payments recorded as going through the gateway are checked against its report."""
    m = (mode or "").lower()
    if "gateway" not in m:
        return None
    return "upi" if "upi" in m else "card" if "card" in m else None


def method_family(method):
    m = (method or "").lower()
    return "upi" if "upi" in m else "card" if any(k in m for k in ("card", "credit", "debit")) else None


def cross_check(entries, gateway, window=2):
    """Which online payments recorded in a khata can be found in the gateway report?

    entries: khata entries. gateway: dicts with id, date, amount, method (payments only).
    A gateway payment matches when the method family and amount are the same and the date is within
    `window` days. Each gateway payment is used once, closest date first. A payment with no match that is dated
    outside the report's first and last day is 'outside', because the report cannot say anything about it.
    Returns {entry id: 'found' | 'missing' | 'outside'} for the payments that are checked.
    """
    online = sorted((e for e in effective(entries) if e["type"] == "payment" and mode_family(e.get("mode"))), key=lambda e: (e["date"], e["id"]))
    if not gateway:
        return {}
    lo, hi = min(g["date"] for g in gateway), max(g["date"] for g in gateway)
    pool = {}
    for g in sorted(gateway, key=lambda g: (g["date"], str(g["id"]))):
        fam = method_family(g["method"])
        if fam:
            pool.setdefault((fam, g["amount"]), []).append(g)
    used, out = set(), {}
    for e in online:
        best = None
        for g in pool.get((mode_family(e["mode"]), e["amount"]), []):
            if id(g) in used:
                continue
            gap = abs(days_between(e["date"], g["date"]))
            if gap <= window and (best is None or gap < best[0]):
                best = (gap, g)
        if best:
            used.add(id(best[1])); out[e["id"]] = "found"
        elif e["date"] < lo or e["date"] > hi:
            out[e["id"]] = "outside"   # the report cannot say anything about these dates
        else:
            out[e["id"]] = "missing"
    return out
