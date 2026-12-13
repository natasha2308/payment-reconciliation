"""Logins and separate shops. Runs on SQLite by default, or on Postgres if DATABASE_URL is set."""
import os, sys, tempfile, uuid
os.environ.setdefault("KHATA_DB", os.path.join(tempfile.mkdtemp(), "h.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from server.app import app, make_token, read_token  # noqa: E402

c = TestClient(app)


@pytest.fixture(autouse=True)
def login_mode(monkeypatch):
    monkeypatch.setenv("REQUIRE_LOGIN", "1")
    monkeypatch.setenv("SECRET_KEY", "test-secret")


def account(pw="correct horse"):
    email = f"{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/signup", json={"email": email, "password": pw})
    assert r.status_code == 201
    return email, {"Authorization": "Bearer " + r.json()["token"]}


def test_config_tells_the_page_to_ask_for_a_login():
    assert c.get("/api/config").json()["login_required"] is True


def test_nothing_works_without_signing_in():
    assert c.get("/api/all").status_code == 401
    assert c.get("/api/all", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert c.post("/api/seed").status_code == 401


def test_signup_login_and_wrong_password():
    email, h = account()
    assert c.get("/api/health", headers=h).status_code == 200
    assert c.post("/api/login", json={"email": email.upper(), "password": "correct horse"}).status_code == 200
    assert c.post("/api/login", json={"email": email, "password": "wrong password"}).status_code == 401
    assert c.post("/api/signup", json={"email": email, "password": "another one 1"}).status_code == 409
    assert c.post("/api/signup", json={"email": "not-an-email", "password": "long enough pw"}).status_code == 422
    assert c.post("/api/signup", json={"email": "a@b.co", "password": "short"}).status_code == 422


def test_each_shop_sees_only_its_own_customers():
    _, a = account()
    _, b = account()
    cid = c.post("/api/customers", json={"name": "Only A"}, headers=a).json()["id"]
    c.post("/api/entries", json={"customer_id": cid, "type": "purchase", "date": "2026-11-01", "amount": 5000}, headers=a)
    assert [x["name"] for x in c.get("/api/all", headers=a).json()["customers"]] == ["Only A"]
    assert c.get("/api/all", headers=b).json()["customers"] == []
    # B cannot touch A's data by guessing ids
    assert c.get(f"/api/customers/{cid}/statement", headers=b).status_code == 404
    assert c.post("/api/entries", json={"customer_id": cid, "type": "payment", "date": "2026-11-02", "amount": 1}, headers=b).status_code == 404
    assert c.delete(f"/api/customers/{cid}", headers=b).status_code == 404
    eid = c.get("/api/all", headers=a).json()["entries"][0]["id"]
    assert c.post(f"/api/entries/{eid}/reverse", json={}, headers=b).status_code == 404
    # B seeding and wiping leaves A alone
    c.post("/api/seed", headers=b); c.delete("/api/all", headers=b)
    assert len(c.get("/api/all", headers=a).json()["customers"]) == 1


def test_two_shops_can_load_the_example_at_once():
    _, a = account()
    _, b = account()
    assert c.post("/api/seed", headers=a).json()["customers"] == 8
    assert c.post("/api/seed", headers=b).json()["customers"] == 8
    da, db = c.get("/api/all", headers=a).json(), c.get("/api/all", headers=b).json()
    assert len(da["customers"]) == len(db["customers"]) == 8
    assert {x["id"] for x in da["customers"]}.isdisjoint({x["id"] for x in db["customers"]})
    rev = [e for e in da["entries"] if e["type"] == "reversal"]
    assert len(rev) == 1 and any(e["id"] == rev[0]["reverses"] for e in da["entries"])


def test_tokens_expire_and_cannot_be_forged(monkeypatch):
    t = make_token(5)
    assert read_token(t) == 5
    assert read_token(t[:-2] + "00") is None
    monkeypatch.setenv("SECRET_KEY", "a different secret")
    assert read_token(t) is None
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.setattr("time.time", lambda: __import__("time").mktime((2100, 1, 1, 0, 0, 0, 0, 0, 0)))
    assert read_token(t) is None


def test_single_shop_mode_is_unchanged(monkeypatch):
    monkeypatch.delenv("REQUIRE_LOGIN")
    assert c.post("/api/signup", json={"email": "a@b.co", "password": "long enough pw"}).status_code == 400
    assert c.get("/api/config").json()["login_required"] is False
