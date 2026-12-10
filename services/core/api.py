# Сайт ДомОК+: вход, роли, запись в базу. Запуск из этой папки: uvicorn api:app --port 8080
import base64
import csv
import hashlib
import hmac
import io
import json
import os
import time
import urllib.error
import urllib.request
from decimal import Decimal

import psycopg
from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.encoders import ENCODERS_BY_TYPE

ENCODERS_BY_TYPE[Decimal] = lambda value: float(value)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from pydantic import BaseModel

DATABASE_URL = os.environ["DATABASE_URL"]
PHONE_KEY = os.environ.get("PHONE_KEY", "domok-phone-key")
SECRET = os.environ.get("AUTH_SECRET", "domok-course-secret")

app = FastAPI(title="ДомОК+ API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def no_store_pages(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-store"
    return response


def sign_token(user: dict) -> str:
    payload = {
        "uid": user["user_id"],
        "role": user["role"],
        "login": user["login"],
        "exp": int(time.time()) + 12 * 3600,
    }
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return body + "." + sig


def read_token(token: str) -> dict:
    body, sig = token.split(".", 1)
    expected = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(401, "сессия недействительна")
    data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if data["exp"] < time.time():
        raise HTTPException(401, "сессия истекла")
    return data


def db(request: Request):
    conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    request.state.conn = conn
    try:
        yield conn
    finally:
        conn.close()


@app.exception_handler(psycopg.Error)
async def on_db(request: Request, exc: psycopg.Error):
    conn = getattr(request.state, "conn", None)
    if conn is not None and not conn.closed:
        try:
            conn.rollback()
        except Exception:
            pass
    message = None
    if exc.diag is not None:
        message = exc.diag.message_primary
    return JSONResponse(status_code=400, content={"error": message or "ошибка базы данных"})


def session(conn, user_id: int, role: str, protocol: str = ""):
    conn.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id),))
    conn.execute("SELECT set_config('app.role', %s, true)", (role,))
    conn.execute("SELECT set_config('app.protocol', %s, true)", (protocol or "",))


