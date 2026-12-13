"""Backend for the khata (regular customers) ledger and saved settlement checks.

Run it on your own machine:   uvicorn server.app:app --reload
Run it for real shops:        set DATABASE_URL (Postgres) and REQUIRE_LOGIN=1, see HOSTING.md

Environment
  KHATA_DB        SQLite file used when DATABASE_URL is not set (default: server/khata.db)
  DATABASE_URL    postgres://... switches to Postgres
  REQUIRE_LOGIN   "1": every shop signs in with an email and password and sees only its own customers
  SECRET_KEY      signs login tokens. Required in practice when REQUIRE_LOGIN=1, otherwise logins
                  stop working each time the server restarts
  ALLOW_SIGNUP    "0" closes sign-up once your own shops have accounts (default "1")
  API_KEY         single-shop mode only: if set, every call needs the X-API-Key header
  CORS_ORIGINS    comma separated, default *
"""
import base64, hashlib, hmac, json, os, re, secrets, sqlite3, sys, time
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ledger, seed  # noqa: E402

from fastapi import Depends, FastAPI, Header, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel, Field, field_validator  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_DAYS = 30
_RANDOM_SECRET = secrets.token_hex(32)


def db_url():
    u = os.environ.get("DATABASE_URL", "")
    return u if u.startswith(("postgres://", "postgresql://")) else ""


def sqlite_path():
    return os.environ.get("KHATA_DB", os.path.join(HERE, "khata.db"))


def login_required():
    return os.environ.get("REQUIRE_LOGIN") == "1"


SCHEMA = [
    "CREATE TABLE IF NOT EXISTS users(id {pk}, email TEXT NOT NULL UNIQUE, pw TEXT NOT NULL, created_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS customers(id {pk}, owner_id INTEGER NOT NULL DEFAULT 1, name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', credit_limit BIGINT NOT NULL DEFAULT 0)",
    "CREATE INDEX IF NOT EXISTS ix_customers_owner ON customers(owner_id)",
    """CREATE TABLE IF NOT EXISTS entries(id {pk}, customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
       type TEXT NOT NULL CHECK(type IN ('purchase','payment','reversal')), date TEXT NOT NULL, amount BIGINT NOT NULL CHECK(amount > 0),
       note TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT '', reverses INTEGER)""",
    "CREATE INDEX IF NOT EXISTS ix_entries_customer ON entries(customer_id, date)",
    "CREATE TABLE IF NOT EXISTS runs(id {pk}, owner_id INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, label TEXT NOT NULL, summary TEXT NOT NULL)",
]
_ready = set()


class Db:
    """One connection per request. SQL is written with ? placeholders and works on SQLite and Postgres."""

    def __init__(self):
        self.pg = bool(db_url())
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row
            self.c = psycopg.connect(db_url(), row_factory=dict_row)
        else:
            self.c = sqlite3.connect(sqlite_path())
            self.c.row_factory = sqlite3.Row
            self.c.execute("PRAGMA foreign_keys=ON")
        key = db_url() or sqlite_path()
        if key not in _ready:
            pk = "SERIAL PRIMARY KEY" if self.pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
            for stmt in SCHEMA:
                self.c.execute(stmt.format(pk=pk))
            self.c.commit()
            _ready.add(key)

    def _x(self, sql, a):
        return self.c.execute(sql.replace("?", "%s") if self.pg else sql, a)

    def q(self, sql, *a):
        return [dict(r) for r in self._x(sql, a).fetchall()]

    def one(self, sql, *a):
        r = self._x(sql, a).fetchone()
        return dict(r) if r else None

    def run(self, sql, *a):
        return self._x(sql, a).rowcount

    def insert(self, sql, *a):
        if self.pg:
            return self._x(sql + " RETURNING id", a).fetchone()["id"]
        return self._x(sql, a).lastrowid

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        try:
            (self.c.rollback if et else self.c.commit)()
        finally:
            self.c.close()


# ---- logins
def hash_pw(pw):
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_pw(pw, stored):
    try:
        _, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(got.hex(), h)
    except Exception:
        return False


def _secret():
    return (os.environ.get("SECRET_KEY") or _RANDOM_SECRET).encode()


def make_token(uid):
    body = base64.urlsafe_b64encode(json.dumps({"u": uid, "exp": int(time.time()) + TOKEN_DAYS * 86400}).encode()).decode().rstrip("=")
    sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return body + "." + sig


def read_token(tok):
    try:
        body, sig = tok.split(".")
        if not hmac.compare_digest(hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest(), sig):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return d["u"] if d["exp"] > time.time() else None
    except Exception:
        return None


def owner(authorization: Optional[str] = Header(default=None), x_api_key: Optional[str] = Header(default=None)):
    """Which shop is asking. Without REQUIRE_LOGIN there is one shop (id 1), optionally guarded by API_KEY."""
    if login_required():
        uid = read_token(authorization[7:]) if authorization and authorization.startswith("Bearer ") else None
        if uid is None:
            raise HTTPException(401, "Please sign in")
        return uid
    want = os.environ.get("API_KEY")
    if want and x_api_key != want:
        raise HTTPException(401, "Missing or wrong API key")
    return 1


