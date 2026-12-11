"""Creates fake gateway and bank files with known errors planted in them."""
import csv
import random
from datetime import date, timedelta

random.seed(42)
gateway, bank = [], []

# 1,000 payments in November 2026. Money is stored in paise to avoid rounding errors.
ids = list(range(1, 1001))
random.shuffle(ids)
failed = set(ids[:60])
good = ids[60:]
missing, short, late, duplicate = (set(good[0:12]), set(good[12:27]),
                                   set(good[27:47]), set(good[47:55]))

for i in range(1, 1001):
    ref = f"PAY{i:05d}"
    paid = date(2026, 11, 1) + timedelta(days=random.randrange(30))
    amount = random.randrange(199, 8000) * 100
    fee = round(amount * 0.02)
    status = "failed" if i in failed else "success"
    gateway.append([ref, paid.isoformat(), amount, fee, status])

    if i in failed or i in missing:
        continue
    net = amount - fee
    if i in short:
        net -= random.choice([5000, 10000, 15000])
    delay = random.randint(5, 9) if i in late else random.randint(1, 2)
    row = [ref, (paid + timedelta(days=delay)).isoformat(), net]
    bank.append(row)
    if i in duplicate:
        bank.append(row)

# Money in the bank that the gateway has no record of
for i in range(1, 6):
    bank.append([f"UNK{i:03d}", f"2026-11-{random.randint(5, 28):02d}",
                 random.randrange(500, 3000) * 100])
bank.sort(key=lambda r: r[1])

def save(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)

save("data/gateway.csv", ["ref", "paid_on", "amount_paise", "fee_paise", "status"], gateway)
save("data/bank.csv", ["ref", "credited_on", "amount_paise"], bank)
