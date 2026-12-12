"""Makes sample settlement data shaped like a gateway recon report, with problems planted."""
import csv, random
from datetime import date, timedelta
random.seed(7)

# Example contract: fee rate in basis points and promised working days (assumed, not any real gateway's)
CONTRACT = {"UPI": (0, 1), "Card": (200, 2), "Netbanking": (180, 2), "Wallet": (210, 2)}

def add_workdays(d, n):
    while n:
        d += timedelta(days=1)
        if d.weekday() < 5: n -= 1
    return d

def charge(amount, bps):
    fee = (amount * bps + 5000) // 10000
    return fee, (fee * 18 + 50) // 100          # 18% GST on the fee

rows = []
for i in range(1, 1501):
    method = random.choices(list(CONTRACT), [50, 28, 14, 8])[0]
    paid = date(2026, 11, 1) + timedelta(days=random.randrange(30))
    amount = random.randrange(299, 6000) * 100
    bps, days = CONTRACT[method]
    if method == "Card" and paid >= date(2026, 11, 16): bps = 236        # planted: rate quietly raised
    if method == "Netbanking" and random.random() < .4: days += 3        # planted: slow settlements
    fee, tax = charge(amount, bps)
    rows.append(dict(id=f"pay_{i:05d}", type="payment", method=method, created=paid, amount=amount,
                     fee=fee, tax=tax, settled=add_workdays(paid, days)))

for p in random.sample(rows, 22):               # planted: captured but never settled
    p.update(settled=None, fee=0, tax=0)
done = [p for p in rows if p["settled"] and p["created"] < date(2026, 11, 20)]
for n, p in enumerate(random.sample(done, 35), 1):
    when = add_workdays(p["settled"], random.randint(3, 6))
    rows.append(dict(id=f"rfnd_{n:04d}", type="refund", method=p["method"], created=when,
                     amount=p["amount"], fee=0, tax=0, settled=when))

batches = {}
for r in rows:
    if r["settled"]:
        r["utr"] = f"UTR{r['settled']:%m%d}"
        net = r["amount"] - r["fee"] - r["tax"] if r["type"] == "payment" else -r["amount"]
        batches[r["utr"]] = batches.get(r["utr"], 0) + net
    else:
        r["utr"] = ""

utrs = sorted(batches)
bank = []
for n, u in enumerate(utrs, 1):
    if u == utrs[-4]: continue                  # planted: a whole payout never reaches the bank
    credit = batches[u] - (125000 if u == utrs[9] else 0)               # planted: short payout
    bank.append([f"BNK{n:03d}", u, f"2026-{u[3:5]}-{u[5:]}", credit])

with open("data/transactions.csv", "w", newline="") as f:
    w = csv.DictWriter(f, ["id","type","method","created","amount","fee","tax","settled","utr"])
    w.writeheader(); w.writerows(rows)
with open("data/bank.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["bank_txn_id","utr","credited_on","amount"]); w.writerows(bank)
with open("data/contract.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["method","fee_bps","settle_days"])
    w.writerows([m, *v] for m, v in CONTRACT.items())