def current(authorization: str | None = Header(None), conn=Depends(db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "нужен вход")
    token = read_token(authorization[7:])
    user = conn.execute(
        """
        SELECT u.user_id, u.login, u.full_name, u.role, u.work_type, u.is_active, u.is_blocked,
               s.theme, s.date_format, s.page_size, s.saved_filters
        FROM users u
        LEFT JOIN user_settings s ON s.user_id = u.user_id
        WHERE u.user_id = %s
        """,
        (token["uid"],),
    ).fetchone()
    if not user or user.get("is_blocked"):
        raise HTTPException(401, "учётная запись заблокирована")
    if not user["is_active"]:
        raise HTTPException(401, "учётная запись отключена")
    session(conn, user["user_id"], user["role"])
    return user


def commit(conn):
    conn.commit()


def one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


def many(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


def page_args(page: int, page_size: int):
    page = max(page, 1)
    page_size = min(max(page_size, 5), 50)
    return page_size, (page - 1) * page_size


def allow(user, roles, message):
    if user["role"] not in roles:
        raise HTTPException(403, message)


class LoginIn(BaseModel):
    login: str
    password: str


class SettingsIn(BaseModel):
    theme: str
    date_format: str
    page_size: int
    saved_filters: dict = {}


class BuildingIn(BaseModel):
    name: str
    address: str


class PremiseIn(BaseModel):
    building_id: int
    entrance_no: int
    number: str
    premise_type: str
    area_m2: float


class AccountIn(BaseModel):
    premise_id: int
    account_number: str
    status: str
    opened_on: str
    closed_on: str | None = None


class ResidentIn(BaseModel):
    full_name: str
    phone: str | None = None
    benefit_category: str | None = None


class LinkIn(BaseModel):
    resident_id: int
    premise_id: int
    relation_type: str
    share_percent: float
    valid_from: str
    valid_to: str | None = None


class TariffIn(BaseModel):
    service_name: str
    unit: str
    rate: float
    norm_value: float | None = None
    premise_type: str | None = None
    valid_from: str
    valid_to: str | None = None


class PeriodIn(BaseModel):
    month: str
    readings_from: str
    readings_to: str
    pay_due_date: str


class ReadingIn(BaseModel):
    account_id: int
    tariff_id: int
    reading_date: str
    meter_number: str
    reading_value: float


class PaymentIn(BaseModel):
    account_id: int
    period_id: int
    amount: float
    purpose: str = ""
    related_entry_id: int | None = None


class RequestIn(BaseModel):
    premise_id: int
    work_type: str
    category: str
    priority: str
    description: str


class AssignIn(BaseModel):
    worker_id: int


class StatusIn(BaseModel):
    status: str
    resolution: str | None = None


class UserIn(BaseModel):
    login: str
    password: str | None = None
    full_name: str
    phone: str | None = None
    role: str
    work_type: str | None = None
    is_active: bool = True


class RegisterIn(BaseModel):
    login: str
    password: str
    full_name: str
    phone: str | None = None


class BlockIn(BaseModel):
    reason: str


class AdjustIn(BaseModel):
    entry_id: int
    amount: float
    protocol: str


@app.get("/api/health")
def health(conn=Depends(db)):
    one(conn, "SELECT 1")
    return {"ok": True, "service": "core"}


@app.post("/api/login")
def login(body: LoginIn, conn=Depends(db)):
    # Сравнение пароля: pgcrypto crypt(введённый, сохранённый bcrypt-хэш).
    # Открытый пароль в SELECT не возвращается и в таблицу не пишется.
    user = one(
        conn,
        """
        SELECT user_id, login, full_name, role, work_type, is_active, is_blocked, block_reason
        FROM users
        WHERE login = %s
          AND password_hash = crypt(%s, password_hash)
        """,
        (body.login.strip(), body.password),
    )
    if not user:
        raise HTTPException(401, "неверный логин или пароль")
    if user.get("is_blocked"):
        reason = user.get("block_reason") or "учётная запись заблокирована"
        raise HTTPException(403, f"учётная запись заблокирована: {reason}")
    if not user["is_active"]:
        raise HTTPException(403, "учётную запись ещё не включил администратор")
    user.pop("is_active", None)
    user.pop("is_blocked", None)
    user.pop("block_reason", None)
    settings = one(conn, "SELECT theme, date_format, page_size, saved_filters FROM user_settings WHERE user_id = %s", (user["user_id"],))
    commit(conn)
    return {"token": sign_token(user), "user": user, "settings": settings}


@app.post("/api/register")
def register(body: RegisterIn, conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_register_account(%s::text, %s::text, %s::text, %s::text) AS id",
        (body.login, body.password, body.full_name, body.phone or ""),
    )
    commit(conn)
    return {
        "ok": True,
        "id": row["id"],
        "message": "Запись создана и выключена. Войти можно после того, как администратор включит её и назначит роль.",
    }


@app.post("/api/admin/adjust")
def adjust_amount(body: AdjustIn, user=Depends(current), conn=Depends(db)):
    if user["role"] != "dba":
        raise HTTPException(403, "аварийную правку делает администратор")
    session(conn, user["user_id"], user["role"], body.protocol.strip())
    one(
        conn,
        "SELECT fn_dba_adjust_amount(%s::int, %s::numeric, %s::text)",
        (body.entry_id, body.amount, body.protocol.strip()),
    )
    commit(conn)
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(current), conn=Depends(db)):
    return {"user": {k: user[k] for k in ("user_id", "login", "full_name", "role", "work_type")},
            "settings": {k: user[k] for k in ("theme", "date_format", "page_size", "saved_filters")}}


@app.put("/api/me/settings")
def save_settings(body: SettingsIn, user=Depends(current), conn=Depends(db)):
    if body.theme not in ("light", "dark"):
        raise HTTPException(400, "тема light или dark")
    if body.page_size < 5 or body.page_size > 50:
        raise HTTPException(400, "размер страницы от 5 до 50")
    conn.execute(
        """
        INSERT INTO user_settings (user_id, theme, date_format, page_size, saved_filters)
        VALUES (%s, %s, %s, %s, %s::jsonb)
        ON CONFLICT (user_id) DO UPDATE
          SET theme = EXCLUDED.theme, date_format = EXCLUDED.date_format,
              page_size = EXCLUDED.page_size, saved_filters = EXCLUDED.saved_filters
        """,
        (user["user_id"], body.theme, body.date_format, body.page_size, json.dumps(body.saved_filters)),
    )
    commit(conn)
    return {"ok": True}


@app.get("/api/buildings")
def list_buildings(q: str = "", sort: str = "name", page: int = 1, page_size: int = 10, user=Depends(current), conn=Depends(db)):
    allow(user, ("dba", "accountant", "operator", "master"), "корпуса этой роли не показываются")
    order = {"name": "name", "address": "address"}.get(sort, "name")
    limit, offset = page_args(page, page_size)
    like = f"%{q}%"
    total = one(conn, "SELECT count(*) AS n FROM buildings WHERE name ILIKE %s OR address ILIKE %s", (like, like))["n"]
    rows = many(conn, f"SELECT * FROM buildings WHERE name ILIKE %s OR address ILIKE %s ORDER BY {order} LIMIT %s OFFSET %s", (like, like, limit, offset))
    return {"total": total, "rows": rows}


@app.post("/api/buildings")
def create_building(body: BuildingIn, user=Depends(current), conn=Depends(db)):
    row = one(conn, "SELECT fn_save_building(NULL, %s::text, %s::text) AS id", (body.name, body.address))
    commit(conn)
    return row


@app.put("/api/buildings/{item_id}")
def update_building(item_id: int, body: BuildingIn, user=Depends(current), conn=Depends(db)):
    row = one(conn, "SELECT fn_save_building(%s::int, %s::text, %s::text) AS id", (item_id, body.name, body.address))
    commit(conn)
    return row


@app.delete("/api/buildings/{item_id}")
def delete_building(item_id: int, user=Depends(current), conn=Depends(db)):
    conn.execute("SELECT fn_delete_building(%s::int)", (item_id,))
    commit(conn)
    return {"ok": True}


@app.get("/api/premises")
def list_premises(q: str = "", building_id: int | None = None, page: int = 1, page_size: int = 10, user=Depends(current), conn=Depends(db)):
    allow(user, ("dba", "accountant", "operator", "master"), "помещения этой роли не показываются")
    limit, offset = page_args(page, page_size)
    like = f"%{q}%"
    rows = many(
        conn,
        """
        SELECT p.*, b.name AS building_name
        FROM premises p JOIN buildings b ON b.building_id = p.building_id
        WHERE (%s::int IS NULL OR p.building_id = %s)
          AND (p.number ILIKE %s OR b.name ILIKE %s OR b.address ILIKE %s)
        ORDER BY b.name, p.entrance_no, p.number
        LIMIT %s OFFSET %s
        """,
        (building_id, building_id, like, like, like, limit, offset),
    )
    total = one(
        conn,
        """
        SELECT count(*) AS n FROM premises p JOIN buildings b ON b.building_id = p.building_id
        WHERE (%s::int IS NULL OR p.building_id = %s)
          AND (p.number ILIKE %s OR b.name ILIKE %s OR b.address ILIKE %s)
        """,
        (building_id, building_id, like, like, like),
    )["n"]
    return {"total": total, "rows": rows}


@app.post("/api/premises")
def create_premise(body: PremiseIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_save_premise(NULL, %s::int, %s::int, %s::text, %s::text, %s::numeric) AS id",
        (body.building_id, body.entrance_no, body.number, body.premise_type, body.area_m2),
    )
    commit(conn)
    return row


@app.get("/api/accounts")
def list_accounts(q: str = "", page: int = 1, page_size: int = 10, user=Depends(current), conn=Depends(db)):
    if user["role"] == "worker":
        raise HTTPException(403, "работнику лицевые счета не показываются")
    limit, offset = page_args(page, page_size)
    like = f"%{q}%"
    rows = many(
        conn,
        """
        SELECT a.*, p.number AS premise_number, p.premise_type, p.area_m2, p.entrance_no,
               b.name AS building_name, fn_account_balance(a.account_id) AS debt
        FROM accounts a
        JOIN premises p ON p.premise_id = a.premise_id
        JOIN buildings b ON b.building_id = p.building_id
        WHERE a.account_number ILIKE %s OR p.number ILIKE %s OR b.name ILIKE %s
        ORDER BY a.account_number
        LIMIT %s OFFSET %s
        """,
        (like, like, like, limit, offset),
    )
    for row in rows:
        row["debt"] = float(row["debt"])
        row["area_m2"] = float(row["area_m2"])
    total = one(
        conn,
        """
        SELECT count(*) AS n FROM accounts a
        JOIN premises p ON p.premise_id = a.premise_id
        JOIN buildings b ON b.building_id = p.building_id
        WHERE a.account_number ILIKE %s OR p.number ILIKE %s OR b.name ILIKE %s
        """,
        (like, like, like),
    )["n"]
    return {"total": total, "rows": rows}


@app.post("/api/accounts")
def create_account(body: AccountIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_save_account(NULL, %s::int, %s::text, %s::text, %s::date, %s::date) AS id",
        (body.premise_id, body.account_number, body.status, body.opened_on, body.closed_on),
    )
    commit(conn)
    return row


@app.get("/api/residents")
def list_residents(q: str = "", page: int = 1, page_size: int = 10, user=Depends(current), conn=Depends(db)):
    if user["role"] == "worker":
        raise HTTPException(403, "работнику реестр жителей не показывается")
    limit, offset = page_args(page, page_size)
    like = f"%{q}%"
    rows = many(
        conn,
        """
        SELECT resident_id, full_name, benefit_category,
               fn_decrypt_phone(phone_enc, %s::text) AS phone
        FROM residents
        WHERE full_name ILIKE %s OR coalesce(benefit_category, '') ILIKE %s
        ORDER BY full_name
        LIMIT %s OFFSET %s
        """,
        (PHONE_KEY, like, like, limit, offset),
    )
    total = one(
        conn,
        "SELECT count(*) AS n FROM residents WHERE full_name ILIKE %s OR coalesce(benefit_category, '') ILIKE %s",
        (like, like),
    )["n"]
    return {"total": total, "rows": rows}


@app.post("/api/residents")
def create_resident(body: ResidentIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_save_resident(NULL, %s::text, %s::text, %s::text, %s::text) AS id",
        (body.full_name, body.phone, body.benefit_category, PHONE_KEY),
    )
    commit(conn)
    return row


@app.get("/api/residence")
def list_residence(user=Depends(current), conn=Depends(db)):
    if user["role"] == "worker":
        raise HTTPException(403, "работнику реестр проживания не показывается")
    rows = many(
        conn,
        """
        SELECT rp.*, r.full_name, p.number AS premise_number, b.name AS building_name
        FROM resident_premises rp
        JOIN residents r ON r.resident_id = rp.resident_id
        JOIN premises p ON p.premise_id = rp.premise_id
        JOIN buildings b ON b.building_id = p.building_id
        ORDER BY r.full_name, b.name, p.number
        """,
    )
    for row in rows:
        row["share_percent"] = float(row["share_percent"])
    return {"rows": rows}


@app.post("/api/residence")
def link_resident(body: LinkIn, user=Depends(current), conn=Depends(db)):
    conn.execute(
        "SELECT fn_link_resident(%s::int, %s::int, %s::text, %s::numeric, %s::date, %s::date)",
        (body.resident_id, body.premise_id, body.relation_type, body.share_percent, body.valid_from, body.valid_to),
    )
    commit(conn)
    return {"ok": True}


@app.get("/api/tariffs")
def list_tariffs(q: str = "", user=Depends(current), conn=Depends(db)):
    allow(user, ("accountant", "dba", "operator", "master"), "тарифы этой роли не показываются")
    like = f"%{q}%"
    rows = many(
        conn,
        """
        SELECT t.*, u.full_name AS author_name
        FROM tariffs t JOIN users u ON u.user_id = t.created_by
        WHERE t.service_name ILIKE %s
        ORDER BY t.service_name, t.valid_from
        """,
        (like,),
    )
    for row in rows:
        row["rate"] = float(row["rate"])
        if row["norm_value"] is not None:
            row["norm_value"] = float(row["norm_value"])
    return {"rows": rows}


@app.post("/api/tariffs")
def create_tariff(body: TariffIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_create_tariff(%s::text, %s::text, %s::numeric, %s::numeric, %s::text, %s::date, %s::date) AS id",
        (body.service_name, body.unit, body.rate, body.norm_value, body.premise_type, body.valid_from, body.valid_to),
    )
    commit(conn)
    return row


@app.get("/api/periods")
def list_periods(user=Depends(current), conn=Depends(db)):
    allow(user, ("accountant", "dba"), "сроки смотрят бухгалтер и администратор")
    rows = many(
        conn,
        """
        SELECT p.*, u.full_name AS author_name
        FROM periods p JOIN users u ON u.user_id = p.set_by
        ORDER BY p.month DESC
        """,
    )
    return {"rows": rows}


@app.post("/api/periods")
def create_period(body: PeriodIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_save_period(NULL, %s::date, %s::date, %s::date, %s::date) AS id",
        (body.month, body.readings_from, body.readings_to, body.pay_due_date),
    )
    commit(conn)
    return row


@app.put("/api/periods/{period_id}")
def update_period(period_id: int, body: PeriodIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_save_period(%s::int, %s::date, %s::date, %s::date, %s::date) AS id",
        (period_id, body.month, body.readings_from, body.readings_to, body.pay_due_date),
    )
    commit(conn)
    return row


@app.post("/api/periods/{period_id}/calculate")
def calculate_period(period_id: int, user=Depends(current), conn=Depends(db)):
    allow(user, ("accountant",), "расчёт месяца делает бухгалтер")
    conn.execute("CALL sp_calculate_period(%s::int)", (period_id,))
    commit(conn)
    return {"ok": True}


@app.post("/api/periods/{period_id}/close")
def close_period(period_id: int, user=Depends(current), conn=Depends(db)):
    allow(user, ("accountant",), "закрытие месяца делает бухгалтер")
    conn.execute("CALL sp_close_period(%s::int)", (period_id,))
    commit(conn)
    return {"ok": True}


@app.get("/api/entries")
def list_entries(kind: str = "", account_id: int | None = None, q: str = "", page: int = 1, page_size: int = 10, user=Depends(current), conn=Depends(db)):
    allow(user, ("accountant", "operator", "dba"), "операции счетов этой роли не показываются")
    limit, offset = page_args(page, page_size)
    like = f"%{q}%"
    rows = many(
        conn,
        """
        SELECT e.entry_id, e.account_id, a.account_number, e.period_id, per.month, e.tariff_id,
               t.service_name, e.entry_kind, e.meter_number, e.reading_date, e.reading_value,
               e.volume, e.amount, e.is_estimated, e.needs_check, e.receipt_number, e.purpose,
               e.created_at, u.full_name AS author_name
        FROM entries e
        JOIN accounts a ON a.account_id = e.account_id
        JOIN periods per ON per.period_id = e.period_id
        LEFT JOIN tariffs t ON t.tariff_id = e.tariff_id
        JOIN users u ON u.user_id = e.created_by
        WHERE (%s = '' OR e.entry_kind = %s)
          AND (%s::int IS NULL OR e.account_id = %s)
          AND (a.account_number ILIKE %s OR coalesce(t.service_name, '') ILIKE %s OR coalesce(e.receipt_number, '') ILIKE %s)
        ORDER BY e.created_at DESC, e.entry_id DESC
        LIMIT %s OFFSET %s
        """,
        (kind, kind, account_id, account_id, like, like, like, limit, offset),
    )
    for row in rows:
        for key in ("reading_value", "volume", "amount"):
            if row[key] is not None:
                row[key] = float(row[key])
    return {"rows": rows}


@app.post("/api/readings")
def add_reading(body: ReadingIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_add_reading(%s::int, %s::int, %s::date, %s::text, %s::numeric) AS id",
        (body.account_id, body.tariff_id, body.reading_date, body.meter_number, body.reading_value),
    )
    commit(conn)
    return row


@app.post("/api/payments")
def add_payment(body: PaymentIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_register_payment(%s::int, %s::int, %s::numeric, %s::text, %s::int) AS id",
        (body.account_id, body.period_id, body.amount, body.purpose, body.related_entry_id),
    )
    commit(conn)
    return row


@app.get("/api/requests")
def list_requests(q: str = "", status: str = "", page: int = 1, page_size: int = 20, user=Depends(current), conn=Depends(db)):
    limit, offset = page_args(page, page_size)
    like = f"%{q}%"
    author = user["user_id"] if user["role"] == "operator" else None
    assignee = user["user_id"] if user["role"] == "worker" else None
    if user["role"] == "accountant":
        raise HTTPException(403, "заявки ведут оператор, мастер и работник")
    rows = many(
        conn,
        """
        SELECT r.*, b.name AS building_name, p.number AS premise_number, p.entrance_no,
               au.full_name AS author_name, aw.full_name AS assignee_name,
               (r.sla_due_at IS NOT NULL AND r.sla_due_at < now() AND r.status NOT IN ('DONE', 'CLOSED')) AS sla_breached
        FROM requests r
        JOIN premises p ON p.premise_id = r.premise_id
        JOIN buildings b ON b.building_id = p.building_id
        JOIN users au ON au.user_id = r.author_id
        LEFT JOIN users aw ON aw.user_id = r.assignee_id
        WHERE (%s::int IS NULL OR r.author_id = %s)
          AND (%s::int IS NULL OR r.assignee_id = %s)
          AND (%s = '' OR r.status = %s)
          AND (r.description ILIKE %s OR r.category ILIKE %s OR p.number ILIKE %s)
        ORDER BY r.created_at DESC
        LIMIT %s OFFSET %s
        """,
        (author, author, assignee, assignee, status, status, like, like, like, limit, offset),
    )
    return {"rows": rows}


@app.post("/api/requests")
def create_request(body: RequestIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_create_request(%s::int, %s::text, %s::text, %s::text, %s::text) AS id",
        (body.premise_id, body.work_type, body.category, body.priority, body.description),
    )
    commit(conn)
    return row


@app.post("/api/requests/{request_id}/assign")
def assign_request(request_id: int, body: AssignIn, user=Depends(current), conn=Depends(db)):
    conn.execute("SELECT fn_assign_request(%s::int, %s::int)", (request_id, body.worker_id))
    commit(conn)
    return {"ok": True}


@app.post("/api/requests/{request_id}/status")
def request_status(request_id: int, body: StatusIn, user=Depends(current), conn=Depends(db)):
    conn.execute("SELECT fn_worker_status(%s::int, %s::text, %s::text)", (request_id, body.status, body.resolution))
    commit(conn)
    return {"ok": True}


@app.post("/api/requests/{request_id}/close")
def close_request(request_id: int, user=Depends(current), conn=Depends(db)):
    conn.execute("SELECT fn_close_request(%s::int)", (request_id,))
    commit(conn)
    return {"ok": True}


@app.get("/api/workers")
def workers(work_type: str = "", user=Depends(current), conn=Depends(db)):
    rows = many(
        conn,
        """
        SELECT user_id, full_name, work_type
        FROM users
        WHERE role = 'worker' AND is_active AND NOT is_blocked AND (%s = '' OR work_type = %s)
        ORDER BY full_name
        """,
        (work_type, work_type),
    )
    return {"rows": rows}


@app.get("/api/users")
def list_users(user=Depends(current), conn=Depends(db)):
    if user["role"] != "dba":
        raise HTTPException(403, "пользователей ведёт администратор")
    rows = many(
        conn,
        """
        SELECT user_id, login, full_name, phone, role, work_type, is_active,
               is_blocked, block_reason, blocked_at, blocked_by, unblocked_at
        FROM users ORDER BY login
        """,
    )
    return {"rows": rows}


@app.post("/api/users")
def create_user(body: UserIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_save_user(NULL, %s::text, %s::text, %s::text, %s::text, %s::text, %s::text, %s::boolean) AS id",
        (body.login, body.password, body.full_name, body.phone, body.role, body.work_type, body.is_active),
    )
    commit(conn)
    return row


@app.put("/api/users/{user_id}")
def update_user(user_id: int, body: UserIn, user=Depends(current), conn=Depends(db)):
    row = one(
        conn,
        "SELECT fn_save_user(%s::int, %s::text, %s::text, %s::text, %s::text, %s::text, %s::text, %s::boolean) AS id",
        (user_id, body.login, body.password or "", body.full_name, body.phone, body.role, body.work_type, body.is_active),
    )
    commit(conn)
    return row


@app.post("/api/users/{user_id}/block")
def block_user(user_id: int, body: BlockIn, user=Depends(current), conn=Depends(db)):
    if user["role"] != "dba":
        raise HTTPException(403, "блокировку выполняет администратор")
    row = one(conn, "SELECT fn_block_user(%s::int, %s::text) AS id", (user_id, body.reason))
    commit(conn)
    return row


@app.post("/api/users/{user_id}/unblock")
def unblock_user(user_id: int, user=Depends(current), conn=Depends(db)):
    if user["role"] != "dba":
        raise HTTPException(403, "разблокировку выполняет администратор")
    row = one(conn, "SELECT fn_unblock_user(%s::int) AS id", (user_id,))
    commit(conn)
    return row


@app.get("/api/audit")
def audit(q: str = "", page: int = 1, page_size: int = 20, user=Depends(current), conn=Depends(db)):
    if user["role"] != "dba":
        raise HTTPException(403, "журнал смотрит администратор")
    limit, offset = page_args(page, page_size)
    like = f"%{q}%"
    rows = many(
        conn,
        """
        SELECT a.audit_id, a.at, a.table_name, a.action, a.row_pk, u.login,
               a.old_data, a.new_data
        FROM audit_log a
        LEFT JOIN users u ON u.user_id = a.user_id
        WHERE a.table_name ILIKE %s OR coalesce(u.login, '') ILIKE %s OR a.action ILIKE %s
        ORDER BY a.audit_id DESC
        LIMIT %s OFFSET %s
        """,
        (like, like, like, limit, offset),
    )
    return {"rows": rows}


@app.get("/api/export/csv")
def export_csv(entity: str = "debt", user=Depends(current), conn=Depends(db)):
    allow(user, ("accountant", "dba"), "выгрузку делают бухгалтер и администратор")
    if entity == "debt":
        rows = many(conn, "SELECT account_number, building_name, premise_number, premise_type, debt FROM v_debt ORDER BY account_number")
    elif entity == "tariffs":
        rows = many(conn, "SELECT tariff_id, service_name, unit, rate, norm_value, premise_type, valid_from, valid_to FROM tariffs ORDER BY tariff_id")
    elif entity == "requests":
        rows = many(conn, "SELECT request_id, status, work_type, priority, description, created_at FROM requests ORDER BY request_id")
    else:
        raise HTTPException(400, "неизвестная выгрузка")
    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if v is None else v for k, v in row.items()})
    commit(conn)
    return PlainTextResponse(buffer.getvalue(), media_type="text/csv; charset=utf-8")


