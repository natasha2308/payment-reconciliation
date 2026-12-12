"""Loads the files into SQLite, finds where money leaks, and builds docs/sample-report.html."""
import csv, json, sqlite3
from datetime import date, timedelta

AS_OF = date(2026, 12, 11)
db = sqlite3.connect(":memory:")
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE txn (id TEXT PRIMARY KEY, type TEXT, method TEXT, created TEXT, amount INT,
                  fee INT, tax INT, settled TEXT, utr TEXT);
CREATE TABLE bank (bank_txn_id TEXT PRIMARY KEY, utr TEXT, credited_on TEXT, amount INT);
CREATE TABLE contract (method TEXT PRIMARY KEY, fee_bps INT, settle_days INT);
""")

def load(table, path):
    # The primary key means importing the same file twice can't count anything twice
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            db.execute(f"INSERT OR IGNORE INTO {table} VALUES ({','.join('?'*len(r))})", list(r.values()))

for table, path in [("txn", "data/transactions.csv"), ("bank", "data/bank.csv"), ("contract", "data/contract.csv")]:
    load(table, path)
    load(table, path)

db.executescript("""
CREATE VIEW checked AS            -- what the contract says each payment should have cost
SELECT t.*, c.fee_bps, c.settle_days,
       (t.amount*c.fee_bps+5000)/10000 AS due_fee,
       (((t.amount*c.fee_bps+5000)/10000)*18+50)/100 AS due_tax
FROM txn t JOIN contract c USING (method) WHERE t.type='payment';

CREATE VIEW payouts AS            -- many orders to one bank credit, joined on the UTR
SELECT s.utr, s.expected, COALESCE(b.got,0) AS received, s.orders, s.settled
FROM (SELECT utr, MIN(settled) AS settled, COUNT(*) AS orders,
             SUM(CASE WHEN type='payment' THEN amount-fee-tax ELSE -amount END) AS expected
      FROM txn WHERE utr<>'' GROUP BY utr) s
LEFT JOIN (SELECT utr, SUM(amount) AS got FROM bank GROUP BY utr) b USING (utr);
""")
one = lambda sql: db.execute(sql).fetchone()[0] or 0
many = lambda sql: [dict(r) for r in db.execute(sql)]

def workdays(a, b):
    return sum((a + timedelta(i)).weekday() < 5 for i in range(1, (b - a).days + 1))

bridge = {
    "collected": one("SELECT SUM(amount) FROM checked"),
    "unsettled": one("SELECT SUM(amount) FROM checked WHERE utr=''"),
    "fee": one("SELECT SUM(due_fee+due_tax) FROM checked WHERE utr<>''"),
    "overcharge": one("SELECT SUM(fee+tax-due_fee-due_tax) FROM checked WHERE utr<>''"),
    "refunds": one("SELECT SUM(amount) FROM txn WHERE type='refund' AND utr<>''"),
    "payout_gap": one("SELECT SUM(expected-received) FROM payouts"),
    "received": one("SELECT SUM(amount) FROM bank"),
}
assert (bridge["collected"] - sum(bridge[k] for k in
        ("unsettled", "fee", "overcharge", "refunds", "payout_gap"))) == bridge["received"], "Totals don't tie out"

methods = many("""SELECT method, COUNT(*) n, SUM(amount) collected, fee_bps, settle_days,
    SUM(CASE WHEN utr<>'' THEN fee ELSE 0 END) charged,
    SUM(CASE WHEN utr<>'' THEN amount ELSE 0 END) settled_amount,
    SUM(CASE WHEN utr<>'' THEN fee+tax-due_fee-due_tax ELSE 0 END) overcharge
    FROM checked GROUP BY method ORDER BY collected DESC""")
for m in methods:
    paid = many(f"SELECT created, settled, settle_days FROM checked WHERE utr<>'' AND method='{m['method']}'")
    late = [workdays(date.fromisoformat(r["created"]), date.fromisoformat(r["settled"])) > r["settle_days"] for r in paid]
    m["late_pct"] = round(100 * sum(late) / len(late))

ages = {"Up to 14 days": 0, "15 to 28 days": 0, "Over 28 days": 0}
unsettled = many("SELECT id, method, created, amount FROM checked WHERE utr='' ORDER BY created")
for r in unsettled:
    r["age"] = (AS_OF - date.fromisoformat(r["created"])).days
    ages["Up to 14 days" if r["age"] <= 14 else "15 to 28 days" if r["age"] <= 28 else "Over 28 days"] += r["amount"]

data = {"bridge": bridge, "methods": methods, "ages": ages, "unsettled": unsettled,
        "payouts": many("SELECT * FROM payouts WHERE expected<>received ORDER BY expected-received DESC"),
        "over_since": one("SELECT MIN(created) FROM checked WHERE utr<>'' AND fee>due_fee"),
        "over_count": one("SELECT COUNT(*) FROM checked WHERE utr<>'' AND fee>due_fee")}
with open("page.html", encoding="utf-8") as f:
    page = f.read().replace("/*DATA*/", json.dumps(data))
with open("docs/sample-report.html", "w", encoding="utf-8") as f:
    f.write(page)
print({k: v / 100 for k, v in bridge.items()})
print("overcharge since", data["over_since"], data["over_count"], "| late %", {m["method"]: m["late_pct"] for m in methods})
print("unsettled", len(unsettled), "| bad payouts", [(p["utr"], (p["expected"]-p["received"])/100) for p in data["payouts"]], ages)