app = FastAPI(title="Khata and settlement backend")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


class AuthIn(BaseModel):
    email: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def mail(cls, v):
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("Enter a valid email address")
        return v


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


class ImportRow(CustomerIn):
    opening: int = Field(default=0, ge=0, le=10**10)      # money already owed when they are loaded, in paise
    opening_date: Optional[str] = None

    @field_validator("opening_date")
    @classmethod
    def iso(cls, v):
        if v:
            date.fromisoformat(v)
        return v


class ImportIn(BaseModel):
    customers: list[ImportRow] = Field(max_length=2000)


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


class ReverseIn(BaseModel):
    reason: str = Field(default="", max_length=120)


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


ENTRY_COLS = "e.id,e.customer_id,e.type,e.date,e.amount,e.note,e.mode,e.reverses"


def my_entries(d, uid, where="", *a):
    return d.q(f"SELECT {ENTRY_COLS} FROM entries e JOIN customers c ON c.id=e.customer_id WHERE c.owner_id=? {where} ORDER BY e.date,e.id", uid, *a)


@app.get("/api/config")
def config():
    return {"login_required": login_required(), "signup": os.environ.get("ALLOW_SIGNUP", "1") != "0"}


@app.post("/api/signup", status_code=201)
def signup(b: AuthIn):
    if not login_required():
        raise HTTPException(400, "This backend is not set up for logins")
    if os.environ.get("ALLOW_SIGNUP", "1") == "0":
        raise HTTPException(403, "Sign-up is closed on this backend")
    with Db() as d:
        if d.one("SELECT 1 FROM users WHERE email=?", b.email):
            raise HTTPException(409, "That email already has an account. Sign in instead.")
        uid = d.insert("INSERT INTO users(email,pw,created_at) VALUES(?,?,?)",
                       b.email, hash_pw(b.password), datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return {"token": make_token(uid), "email": b.email}


@app.post("/api/login")
def login(b: AuthIn):
    if not login_required():
        raise HTTPException(400, "This backend is not set up for logins")
    with Db() as d:
        u = d.one("SELECT id,pw FROM users WHERE email=?", b.email)
    if not u or not check_pw(b.password, u["pw"]):
        raise HTTPException(401, "Wrong email or password")
    return {"token": make_token(u["id"]), "email": b.email}


@app.get("/api/health")
def health(uid: int = Depends(owner)):
    return {"ok": True}


@app.get("/api/all")
def all_data(uid: int = Depends(owner)):
    with Db() as d:
        return {"customers": d.q('SELECT id,name,phone,credit_limit AS "limit" FROM customers WHERE owner_id=? ORDER BY id', uid),
                "entries": my_entries(d, uid),
                "runs": [dict(r, summary=json.loads(r["summary"])) for r in
                         d.q("SELECT id,created_at,label,summary FROM runs WHERE owner_id=? ORDER BY id DESC LIMIT 20", uid)]}


@app.post("/api/customers", status_code=201)
def add_customer(b: CustomerIn, uid: int = Depends(owner)):
    with Db() as d:
        cid = d.insert("INSERT INTO customers(owner_id,name,phone,credit_limit) VALUES(?,?,?,?)", uid, b.name, b.phone.strip(), b.limit)
    return {"id": cid, "name": b.name, "phone": b.phone.strip(), "limit": b.limit}


@app.post("/api/import", status_code=201)
def import_customers(b: ImportIn, uid: int = Depends(owner)):
    """Add many customers at once. A row with an opening balance also gets one purchase for that amount."""
    today = date.today().isoformat()
    with Db() as d:
        for r in b.customers:
            cid = d.insert("INSERT INTO customers(owner_id,name,phone,credit_limit) VALUES(?,?,?,?)", uid, r.name, r.phone.strip(), r.limit)
            if r.opening > 0:
                d.insert("INSERT INTO entries(customer_id,type,date,amount,note,mode) VALUES(?,?,?,?,?,?)",
                         cid, "purchase", r.opening_date or today, r.opening, "Opening balance", "")
    return {"added": len(b.customers)}


@app.delete("/api/customers/{cid}")
def del_customer(cid: int, uid: int = Depends(owner)):
    with Db() as d:
        if not d.run("DELETE FROM customers WHERE id=? AND owner_id=?", cid, uid):
            raise HTTPException(404, "No such customer")
    return {"ok": True}


@app.post("/api/entries", status_code=201)
def add_entry(b: EntryIn, uid: int = Depends(owner)):
    with Db() as d:
        if not d.one("SELECT 1 FROM customers WHERE id=? AND owner_id=?", b.customer_id, uid):
            raise HTTPException(404, "No such customer")
        eid = d.insert("INSERT INTO entries(customer_id,type,date,amount,note,mode) VALUES(?,?,?,?,?,?)",
                       b.customer_id, b.type, b.date, b.amount, b.note.strip(), b.mode.strip())
    return {"id": eid, **b.model_dump()}


@app.post("/api/entries/{eid}/reverse", status_code=201)
def reverse_entry(eid: int, b: ReverseIn, uid: int = Depends(owner)):
    """Undo a mistake. The original stays in the history and a reversal entry is added beside it."""
    with Db() as d:
        e = d.one(f"SELECT {ENTRY_COLS} FROM entries e JOIN customers c ON c.id=e.customer_id WHERE e.id=? AND c.owner_id=?", eid, uid)
        if not e:
            raise HTTPException(404, "No such entry")
        if e["type"] == "reversal":
            raise HTTPException(400, "A correction cannot be reversed. Add the entry again instead.")
        if d.one("SELECT 1 FROM entries WHERE type='reversal' AND reverses=?", eid):
            raise HTTPException(409, "This entry was already reversed")
        rid = d.insert("INSERT INTO entries(customer_id,type,date,amount,note,mode,reverses) VALUES(?,?,?,?,?,?,?)",
                       e["customer_id"], "reversal", date.today().isoformat(), e["amount"], b.reason.strip(), "", eid)
    return {"id": rid, "customer_id": e["customer_id"], "type": "reversal", "date": date.today().isoformat(),
            "amount": e["amount"], "note": b.reason.strip(), "mode": "", "reverses": eid}


@app.get("/api/customers/{cid}/statement")
def statement(cid: int, today: Optional[str] = None, uid: int = Depends(owner)):
    today = today or date.today().isoformat()
    with Db() as d:
        cu = d.one('SELECT id,name,phone,credit_limit AS lim FROM customers WHERE id=? AND owner_id=?', cid, uid)
        if not cu:
            raise HTTPException(404, "No such customer")
        es = d.q(f"SELECT {ENTRY_COLS} FROM entries e WHERE e.customer_id=? ORDER BY e.date,e.id", cid)
    a = ledger.allocate(es, today, cu["lim"])
    live = ledger.effective(es)
    return {"customer": {"id": cu["id"], "name": cu["name"], "phone": cu["phone"], "limit": cu["lim"]}, **a,
            "ageing": ledger.ageing(a["purchases"]), "payments": [e for e in live if e["type"] == "payment"],
            "corrections": [e for e in es if e["type"] == "reversal"]}


@app.post("/api/crosscheck")
def crosscheck(b: CrossIn, uid: int = Depends(owner)):
    """Which online payments recorded in the khata appear in the given gateway payments?"""
    with Db() as d:
        es = my_entries(d, uid)
        names = {r["id"]: r["name"] for r in d.q("SELECT id,name FROM customers WHERE owner_id=?", uid)}
    result = ledger.cross_check(es, [g.model_dump() for g in b.gateway])
    by_id = {e["id"]: e for e in es}
    return {"results": [{"entry_id": k, "customer": names.get(by_id[k]["customer_id"]), "date": by_id[k]["date"],
                         "amount": by_id[k]["amount"], "mode": by_id[k]["mode"], "status": v} for k, v in result.items()],
            "found": sum(v == "found" for v in result.values()), "missing": sum(v == "missing" for v in result.values()),
            "outside": sum(v == "outside" for v in result.values())}


@app.post("/api/runs", status_code=201)
def add_run(b: RunIn, uid: int = Depends(owner)):
    with Db() as d:
        rid = d.insert("INSERT INTO runs(owner_id,created_at,label,summary) VALUES(?,?,?,?)",
                       uid, datetime.now(timezone.utc).isoformat(timespec="seconds"), b.label, json.dumps(b.summary))
    return {"id": rid}


def _wipe(d, uid):
    d.run("DELETE FROM customers WHERE owner_id=?", uid)      # entries go with them
    d.run("DELETE FROM runs WHERE owner_id=?", uid)


@app.post("/api/seed")
def load_seed(uid: int = Depends(owner)):
    s, today = seed.build(), date.today()
    with Db() as d:
        _wipe(d, uid)
        cmap, emap = {}, {}
        for cu in s["customers"]:
            cmap[cu["id"]] = d.insert("INSERT INTO customers(owner_id,name,phone,credit_limit) VALUES(?,?,?,?)", uid, cu["name"], cu["phone"], cu["limit"])
        for e in s["entries"]:
            when = e.get("date") or (today - timedelta(days=e["days_ago"])).isoformat()
            emap[e["id"]] = d.insert("INSERT INTO entries(customer_id,type,date,amount,note,mode,reverses) VALUES(?,?,?,?,?,?,?)",
                                     cmap[e["customer_id"]], e["type"], when, e["amount"], e["note"], e["mode"], emap.get(e.get("reverses")))
    return {"customers": len(s["customers"]), "entries": len(s["entries"])}


@app.delete("/api/all")
def wipe(uid: int = Depends(owner)):
    with Db() as d:
        _wipe(d, uid)
    return {"ok": True}
