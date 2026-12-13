"""Builds docs/index.html (the upload tool) with the sample data inside it. Run after generate.py."""
import csv, io, json
import seed

def rupees(path, money):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in money:
            r[k] = f"{int(r[k]) / 100:.2f}"
    out = io.StringIO()
    w = csv.DictWriter(out, list(rows[0]))
    w.writeheader(); w.writerows(rows)
    return out.getvalue()

with open("data/contract.csv", newline="") as f:
    terms = {r["method"]: [f"{int(r['fee_bps']) / 100:.2f}", int(r["settle_days"])] for r in csv.DictReader(f)}
sample = {"tx": rupees("data/transactions.csv", ["amount", "fee", "tax"]),
          "bk": rupees("data/bank.csv", ["amount"]), "terms": terms}
with open("app.html", encoding="utf-8") as f:
    page = f.read().replace("/*SAMPLE*/", json.dumps(sample)).replace("/*KSEED*/", json.dumps(seed.build()))
with open("docs/index.html", "w", encoding="utf-8") as f:
    f.write(page)
print("Built docs/index.html")
