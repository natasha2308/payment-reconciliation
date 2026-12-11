"""Puts the reconciliation results into docs/index.html. Run after reconcile.py."""
import csv
import json

def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))

gateway = {r["ref"]: {"paid": r["paid_on"], "amount": int(r["amount_paise"]),
                      "fee": int(r["fee_paise"]), "status": r["status"]}
           for r in read("data/gateway.csv")}
bank = {}
for r in read("data/bank.csv"):
    bank.setdefault(r["ref"], []).append({"on": r["credited_on"], "amount": int(r["amount_paise"])})

order = ["Missing in bank", "Duplicate credit", "Unknown credit", "Wrong amount",
         "Late settlement", "Failed payment but money received"]
items = [{"ref": r["ref"], "issue": r["issue"], "amount": round(float(r["amount_rs"]) * 100),
          "paid": gateway.get(r["ref"], {}).get("paid"),
          "gateway": gateway.get(r["ref"]), "bank": bank.get(r["ref"], [])}
         for r in read("output/exceptions.csv")]
items.sort(key=lambda x: (order.index(x["issue"]), -x["amount"]))

def total(issue):
    return sum(x["amount"] for x in items if x["issue"] == issue)

bridge = {
    "expected": sum(g["amount"] - g["fee"] for g in gateway.values() if g["status"] == "success"),
    "received": sum(c["amount"] for rows in bank.values() for c in rows),
    "missing": total("Missing in bank"), "short": total("Wrong amount"),
    "duplicate": total("Duplicate credit"), "unknown": total("Unknown credit"),
}
# The bridge must add up exactly, otherwise something was missed
assert (bridge["expected"] - bridge["missing"] - bridge["short"]
        + bridge["duplicate"] + bridge["unknown"]) == bridge["received"], "Totals don't tie out"

with open("template.html", encoding="utf-8") as f:
    page = f.read().replace("/*DATA*/", json.dumps({"bridge": bridge, "items": items}))
with open("docs/index.html", "w", encoding="utf-8") as f:
    f.write(page)
print("Built docs/index.html")
