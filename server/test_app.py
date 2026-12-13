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


def test_deleting_an_entry_recomputes():
    cid = c.post("/api/customers", json={"name": "Del"}).json()["id"]
    c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": D(3), "amount": 10000})
    pid = c.post("/api/entries", json={"customer_id": cid, "type": "payment", "date": D(1), "amount": 10000}).json()["id"]
    assert c.get(f"/api/customers/{cid}/statement").json()["balance"] == 0
    c.delete(f"/api/entries/{pid}")
    assert c.get(f"/api/customers/{cid}/statement").json()["balance"] == 10000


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
