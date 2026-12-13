"""Khata (credit ledger) logic. Money is whole paise. Dates are ISO strings (YYYY-MM-DD).

A customer's balance is never stored. It is always purchases minus payments, so it
cannot drift out of step. Payments settle the oldest purchases first, and that split
is worked out each time from the entries, so editing or deleting an entry stays correct.
"""
from datetime import date

OVERDUE_DAYS = 30


def days_between(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def allocate(entries, today, limit=0):
    """entries: dicts with id, type ('purchase' or 'payment'), date, amount. Returns the account state."""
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
