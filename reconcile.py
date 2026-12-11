"""Loads both files into SQLite, runs the checks and writes the results."""
import csv
import sqlite3

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE gateway (ref TEXT PRIMARY KEY, paid_on TEXT, "
           "amount_paise INTEGER, fee_paise INTEGER, status TEXT)")
db.execute("CREATE TABLE bank (ref TEXT, credited_on TEXT, amount_paise INTEGER)")

for table in ("gateway", "bank"):
    with open(f"data/{table}.csv", newline="") as f:
        rows = csv.reader(f)
        header = next(rows)
        marks = ",".join("?" * len(header))
        db.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)

with open("queries.sql") as f:
    db.executescript(f.read())

with open("output/exceptions.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["ref", "issue", "amount_rs"])
    for ref, issue, paise in db.execute("SELECT * FROM exceptions ORDER BY issue, ref"):
        w.writerow([ref, issue, f"{paise / 100:.2f}"])

print(f"{'Issue':<36}{'Cases':>6}{'Amount (Rs)':>14}")
for issue, count, paise in db.execute(
        "SELECT issue, COUNT(*), SUM(at_risk_paise) FROM exceptions "
        "GROUP BY issue ORDER BY SUM(at_risk_paise) DESC"):
    print(f"{issue:<36}{count:>6}{paise / 100:>14,.2f}")