@app.get("/api/export/sql")
def export_sql(entity: str = "tariffs", user=Depends(current), conn=Depends(db)):
    allow(user, ("accountant", "dba"), "выгрузку делают бухгалтер и администратор")
    if entity != "tariffs":
        raise HTTPException(400, "sql-выгрузка доступна для тарифов")
    rows = many(conn, "SELECT service_name, unit, rate, norm_value, premise_type, valid_from, valid_to, created_by FROM tariffs ORDER BY tariff_id")
    lines = ["-- выгрузка тарифов ДомОК+", "BEGIN;"]
    for row in rows:
        vals = []
        for key in row:
            value = row[key]
            if value is None:
                vals.append("NULL")
            elif isinstance(value, (int, float)):
                vals.append(str(value))
            else:
                vals.append("'" + str(value).replace("'", "''") + "'")
        lines.append(
            "INSERT INTO tariffs (service_name, unit, rate, norm_value, premise_type, valid_from, valid_to, created_by) VALUES ("
            + ", ".join(vals) + ");"
        )
    lines.append("COMMIT;")
    return PlainTextResponse("\n".join(lines), media_type="text/plain; charset=utf-8")


def parse_payments(raw: bytes) -> list[dict]:
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    required = {"account_number", "period_month", "amount"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise HTTPException(400, "в CSV нужны колонки account_number, period_month, amount, purpose")
    rows = []
    errors = []
    for index, row in enumerate(reader, start=2):
        item = {
            "account_number": (row.get("account_number") or "").strip(),
            "period_month": (row.get("period_month") or "").strip(),
            "amount": (row.get("amount") or "").strip().replace(",", "."),
            "purpose": (row.get("purpose") or "").strip(),
        }
        if not item["account_number"] or not item["period_month"]:
            errors.append({"line": index, "error": "пустой счёт или месяц"})
            continue
        try:
            if float(item["amount"]) <= 0:
                raise ValueError
        except ValueError:
            errors.append({"line": index, "error": "сумма должна быть больше нуля"})
            continue
        rows.append(item)
    return rows, errors


@app.post("/api/import/preview")
async def import_preview(file: UploadFile = File(...), user=Depends(current)):
    if user["role"] != "accountant":
        raise HTTPException(403, "импорт оплат делает бухгалтер")
    rows, errors = parse_payments(await file.read())
    return {"rows": rows, "errors": errors}


@app.post("/api/import/commit")
async def import_commit(file: UploadFile = File(...), user=Depends(current), conn=Depends(db)):
    if user["role"] != "accountant":
        raise HTTPException(403, "импорт оплат делает бухгалтер")
    rows, errors = parse_payments(await file.read())
    if errors:
        raise HTTPException(400, "в файле есть ошибки, импорт целиком отменён")
    conn.execute("CALL sp_import_payments(%s::jsonb)", (json.dumps(rows),))
    commit(conn)
    return {"inserted": len(rows)}


@app.post("/api/admin/role-check")
def role_check(user=Depends(current)):
    if user["role"] != "dba":
        raise HTTPException(403, "проверку прав запускает администратор")
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("SET ROLE role_operator")
        try:
            conn.execute(
                """
                INSERT INTO tariffs (service_name, unit, rate, valid_from, created_by)
                VALUES ('проверка прав', 'м2', 1, DATE '2030-01-01', 1)
                """
            )
            conn.rollback()
            return {"blocked": False, "message": "вставка прошла, это ошибка настройки прав"}
        except psycopg.Error as exc:
            conn.rollback()
            message = exc.diag.message_primary if exc.diag else str(exc)
            return {"blocked": True, "message": message}


@app.api_route("/svc/{full_path:path}", methods=["GET", "POST"])
async def proxy_stats(full_path: str, request: Request):
    base = os.environ.get("STATS_URL", "http://127.0.0.1:8001").rstrip("/")
    url = f"{base}/{full_path}"
    if request.url.query:
        url += "?" + request.url.query
    headers = {}
    if request.headers.get("authorization"):
        headers["Authorization"] = request.headers["authorization"]
    if request.headers.get("content-type"):
        headers["Content-Type"] = request.headers["content-type"]
    payload = await request.body()
    outgoing = urllib.request.Request(
        url,
        data=payload if request.method != "GET" else None,
        headers=headers,
        method=request.method,
    )
    try:
        with urllib.request.urlopen(outgoing, timeout=180) as incoming:
            return Response(content=incoming.read(), media_type=incoming.headers.get("content-type", "application/json"))
    except urllib.error.HTTPError as exc:
        return Response(content=exc.read(), status_code=exc.code, media_type="application/json")


web_root = os.environ.get("WEB_ROOT")
if web_root:
    app.mount("/", StaticFiles(directory=web_root, html=True), name="web")
