"""Turns the sample gateway and bank data into the shapes real exports have, so the page can be
tested against them. The correct answers are the same as for the sample, because the facts are the same."""
import csv, datetime as dt, os
HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(os.path.dirname(HERE), "data")
OUT = os.path.join(HERE, "fixtures")
os.makedirs(OUT, exist_ok=True)
tx = list(csv.DictReader(open(os.path.join(D, "transactions.csv"))))
bk = list(csv.DictReader(open(os.path.join(D, "bank.csv"))))
ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
unix = lambda d, hh=12: int(dt.datetime.fromisoformat(d).replace(hour=hh, tzinfo=ist).timestamp()) if d else ""
inr = lambda p: f"{int(p) / 100:.2f}"


def indian(p):
    s = f"{int(p) / 100:.2f}"; whole, frac = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2: parts.insert(0, head[-2:]); head = head[:-2]
        if head: parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return f"{whole}.{frac}"


# Razorpay API style: paise, unix timestamps, lower-case methods, extra row types
with open(os.path.join(OUT, "razorpay_recon.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["entity_id", "type", "debit", "credit", "amount", "currency", "fee", "tax", "on_hold", "settled", "settled_at", "created_at", "settlement_id", "settlement_utr", "order_id", "method", "description"])
    seen = set()
    for r in tx:
        a, fee, tax = int(r["amount"]), int(r["fee"]), int(r["tax"])
        done = bool(r["utr"])
        refund = r["type"] == "refund"
        w.writerow([r["id"], r["type"], a if refund else 0, 0 if refund else a - fee - tax, a, "INR", fee, tax, "false", "true" if done else "false",
                    unix(r["settled"]) if done else "", unix(r["created"]), ("setl_" + r["utr"]) if done else "", r["utr"], "order_" + r["id"][-5:], r["method"].lower(), ""])
        if done and r["utr"] not in seen:
            seen.add(r["utr"])
            w.writerow(["setl_" + r["utr"], "settlement", 0, 0, 0, "INR", 0, 0, "false", "true", unix(r["settled"]), unix(r["settled"]), "setl_" + r["utr"], r["utr"], "", "", "settlement line"])
    w.writerow(["adj_0001", "adjustment", 5000, 0, 5000, "INR", 0, 0, "false", "true", unix("2026-11-20"), unix("2026-11-19"), "setl_UTR1120", "UTR1120", "", "", "reserve adjustment"])

# Cashfree style: rupees, datetime strings, upper-case modes
modes = {"UPI": "UPI", "Card": "CREDIT_CARD", "Netbanking": "NET_BANKING", "Wallet": "WALLET"}
with open(os.path.join(OUT, "cashfree_recon.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Event Id", "Event Type", "Event Time", "Status", "Event Amount", "Settlement Date", "UTR", "Transaction Amount", "Transaction Service Charge", "Txn ST/GST", "Net Settlement Amount", "Payment Mode", "Customer Name"])
    for r in tx:
        a, fee, tax = int(r["amount"]), int(r["fee"]), int(r["tax"])
        refund = r["type"] == "refund"
        w.writerow([r["id"], "REFUND" if refund else "PAYMENT", r["created"] + " 14:22:10", "SUCCESS", inr(a), (r["settled"] + " 09:00:00") if r["settled"] else "", r["utr"], inr(a), inr(fee), inr(tax), inr(-a if refund else a - fee - tax), modes[r["method"]], "Customer"])

# A bank statement as banks export it: preamble, narration holds the UTR, separate debit and credit columns, dd/mm/yy dates, Indian commas
with open(os.path.join(OUT, "bank_statement.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Account Statement"]); w.writerow(["Account Name", "SHOP PRIVATE LIMITED"]); w.writerow(["Account No", "50100123456789"]); w.writerow([]); w.writerow([])
    w.writerow(["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"])
    bal = 1000000
    rows = []
    for r in bk:
        d = dt.date.fromisoformat(r["credited_on"])
        rows.append((d, f"NEFT CR-UTIB0000123-RAZORPAY SOFTWARE PRIVATE LIMITED-{r['utr']}-SETTLEMENT", r["utr"][-6:], "", int(r["amount"])))
    rows.append((dt.date(2026, 11, 9), "CASH DEPOSIT BRANCH 0042", "", "", 2500000))
    rows.append((dt.date(2026, 11, 14), "UPI-SUPPLIER PAYMENT-GROCERY", "", 1800000, ""))
    rows.append((dt.date(2026, 11, 22), "NEFT CR-SBIN0000456-CUSTOMER NAME-N326202611220001", "", "", 1500000))
    for d, nar, ref, wd, dep in sorted(rows, key=lambda x: x[0]):
        bal += (dep or 0) - (wd or 0)
        w.writerow([d.strftime("%d/%m/%y"), nar, ref, d.strftime("%d/%m/%y"), indian(wd) if wd else "", indian(dep) if dep else "", indian(bal)])
    w.writerow([]); w.writerow(["Statement Summary"]); w.writerow(["Opening Balance", "Closing Balance"])
print("fixtures written to", OUT)
