"""Browser checks for undo, WhatsApp, CSV import and the JS/Python ledger agreement. Run: python3 tests/test_khata_ui.py"""
import os, random, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import ledger
from playwright.sync_api import sync_playwright

PAGE = "file://" + os.path.join(ROOT, "docs", "index.html")
CSV = "Customer Name,Mobile,Credit Limit,Amount Due,Since\nOld Ram,98300 11111,\"₹5,000\",\"1,250.50\",20/11/2026\nSita Devi,+91 98300 22222,,,\nSharma ji,9830012345,,,\n,9999999999,,,\nBad Limit,123,abc,,\nFuture Fan,,,100,2031-01-01\nOld Ram,98300 11111,,,\n"


def check(ok, what):
    print(("PASS  " if ok else "FAIL  ") + what)
    if not ok:
        check.bad += 1
check.bad = 0

r = random.Random(9)
cases = []
for _ in range(500):
    es = [{"id": i, "type": r.choice(["purchase", "purchase", "payment"]), "date": f"2026-11-{r.randint(1, 28):02d}", "amount": r.choice([500, 700, 900, 1100]), "note": "", "mode": "", "reverses": None} for i in range(1, r.randint(0, 14) + 1)]
    for e in list(es):
        if r.random() < .25:
            es.append({"id": len(es) + 1, "type": "reversal", "date": "2026-12-01", "amount": e["amount"], "note": "x", "mode": "", "reverses": e["id"]})
    r.shuffle(es)
    cases.append(es)

with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
    csv = os.path.join(tmp, "c.csv"); open(csv, "w", encoding="utf-8").write(CSV)
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(PAGE); pg.evaluate("localStorage.clear()"); pg.reload(); pg.wait_for_timeout(600)
    got = pg.evaluate("cs=>cs.map(es=>{const a=KHATA.allocate(es,'2026-12-14',0);return [a.balance,a.advance,a.bought,a.paid,a.oldest,a.purchases.map(p=>[p.id,p.remaining])]})", cases)
    bad = 0
    for es, g in zip(cases, got):
        w = ledger.allocate(es, "2026-12-14", 0)
        bad += [w["balance"], w["advance"], w["bought"], w["paid"], w["oldest_days"], [[x["id"], x["remaining"]] for x in w["purchases"]]] != g
    check(bad == 0, f"JS and Python agree on 500 random accounts with reversals ({bad} differ)")
    pg.click("#tab-k"); pg.wait_for_timeout(400)
    pg.click("#kh-list tbody tr:first-child"); pg.wait_for_timeout(300)
    before = pg.inner_text(".kbal")
    pg.once("dialog", lambda d: d.accept("typed twice"))
    pg.click("#kh-detail [data-rev]"); pg.wait_for_timeout(400)
    after = pg.inner_text(".kbal")
    check(before != after and "was undone" in pg.text_content("#kh-detail"), "Undo changes the balance and is listed under Corrections")
    n = pg.evaluate("JSON.parse(localStorage.getItem('kh-data')).entries.length")
    check(n == 114, f"the undone entry is kept in the history ({n} entries)")
    pg.evaluate("window.open=u=>{window.__u=u}")
    pg.click("#k-wa"); pg.wait_for_timeout(200)
    u = pg.evaluate("window.__u")
    check(u.startswith("https://wa.me/919830034567?text=Hi%20Rakesh"), "WhatsApp link has the +91 number and the message")
    pg.set_input_files("#imp-file", csv); pg.wait_for_timeout(500)
    msg = pg.text_content("#imp-msg")
    check(msg.startswith("Added 2 customers, with ₹1,250.50 owed") and "Skipped 5" in msg, "CSV import adds 2, skips the 5 bad or duplicate rows")
    d = pg.evaluate("JSON.parse(localStorage.getItem('kh-data'))")
    ram = [c for c in d["customers"] if c["name"] == "Old Ram"][0]
    es = [e for e in d["entries"] if e["customer_id"] == ram["id"]]
    check(ram["limit"] == 500000 and len(es) == 1 and es[0]["amount"] == 125050 and es[0]["date"] == "2026-11-20", "opening balance and limit are read correctly")
    pg.set_input_files("#imp-file", csv); pg.wait_for_timeout(500)
    check(pg.text_content("#imp-msg").startswith("Nothing to add"), "importing the same file again adds nothing")
    check(not errs, "no page errors")
    b.close()
sys.exit(1 if check.bad else 0)
