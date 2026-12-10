# Сводка, штат, тарифы и копии базы. Запуск из этой папки: uvicorn reports:app --port 8001
import base64
import hashlib
import hmac
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

import psycopg
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row

SECRET = os.environ.get("AUTH_SECRET", "domok-course-secret")


def read_token(token: str) -> dict:
    try:
        body, sig = token.split(".", 1)
        expected = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig):
            raise ValueError("bad sig")
        pad = "=" * (-len(body) % 4)
        data = json.loads(base64.urlsafe_b64decode(body + pad))
        if data["exp"] < time.time():
            raise ValueError("expired")
        return data
    except Exception as exc:
        raise HTTPException(401, "сессия недействительна") from exc

app = FastAPI(title="ДомОК+ статистика и резервные копии", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

DATABASE_URL = os.environ["DATABASE_URL"]
BACKUP_DIR = Path(os.environ.get("BACKUP_DIR", "/backups"))
LOG_FILE = BACKUP_DIR / "backup.log"


def pg_env():
    parsed = urlparse(DATABASE_URL.replace("postgres://", "postgresql://", 1))
    env = os.environ.copy()
    env["PGHOST"] = os.environ.get("PGHOST") or parsed.hostname or "127.0.0.1"
    env["PGPORT"] = os.environ.get("PGPORT") or str(parsed.port or 5432)
    env["PGUSER"] = os.environ.get("PGUSER") or unquote(parsed.username or "")
    env["PGPASSWORD"] = os.environ.get("PGPASSWORD") or unquote(parsed.password or "")
    env["PGDATABASE"] = os.environ.get("PGDATABASE") or unquote((parsed.path or "/domok").lstrip("/").split("?")[0])
    if os.environ.get("RENDER"):
        env["PGSSLMODE"] = "require"
    return env


def connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def require_user(authorization: str | None):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "нужен вход")
    return read_token(authorization[7:])


def require_dba(authorization: str | None):
    user = require_user(authorization)
    if user.get("role") != "dba":
        raise HTTPException(403, "резервные копии доступны администратору")
    return user


def write_log(line: str):
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now().isoformat(timespec='seconds')} {line}\n")


@app.get("/health")
def health():
    with connect() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"ok": True, "service": "stats"}


@app.get("/stats/summary")
def summary(authorization: str | None = Header(None)):
    require_user(authorization)
    with connect() as conn:
        debt = conn.execute("SELECT COALESCE(round(SUM(debt), 2), 0) AS debt FROM v_debt").fetchone()
        accounts = conn.execute("SELECT count(*) AS n FROM v_debt WHERE account_status = 'открыт'").fetchone()
        open_req = conn.execute("SELECT count(*) AS n FROM v_open_requests").fetchone()
        breached = conn.execute(
            "SELECT count(*) AS n FROM v_open_requests WHERE sla_breached"
        ).fetchone()
    return {
        "debt": float(debt["debt"]),
        "open_accounts": accounts["n"],
        "open_requests": open_req["n"],
        "sla_breached": breached["n"],
    }


@app.get("/stats/debt")
def debt(authorization: str | None = Header(None)):
    require_user(authorization)
    with connect() as conn:
        rows = conn.execute("SELECT building_name, debt, accounts FROM v_debt_by_building").fetchall()
    return [{**row, "debt": float(row["debt"])} for row in rows]


@app.get("/stats/requests")
def requests(authorization: str | None = Header(None)):
    require_user(authorization)
    with connect() as conn:
        rows = conn.execute("SELECT status, qty, breached FROM v_request_stats ORDER BY status").fetchall()
    return rows


@app.get("/stats/staff")
def staff(authorization: str | None = Header(None)):
    require_user(authorization)
    with connect() as conn:
        totals = conn.execute("SELECT * FROM v_staff_stats").fetchone()
        by_role = conn.execute("SELECT role, total, active_count, blocked_count, pending_count FROM v_staff_by_role ORDER BY role").fetchall()
    return {"totals": totals, "by_role": by_role}


@app.get("/stats/tariffs")
def tariff_stats(authorization: str | None = Header(None)):
    require_user(authorization)
    with connect() as conn:
        row = conn.execute("SELECT * FROM v_tariff_stats").fetchone()
        periods = conn.execute(
            """
            SELECT month, status, readings_from, readings_to, pay_due_date
            FROM periods ORDER BY month
            """
        ).fetchall()
    out_periods = []
    for item in periods:
        out_periods.append({
            "month": item["month"].isoformat(),
            "status": item["status"],
            "readings_from": item["readings_from"].isoformat(),
            "readings_to": item["readings_to"].isoformat(),
            "pay_due_date": item["pay_due_date"].isoformat(),
        })
    return {**row, "periods": out_periods}


@app.get("/stats/flow")
def flow(authorization: str | None = Header(None)):
    require_user(authorization)
    with connect() as conn:
        rows = conn.execute("SELECT month, accrued, paid FROM v_month_flow").fetchall()
    out = []
    for row in rows:
        out.append({
            "month": row["month"].isoformat(),
            "accrued": float(row["accrued"]),
            "paid": float(row["paid"]),
        })
    return out


@app.post("/admin/backup")
def backup(authorization: str | None = Header(None)):
    user = require_dba(authorization)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = "domok-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".dump"
    target = BACKUP_DIR / name
    env = pg_env()
    result = subprocess.run(
        ["pg_dump", "-h", env["PGHOST"], "-p", env["PGPORT"], "-U", env["PGUSER"],
         "-d", env["PGDATABASE"], "-Fc", "-f", str(target)],
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not target.exists():
        write_log(f"FAIL backup user={user['login']} code={result.returncode} {result.stderr[-400:]}")
        raise HTTPException(500, "pg_dump не выполнился")
    write_log(f"OK backup user={user['login']} file={name} bytes={target.stat().st_size}")
    return {"file": name, "bytes": target.stat().st_size}


@app.get("/admin/backups")
def backups(authorization: str | None = Header(None)):
    require_dba(authorization)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    files = []
    for path in sorted(BACKUP_DIR.glob("*.dump"), reverse=True):
        files.append({"file": path.name, "bytes": path.stat().st_size})
    return files


@app.get("/admin/log")
def log(authorization: str | None = Header(None)):
    require_dba(authorization)
    if not LOG_FILE.exists():
        return {"text": ""}
    return {"text": LOG_FILE.read_text(encoding="utf-8")[-8000:]}


@app.post("/admin/restore")
def restore(payload: dict, authorization: str | None = Header(None)):
    user = require_dba(authorization)
    name = Path(payload.get("file", "")).name
    target = BACKUP_DIR / name
    if not name.endswith(".dump") or not target.exists():
        raise HTTPException(400, "файл копии не найден")
    env = pg_env()
    host, port, pguser, db = env["PGHOST"], env["PGPORT"], env["PGUSER"], env["PGDATABASE"]
    subprocess.run(
        ["psql", "-h", host, "-p", port, "-U", pguser, "-d", db, "-c",
         "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
         "WHERE datname = current_database() AND pid <> pg_backend_pid();"],
        env=env,
        capture_output=True,
        text=True,
    )
    result = subprocess.run(
        ["pg_restore", "-h", host, "-p", port, "-U", pguser, "-d", db,
         "--clean", "--if-exists", "--no-owner", str(target)],
        env=env,
        capture_output=True,
        text=True,
    )
    write_log(f"restore user={user['login']} file={name} code={result.returncode}")
    if result.returncode != 0:
        raise HTTPException(500, "восстановление завершилось с ошибкой, смотрите журнал")
    return {"ok": True, "file": name}
