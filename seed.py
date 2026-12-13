"""Example kirana accounts. Dates are given as days before today, so the ageing always looks alive."""
import csv, os, random

ITEMS = [("Atta 10 kg", 46000), ("Rice 5 kg", 38000), ("Cooking oil 1 L", 17500), ("Milk and curd", 6800),
         ("Sugar 2 kg", 9200), ("Toor dal 1 kg", 15500), ("Soap and shampoo", 12400), ("Biscuits and snacks", 5400),
         ("Tea and coffee", 21000), ("Vegetables", 7800), ("Eggs and bread", 8600), ("Spices", 9800)]


def build(seed=7):
    r = random.Random(seed)
    # name, phone, limit (paise), purchases (count), spread in days, share of the bill they have paid
    profiles = [
        ("Sharma ji", "9830012345", 500000, 14, 70, 0.55),
        ("Mrs Banerjee", "9830023456", 300000, 10, 45, 1.00),
        ("Rakesh Pandey", "9830034567", 150000, 18, 85, 0.25),
        ("Anita Das", "9830045678", 200000, 9, 20, 0.80),
        ("Sunil Mondal", "9830056789", 250000, 12, 60, 0.45),
        ("Mehta Uncle", "9830067890", 600000, 7, 12, 0.60),
        ("Farida Begum", "9830078901", 150000, 8, 50, 1.20),
        ("Tapan Ghosh", "9830089012", 300000, 6, 9, 0.0),
    ]
    customers, entries, eid = [], [], 1
    for cid, (name, phone, limit, n, spread, share) in enumerate(profiles, 1):
        customers.append({"id": cid, "name": name, "phone": phone, "limit": limit})
        total = 0
        for _ in range(n):
            item, base = r.choice(ITEMS)
            amt = int(base * r.uniform(0.7, 1.6) / 100) * 100
            total += amt
            entries.append({"id": eid, "customer_id": cid, "type": "purchase", "days_ago": r.randint(1, spread), "amount": amt, "note": item, "mode": ""})
            eid += 1
        to_pay = int(total * share / 100) * 100
        k = 3 if share < 1 else 2
        for i in range(k):
            part = to_pay // k if i < k - 1 else to_pay - (to_pay // k) * (k - 1)
            if part <= 0:
                continue
            entries.append({"id": eid, "customer_id": cid, "type": "payment", "days_ago": max(1, spread - 12 - i * (spread // (k + 1))), "amount": part, "note": "", "mode": r.choice(["Cash", "UPI direct to bank", "UPI direct to bank"])})
            eid += 1
    # online payments through the gateway. Some are real rows from the example gateway report (so they match),
    # some are planted: recorded in the khata but never seen by the gateway.
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "transactions.csv")
    if os.path.exists(path):
        rows = [x for x in csv.DictReader(open(path)) if x["type"] == "payment"]
        from collections import Counter
        cnt = Counter((x["method"], int(x["amount"])) for x in rows)
        pool = [x for x in rows if x["method"] in ("UPI", "Card") and x["utr"] and 30000 <= int(x["amount"]) <= 55000 and cnt[(x["method"], int(x["amount"]))] == 1]
        r2 = random.Random(21); r2.shuffle(pool)
        bal = {}
        for e in entries:
            bal[e["customer_id"]] = bal.get(e["customer_id"], 0) + (e["amount"] if e["type"] == "purchase" else -e["amount"])
        want = {1: 1, 3: 3, 5: 1}
        for cid, n in want.items():
            for x in pool:
                if n == 0:
                    break
                if x.get("_used") or bal[cid] - int(x["amount"]) < 30000:
                    continue
                x["_used"] = True; n -= 1; bal[cid] -= int(x["amount"])
                entries.append({"id": eid, "customer_id": cid, "type": "payment", "date": x["created"], "amount": int(x["amount"]),
                                "note": "", "mode": x["method"] + " via gateway"}); eid += 1
        for cid, amt, mode, when in ((5, 41100, "UPI via gateway", {"date": "2026-11-18"}), (1, 30100, "UPI via gateway", {"date": "2026-11-27"}), (8, 45000, "UPI via gateway", {"days_ago": 3})):
            entries.append({"id": eid, "customer_id": cid, "type": "payment", "amount": amt, "note": "", "mode": mode, **when}); eid += 1
    # a bill typed in twice by mistake, then reversed. The history keeps both, the balance ignores both.
    entries.append({"id": eid, "customer_id": 4, "type": "purchase", "days_ago": 2, "amount": 5400, "note": "Biscuits and snacks", "mode": ""}); dup = eid; eid += 1
    entries.append({"id": eid, "customer_id": 4, "type": "reversal", "days_ago": 1, "amount": 5400, "note": "Entered twice by mistake", "mode": "", "reverses": dup}); eid += 1
    return {"customers": customers, "entries": entries}


if __name__ == "__main__":
    import json
    print(json.dumps(build())[:300])
