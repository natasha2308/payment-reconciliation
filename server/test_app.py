import os, sys, tempfile
os.environ["KHATA_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi.testclient import TestClient  # noqa: E402
from server.app import app  # noqa: E402
import ledger  # noqa: E402

c = TestClient(app)
D = lambda n: __import__("datetime").date.today().replace().__sub__(__import__("datetime").timedelta(days=n)).isoformat()


def test_part_payment_clears_oldest_first():
    cid = c.post("/api/customers", json={"name": "Test", "limit": 500000}).json()["id"]
    for days, amt in ((40, 100000), (20, 150000), (5, 120000)):
        assert c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": D(days), "amount": amt}).status_code == 201
    c.post("/api/entries", json={"customer_id": cid, "type": "payment", "date": D(1), "amount": 200000, "mode": "UPI"})
    s = c.get(f"/api/customers/{cid}/statement").json()
    p = {x["amount"]: x for x in s["purchases"]}
    assert p[100000]["remaining"] == 0 and p[150000]["remaining"] == 50000 and p[120000]["remaining"] == 120000
    assert s["balance"] == 170000 and s["oldest_days"] == 20 and s["advance"] == 0


def test_overpayment_becomes_advance():
    cid = c.post("/api/customers", json={"name": "Adv"}).json()["id"]
    c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": D(3), "amount": 10000})
    c.post("/api/entries", json={"customer_id": cid, "type": "payment", "date": D(1), "amount": 25000})
    s = c.get(f"/api/customers/{cid}/statement").json()
    assert s["balance"] == 0 and s["advance"] == 15000


def test_reversing_an_entry_recomputes_and_keeps_history():
    cid = c.post("/api/customers", json={"name": "Rev"}).json()["id"]
    c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": D(3), "amount": 10000})
    pid = c.post("/api/entries", json={"customer_id": cid, "type": "payment", "date": D(1), "amount": 10000}).json()["id"]
    assert c.get(f"/api/customers/{cid}/statement").json()["balance"] == 0
    r = c.post(f"/api/entries/{pid}/reverse", json={"reason": "typed twice"})
    assert r.status_code == 201 and r.json()["reverses"] == pid
    s = c.get(f"/api/customers/{cid}/statement").json()
    assert s["balance"] == 10000 and s["payments"] == [] and len(s["corrections"]) == 1
    allrows = c.get("/api/all").json()["entries"]
    assert any(e["id"] == pid for e in allrows)                     # the original is still there
    assert c.post(f"/api/entries/{pid}/reverse", json={}).status_code == 409   # only once
    assert c.post(f"/api/entries/{r.json()['id']}/reverse", json={}).status_code == 400  # a correction cannot be reversed
    assert c.post("/api/entries/99999/reverse", json={}).status_code == 404
    assert c.delete(f"/api/entries/{pid}").status_code in (404, 405)  # entries can no longer be deleted


def test_import_adds_customers_and_opening_balance():
    c.delete("/api/all")
    r = c.post("/api/import", json={"customers": [{"name": "Old Ram", "phone": "9830000001", "limit": 100000, "opening": 25000, "opening_date": "2026-11-01"}, {"name": "No Debt"}]})
    assert r.status_code == 201 and r.json()["added"] == 2
    d = c.get("/api/all").json()
    assert len(d["customers"]) == 2 and len(d["entries"]) == 1 and d["entries"][0]["note"] == "Opening balance"
    assert c.post("/api/import", json={"customers": [{"name": " "}]}).status_code == 422


def test_rejects_bad_input():
    assert c.post("/api/customers", json={"name": "   "}).status_code == 422
    cid = c.post("/api/customers", json={"name": "X"}).json()["id"]
    assert c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": "2026-13-40", "amount": 5}).status_code == 422
    assert c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": D(1), "amount": -5}).status_code == 422
    assert c.post("/api/entries", json={"customer_id": cid, "type": "gift", "date": D(1), "amount": 5}).status_code == 422
    assert c.post("/api/entries", json={"customer_id": 9999, "type": "purchase", "date": D(1), "amount": 5}).status_code == 404


def test_seed_and_all():
    assert c.post("/api/seed").json()["customers"] == 8
    d = c.get("/api/all").json()
    assert len(d["customers"]) == 8 and len(d["entries"]) > 80


def test_api_key_when_set():
    os.environ["API_KEY"] = "secret"
    try:
        assert c.get("/api/all").status_code == 401
        assert c.get("/api/all", headers={"X-API-Key": "secret"}).status_code == 200
    finally:
        del os.environ["API_KEY"]


def test_statement_matches_ledger_module():
    c.post("/api/seed")
    d = c.get("/api/all").json()
    for cu in d["customers"]:
        es = [e for e in d["entries"] if e["customer_id"] == cu["id"]]
        want = ledger.allocate(es, __import__("datetime").date.today().isoformat(), cu["limit"])
        got = c.get(f"/api/customers/{cu['id']}/statement").json()
        assert got["balance"] == want["balance"] and got["oldest_days"] == want["oldest_days"]


def test_crosscheck_finds_and_flags_online_payments():
    import datetime
    c.delete("/api/all")
    cid = c.post("/api/customers", json={"name": "Online"}).json()["id"]
    c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": "2026-11-01", "amount": 900000})
    for day, amt, mode in (("2026-11-10", 50000, "UPI via gateway"), ("2026-11-12", 70000, "Card via gateway"), ("2026-11-15", 30000, "UPI direct to bank"), ("2026-12-20", 40000, "UPI via gateway")):
        c.post("/api/entries", json={"customer_id": cid, "type": "payment", "date": day, "amount": amt, "mode": mode})
    gw = [{"id": "pay_1", "date": "2026-11-11", "amount": 50000, "method": "UPI"},       # a day later, still matches
          {"id": "pay_2", "date": "2026-11-20", "amount": 70000, "method": "Card"},      # too far from the 12th
          {"id": "pay_3", "date": "2026-11-30", "amount": 1, "method": "UPI"}]
    r = c.post("/api/crosscheck", json={"gateway": gw}).json()
    st = {x["amount"]: x["status"] for x in r["results"]}
    assert st == {50000: "found", 70000: "missing", 40000: "outside"}   # direct-to-bank payments are not checked
    assert (r["found"], r["missing"], r["outside"]) == (1, 1, 1)


def test_one_gateway_payment_cannot_match_two_khata_payments():
    c.delete("/api/all")
    cid = c.post("/api/customers", json={"name": "Twice"}).json()["id"]
    for day in ("2026-11-10", "2026-11-11"):
        c.post("/api/entries", json={"customer_id": cid, "type": "payment", "date": day, "amount": 50000, "mode": "UPI via gateway"})
    gw = [{"id": "pay_1", "date": "2026-11-10", "amount": 50000, "method": "UPI"}, {"id": "pay_9", "date": "2026-11-30", "amount": 5, "method": "UPI"}]
    r = c.post("/api/crosscheck", json={"gateway": gw}).json()
    assert sorted(x["status"] for x in r["results"]) == ["found", "missing"]
