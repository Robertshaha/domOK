# -*- coding: utf-8 -*-
"""Полная сверка базы, ролей и сайта. Ничего не закрывает и ставки не затирает."""
import json
import urllib.error
import urllib.request
from urllib.parse import quote

import psycopg

BASE = "http://127.0.0.1:8080"
OUT = r"C:\Users\Robert\Desktop\соколова\domok\tests\full_audit.json"
results = []


def check(name, ok, detail=""):
    results.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})


def call(method, path, token=None, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = response.read()
            try:
                parsed = json.loads(payload.decode())
            except Exception:
                parsed = payload.decode("utf-8", "replace")[:300]
            return response.status, parsed
    except urllib.error.HTTPError as exc:
        payload = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(payload)
        except Exception:
            parsed = payload
        return exc.code, parsed


def login(name, password="Demo2026!"):
    status, data = call("POST", "/api/login", body={"login": name, "password": password})
    return status, data


def main():
    conn = psycopg.connect("postgresql://domok_owner@127.0.0.1:15432/domok", row_factory=psycopg.rows.dict_row)
    cur = conn.cursor()

    cur.execute("""
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
        ORDER BY 1
    """)
    tables = [row["relname"] for row in cur.fetchall()]
    subject = ["users", "buildings", "premises", "accounts", "residents", "resident_premises", "tariffs", "periods", "entries", "requests"]
    check("10 предметных таблиц", all(name in tables for name in subject), ",".join(tables))

    cur.execute("""
        SELECT conrelid::regclass::text AS tbl, confrelid::regclass::text AS ref, contype
        FROM pg_constraint
        WHERE contype = 'f' AND connamespace = 'public'::regnamespace
    """)
    fks = [(row["tbl"], row["ref"]) for row in cur.fetchall()]
    needed = [
        ("premises", "buildings"),
        ("accounts", "premises"),
        ("resident_premises", "residents"),
        ("resident_premises", "premises"),
        ("entries", "accounts"),
        ("entries", "periods"),
        ("entries", "tariffs"),
        ("requests", "premises"),
        ("requests", "users"),
        ("tariffs", "users"),
        ("periods", "users"),
    ]
    missing = [pair for pair in needed if pair not in fks and (pair[0], pair[1]) not in fks]
    # requests has two FKs to users; pair match is enough if one exists. Check each needed pair is present.
    missing = [pair for pair in needed if pair not in fks]
    check("внешние ключи на месте", not missing, missing or len(fks))

    cur.execute("""
        SELECT indexdef FROM pg_indexes
        WHERE schemaname = 'public' AND tablename = 'accounts' AND indexdef ILIKE '%UNIQUE%' AND indexdef ILIKE '%premise_id%'
    """)
    check("один счёт на помещение", cur.fetchone() is not None)

    cur.execute("SELECT COUNT(*) AS n FROM accounts a JOIN premises p ON p.premise_id = a.premise_id")
    check("каждый счёт указывает на помещение", cur.fetchone()["n"] == 5)

    cur.execute("""
        SELECT r.full_name, COUNT(*) AS n
        FROM resident_premises rp
        JOIN residents r ON r.resident_id = rp.resident_id
        GROUP BY r.full_name
        HAVING COUNT(*) > 1
    """)
    many = cur.fetchall()
    check("многие ко многим: житель в двух помещениях", any(row["n"] >= 2 for row in many), many)

    cur.execute("""
        SELECT premise_id, COUNT(*) AS n FROM resident_premises GROUP BY premise_id HAVING COUNT(*) > 1
    """)
    check("в одном помещении несколько жителей", cur.fetchone() is not None)

    cur.execute("SELECT COUNT(*) AS n FROM tariffs WHERE service_name = 'Содержание жилья'")
    check("две версии содержания жилья", cur.fetchone()["n"] >= 2)

    cur.execute("SELECT encode(password_hash::bytea, 'escape') AS h FROM users WHERE login = 'admin.volkov'")
    pwd = cur.fetchone()["h"]
    check("пароль хранится хэшем", pwd.startswith("$2") or "bf" in pwd or not pwd.startswith("Demo"), pwd[:12])

    cur.execute("SELECT phone_enc IS NOT NULL AS has, position('7903'::bytea in phone_enc) AS plain FROM residents WHERE resident_id = 1")
    phone = cur.fetchone()
    check("телефон жителя зашифрован", phone["has"] and phone["plain"] == 0)

    cur.execute("SELECT status FROM periods WHERE month = DATE '2026-12-01'")
    check("декабрь открыт", cur.fetchone()["status"] == "открыт")
    cur.execute("SELECT status FROM periods WHERE month = DATE '2026-10-01'")
    check("октябрь закрыт", cur.fetchone()["status"] == "закрыт")

    cur.execute("""
        SELECT round(v.debt, 2) AS view_debt, round(fn_account_balance(v.account_id), 2) AS fn_debt
        FROM v_debt v
        WHERE round(v.debt, 2) IS DISTINCT FROM round(fn_account_balance(v.account_id), 2)
    """)
    mismatch = cur.fetchall()
    check("долг представления совпадает с функцией", not mismatch, mismatch)

    cur.execute("SELECT round(SUM(debt), 2) AS debt FROM v_debt")
    check("сводный долг посчитан", cur.fetchone()["debt"] is not None, cur.fetchone() if False else "")
    cur.execute("SELECT round(SUM(debt), 2) AS debt FROM v_debt")
    debt = cur.fetchone()["debt"]
    check("сводный долг больше нуля", debt and debt > 0, debt)

    cur.execute("""
        SELECT COUNT(*) AS n FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public' AND p.proname IN (
            'fn_create_tariff','fn_save_period','fn_add_reading','fn_post_accrual',
            'sp_calculate_period','sp_import_payments','sp_close_period',
            'fn_assign_request','fn_register_account','fn_dba_adjust_amount','fn_audit'
        )
    """)
    check("процедуры и функции на месте", cur.fetchone()["n"] == 11)

    cur.execute("SELECT COUNT(*) AS n FROM pg_trigger WHERE tgname LIKE 'trg_audit_%' AND NOT tgisinternal")
    check("десять триггеров журнала", cur.fetchone()["n"] == 10)

    cur.execute("SELECT COUNT(*) AS n FROM information_schema.views WHERE table_schema = 'public' AND table_name LIKE 'v_%'")
    check("представления отчётов есть", cur.fetchone()["n"] >= 6)

    roles = {}
    for name in ("admin.volkov", "buh.orlova", "op.morozova", "master.lebedev", "work.plumber", "work.electric", "work.clean"):
        status, data = login(name)
        roles[name] = data.get("token") if status == 200 else None
        check(f"вход {name}", status == 200 and "token" in data, data.get("user", data).get("role") if isinstance(data, dict) else data)

    status, _ = login("op.morozova", "нет")
    check("чужой пароль отвергнут", status == 401, status)

    status, data = call("POST", "/api/register", body={"login": "ab", "password": "short", "full_name": "А", "phone": ""})
    check("короткая регистрация отвергнута", status == 400, data)

    status, data = call("GET", "/api/accounts?q=" + quote("ЛС-00012") + "&page_size=5", token=roles["op.morozova"])
    check("поиск счёта", status == 200 and data.get("rows"), data.get("rows", [])[:1])

    status, data = call("GET", "/api/buildings?sort=name", token=roles["admin.volkov"])
    names = [row["name"] for row in data.get("rows", [])] if isinstance(data, dict) else []
    check("сортировка корпусов", status == 200 and names == sorted(names), names)

    status, data = call("GET", "/api/accounts", token=roles["work.plumber"])
    check("сантехник не видит счета", status == 403, data)
    status, data = call("GET", "/api/residents", token=roles["work.electric"])
    check("электрик не видит жителей", status == 403, data)

    status, data = call("POST", "/api/tariffs", token=roles["admin.volkov"], body={
        "service_name": "Проверка аудита", "unit": "м2", "rate": 1, "premise_type": "жилое", "valid_from": "2032-01-01",
    })
    check("администратор не пишет тариф", status == 400, data)
    status, data = call("POST", "/api/tariffs", token=roles["master.lebedev"], body={
        "service_name": "Проверка аудита", "unit": "м2", "rate": 1, "premise_type": "жилое", "valid_from": "2032-02-01",
    })
    check("мастер не пишет тариф", status == 400, data)
    status, data = call("POST", "/api/tariffs", token=roles["op.morozova"], body={
        "service_name": "Проверка аудита", "unit": "м2", "rate": 1, "premise_type": "жилое", "valid_from": "2032-03-01",
    })
    check("оператор не пишет тариф", status == 400, data)

    status, data = call("POST", "/api/periods", token=roles["buh.orlova"], body={
        "month": "2026-10-15", "readings_from": "2026-10-01", "readings_to": "2026-10-25", "pay_due_date": "2026-11-10",
    })
    check("закрытый месяц бухгалтер не переписывает", status == 400, data)

    status, data = call("POST", "/api/users", token=roles["buh.orlova"], body={
        "login": "buh.try", "password": "Demo2026!", "full_name": "Чужой", "role": "operator", "is_active": True,
    })
    check("бухгалтер не заводит сотрудников", status in (400, 403), data)

    status, data = call("GET", "/api/audit", token=roles["op.morozova"])
    check("оператор не читает журнал", status == 403, data)
    status, data = call("GET", "/api/users", token=roles["master.lebedev"])
    check("мастер не ведёт сотрудников", status == 403, data)

    status, data = call("POST", "/api/requests", token=roles["buh.orlova"], body={
        "premise_id": 1, "work_type": "сантехника", "category": "сантехника", "priority": "низкий", "description": "не должна создаться",
    })
    check("бухгалтер не создаёт заявку", status == 400, data)

    status, data = call("GET", "/svc/stats/summary", token=roles["buh.orlova"])
    check("сводка статистики", status == 200 and "debt" in data and "open_accounts" in data, data)
    status, flow = call("GET", "/svc/stats/flow", token=roles["admin.volkov"])
    check("диаграмма месяцев", status == 200 and len(flow) >= 2, len(flow) if isinstance(flow, list) else flow)
    status, reqs = call("GET", "/svc/stats/requests", token=roles["master.lebedev"])
    check("диаграмма заявок", status == 200 and isinstance(reqs, list) and reqs, len(reqs) if isinstance(reqs, list) else reqs)
    status, debt_rows = call("GET", "/svc/stats/debt", token=roles["op.morozova"])
    check("долг по корпусам", status == 200 and isinstance(debt_rows, list) and len(debt_rows) >= 2, debt_rows)

    status, csv_text = call("GET", "/api/export/csv?entity=tariffs", token=roles["buh.orlova"])
    check("экспорт тарифов CSV", status == 200 and "service_name" in str(csv_text), str(csv_text)[:60])
    status, sql_text = call("GET", "/api/export/sql?entity=buildings", token=roles["admin.volkov"])
    check("экспорт SQL", status == 200 and "INSERT" in str(sql_text).upper(), str(sql_text)[:60])

    status, data = call("POST", "/api/admin/role-check", token=roles["admin.volkov"])
    check("SET ROLE оператора не пишет тариф", status == 200 and data.get("blocked"), data)
    status, data = call("POST", "/api/admin/role-check", token=roles["buh.orlova"])
    check("бухгалтер не запускает проверку роли СУБД", status == 403, data)

    status, data = call("POST", "/api/admin/adjust", token=roles["admin.volkov"], body={
        "entry_id": 1, "amount": 1, "protocol": "1",
    })
    check("короткий протокол не пускает правку", status == 400, data)

    status, files = call("GET", "/svc/admin/backups", token=roles["admin.volkov"])
    check("администратор видит копии", status == 200 and isinstance(files, list), type(files).__name__)
    status, files = call("GET", "/svc/admin/backups", token=roles["buh.orlova"])
    check("бухгалтер не видит копии", status == 403, files)

    status, me = call("GET", "/api/me", token=roles["work.clean"])
    check("клининг видит только свою сессию", status == 200 and me.get("user", {}).get("role") == "worker", me.get("user"))

    cur.execute("""
        SELECT COUNT(*) AS n FROM audit_log
        WHERE old_data::text ILIKE '%password_hash%' OR new_data::text ILIKE '%password_hash%'
           OR old_data::text ILIKE '%phone_enc%' OR new_data::text ILIKE '%phone_enc%'
    """)
    check("журнал не хранит хэш и шифр", cur.fetchone()["n"] == 0)

    conn.close()
    open(OUT, "w", encoding="utf-8").write(json.dumps(results, ensure_ascii=False, indent=2))
    failed = [item for item in results if not item["ok"]]
    print(f"{len(results) - len(failed)}/{len(results)}")
    for item in failed:
        print("FAIL", item["name"], item["detail"])
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
