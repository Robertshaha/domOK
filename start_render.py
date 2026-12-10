# -*- coding: utf-8 -*-
"""Один процесс для Render: база, статистика, ядро и страницы."""
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
DB_DIR = ROOT / "db"


def database_url():
    url = os.environ["DATABASE_URL"]
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if os.environ.get("RENDER") and "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def pg_env():
    parsed = urlparse(database_url())
    env = os.environ.copy()
    env["PGHOST"] = parsed.hostname or "127.0.0.1"
    env["PGPORT"] = str(parsed.port or 5432)
    env["PGUSER"] = unquote(parsed.username or "")
    env["PGPASSWORD"] = unquote(parsed.password or "")
    env["PGDATABASE"] = unquote((parsed.path or "/domok").lstrip("/").split("?")[0])
    if os.environ.get("RENDER"):
        env["PGSSLMODE"] = "require"
    env["DATABASE_URL"] = database_url()
    return env


def psql(*args, check=True):
    return subprocess.run(
        ["psql", database_url(), "-v", "ON_ERROR_STOP=1", *args],
        env=pg_env(),
        check=check,
        capture_output=True,
        text=True,
    )


def wait_db():
    for _ in range(60):
        result = psql("-tAc", "SELECT 1", check=False)
        if result.returncode == 0 and "1" in (result.stdout or ""):
            return
        time.sleep(2)
    sys.stderr.write(result.stderr or "база не отвечает\n")
    raise SystemExit("база не отвечает")


def scalar(query):
    result = psql("-tAc", query, check=False)
    return (result.stdout or "").strip()


def apply_sql(name):
    path = DB_DIR / name
    result = psql("-f", str(path), check=False)
    if result.returncode != 0:
        sys.stderr.write(result.stderr or "")
        raise SystemExit(f"не применился {name}")
    print("ok", name, flush=True)


def init_db():
    if scalar("SELECT to_regclass('public.users')") != "users":
        apply_sql("01_schema.sql")
        apply_sql("02_logic.sql")
        apply_sql("03_security.sql")
    if scalar("SELECT 1 FROM users WHERE login = 'admin.volkov'") != "1":
        apply_sql("04_seed.sql")
    apply_sql("05_admin.sql")
    apply_sql("06_host.sql")
    apply_sql("07_staff.sql")


def main():
    os.environ["DATABASE_URL"] = database_url()
    os.environ.setdefault("PHONE_KEY", "domok-phone-key")
    os.environ.setdefault("AUTH_SECRET", "domok-course-secret")
    os.environ.setdefault("WEB_ROOT", str(ROOT / "web"))
    os.environ.setdefault("STATS_URL", "http://127.0.0.1:8001")
    os.environ.setdefault("BACKUP_DIR", "/tmp/domok-backups")
    os.environ.update(pg_env())
    Path(os.environ["BACKUP_DIR"]).mkdir(parents=True, exist_ok=True)
    wait_db()
    init_db()
    stats = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "reports:app", "--host", "127.0.0.1", "--port", "8001"],
        cwd=ROOT / "services" / "stats",
        env=os.environ.copy(),
    )
    time.sleep(1)
    if stats.poll() is not None:
        raise SystemExit("сервис статистики не стартовал")
    port = os.environ.get("PORT", "8080")
    os.chdir(ROOT / "services" / "core")
    os.execvpe(
        sys.executable,
        [sys.executable, "-m", "uvicorn", "api:app", "--host", "0.0.0.0", "--port", port],
        os.environ.copy(),
    )


if __name__ == "__main__":
    main()
