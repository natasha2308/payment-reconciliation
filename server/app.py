"""Backend for the khata (regular customers) ledger and saved settlement checks.

Run:  uvicorn server.app:app --reload
Env:  KHATA_DB (database file), API_KEY (if set, every call needs the X-API-Key header),
      CORS_ORIGINS (comma separated, default *)
"""
import json, os, sqlite3, sys
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ledger, seed  # noqa: E402

from fastapi import Depends, FastAPI, Header, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel, Field, field_validator  # noqa: E402

DB = os.environ.get("KHATA_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "khata.db"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', credit_limit INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  type TEXT NOT NULL CHECK(type IN ('purchase','payment')), date TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount > 0), note TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_entries_customer ON entries(customer_id, date);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, label TEXT NOT NULL, summary TEXT NOT NULL);
"""


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript(SCHEMA)
    return c


def check_key(x_api_key: Optional[str] = Header(default=None)):
    want = os.environ.get("API_KEY")
    if want and x_api_key != want:
        raise HTTPException(401, "Missing or wrong API key")


app = FastAPI(title="Khata and settlement backend", dependencies=[Depends(check_key)])
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: str = Field(default="", max_length=20)
    limit: int = Field(default=0, ge=0, le=10**10)

    @field_validator("name")
    @classmethod
    def strip(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be empty")
        return v


class EntryIn(BaseModel):
    customer_id: int
    type: Literal["purchase", "payment"]
    date: str
    amount: int = Field(gt=0, le=10**10)
    note: str = Field(default="", max_length=120)
    mode: str = Field(default="", max_length=20)

    @field_validator("date")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class GatewayRow(BaseModel):
    id: str = Field(max_length=60)
    date: str
    amount: int = Field(gt=0, le=10**10)
    method: str = Field(max_length=30)

    @field_validator("date")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class CrossIn(BaseModel):
    gateway: list[GatewayRow] = Field(max_length=100000)


class RunIn(BaseModel):
    label: str = Field(max_length=80)
    summary: dict


def rows(c, sql, *a):
    return [dict(r) for r in c.execute(sql, a).fetchall()]


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/all")
def all_data():
    with conn() as c:
        return {"customers": rows(c, "SELECT id,name,phone,credit_limit AS 'limit' FROM customers ORDER BY id"),
                "entries": rows(c, "SELECT id,customer_id,type,date,amount,note,mode FROM entries ORDER BY date,id"),
                "runs": [dict(r, summary=json.loads(r["summary"])) for r in rows(c, "SELECT id,created_at,label,summary FROM runs ORDER BY id DESC LIMIT 20")]}


@app.post("/api/customers", status_code=201)
def add_customer(b: CustomerIn):
    with conn() as c:
        cur = c.execute("INSERT INTO customers(name,phone,credit_limit) VALUES(?,?,?)", (b.name, b.phone.strip(), b.limit))
        return {"id": cur.lastrowid, "name": b.name, "phone": b.phone.strip(), "limit": b.limit}


@app.delete("/api/customers/{cid}")
def del_customer(cid: int):
    with conn() as c:
        if not c.execute("DELETE FROM customers WHERE id=?", (cid,)).rowcount:
            raise HTTPException(404, "No such customer")
    return {"ok": True}


@app.post("/api/entries", status_code=201)
def add_entry(b: EntryIn):
    with conn() as c:
        if not c.execute("SELECT 1 FROM customers WHERE id=?", (b.customer_id,)).fetchone():
            raise HTTPException(404, "No such customer")
        cur = c.execute("INSERT INTO entries(customer_id,type,date,amount,note,mode) VALUES(?,?,?,?,?,?)",
                        (b.customer_id, b.type, b.date, b.amount, b.note.strip(), b.mode.strip()))
        return {"id": cur.lastrowid, **b.model_dump()}


@app.delete("/api/entries/{eid}")
def del_entry(eid: int):
    with conn() as c:
        if not c.execute("DELETE FROM entries WHERE id=?", (eid,)).rowcount:
            raise HTTPException(404, "No such entry")
    return {"ok": True}


@app.get("/api/customers/{cid}/statement")
def statement(cid: int, today: Optional[str] = None):
    today = today or date.today().isoformat()
    with conn() as c:
        cu = c.execute("SELECT id,name,phone,credit_limit AS lim FROM customers WHERE id=?", (cid,)).fetchone()
        if not cu:
            raise HTTPException(404, "No such customer")
        es = rows(c, "SELECT id,type,date,amount,note,mode FROM entries WHERE customer_id=? ORDER BY date,id", cid)
    a = ledger.allocate(es, today, cu["lim"])
    return {"customer": {"id": cu["id"], "name": cu["name"], "phone": cu["phone"], "limit": cu["lim"]}, **a,
            "ageing": ledger.ageing(a["purchases"]), "payments": [e for e in es if e["type"] == "payment"]}


@app.post("/api/crosscheck")
def crosscheck(b: CrossIn):
    """Which online payments recorded in the khata appear in the given gateway payments?"""
    with conn() as c:
        es = rows(c, "SELECT id,customer_id,type,date,amount,note,mode FROM entries ORDER BY date,id")
        names = {r["id"]: r["name"] for r in rows(c, "SELECT id,name FROM customers")}
    result = ledger.cross_check(es, [g.model_dump() for g in b.gateway])
    by_id = {e["id"]: e for e in es}
    return {"results": [{"entry_id": k, "customer": names.get(by_id[k]["customer_id"]), "date": by_id[k]["date"],
                         "amount": by_id[k]["amount"], "mode": by_id[k]["mode"], "status": v} for k, v in result.items()],
            "found": sum(v == "found" for v in result.values()), "missing": sum(v == "missing" for v in result.values()),
            "outside": sum(v == "outside" for v in result.values())}


@app.post("/api/runs", status_code=201)
def add_run(b: RunIn):
    with conn() as c:
        cur = c.execute("INSERT INTO runs(created_at,label,summary) VALUES(?,?,?)",
                        (datetime.now(timezone.utc).isoformat(timespec="seconds"), b.label, json.dumps(b.summary)))
        return {"id": cur.lastrowid}


@app.post("/api/seed")
def load_seed():
    d, today = seed.build(), date.today()
    with conn() as c:
        c.execute("DELETE FROM entries"); c.execute("DELETE FROM customers"); c.execute("DELETE FROM runs")
        c.execute("DELETE FROM sqlite_sequence WHERE name IN ('customers','entries','runs')")
        for cu in d["customers"]:
            c.execute("INSERT INTO customers(id,name,phone,credit_limit) VALUES(?,?,?,?)", (cu["id"], cu["name"], cu["phone"], cu["limit"]))
        for e in d["entries"]:
            c.execute("INSERT INTO entries(id,customer_id,type,date,amount,note,mode) VALUES(?,?,?,?,?,?,?)",
                      (e["id"], e["customer_id"], e["type"], e.get("date") or (today - timedelta(days=e["days_ago"])).isoformat(), e["amount"], e["note"], e["mode"]))
    return {"customers": len(d["customers"]), "entries": len(d["entries"])}


@app.delete("/api/all")
def wipe():
    with conn() as c:
        c.execute("DELETE FROM entries"); c.execute("DELETE FROM customers"); c.execute("DELETE FROM runs")
    return {"ok": True}
