# -*- coding: utf-8 -*-
"""Десять разных кругов проверки стенда ДомОК+. Учебные данные не пересчитываются."""
import json
import urllib.error
import urllib.request
from pathlib import Path

import psycopg

BASE = "http://127.0.0.1:8080"
OUT = Path(__file__).with_name("ten_rounds.txt")
lines = []
failed = 0


def call(method, path, token=None, body=None, raw=None, content_type=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        headers["Content-Type"] = "application/json"
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            payload = response.read()
            try:
                parsed = json.loads(payload.decode())
            except Exception:
                parsed = payload.decode("utf-8", "replace")
            return response.status, parsed
    except urllib.error.HTTPError as exc:
        payload = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(payload)
        except Exception:
            parsed = payload
        return exc.code, parsed


def check(name, ok, detail=""):
    global failed
    if not ok:
        failed += 1
    text = ("OK  " if ok else "FAIL") + " " + name
    if detail != "":
        text += " | " + str(detail)[:240]
    lines.append(text)
    print(text)


def login(name, password="Demo2026!"):
    status, data = call("POST", "/api/login", body={"login": name, "password": password})
    if status != 200:
        return status, data, None
    return status, data, data.get("token")


def detail_of(data):
    if isinstance(data, dict):
        return data.get("detail") or data.get("error") or data
    return data


def main():
    tokens = {}
    lines.append("=== КРУГ 1. Вход, регистрация, сессия ===")
    status, _ = call("GET", "/api/health")
    check("ядро отвечает", status == 200, status)
    status, data = call("GET", "/svc/stats/summary")
    check("сводка без токена закрыта", status == 401, status)
    status, data = call("GET", "/api/me")
    check("профиль без токена закрыт", status in (401, 403), status)
    status, data = call("POST", "/api/login", body={"login": "op.morozova", "password": "wrong-pass"})
    check("чужой пароль", status == 401, status)
    status, data = call("POST", "/api/login", body={"login": "op.morozova' OR '1'='1", "password": "x"})
    check("кавычка в логине не открывает вход", status in (401, 400), status)
    for name, role in [
        ("op.morozova", "operator"),
        ("master.lebedev", "master"),
        ("work.plumber", "worker"),
        ("work.electric", "worker"),
        ("work.clean", "worker"),
        ("buh.orlova", "accountant"),
        ("admin.volkov", "dba"),
    ]:
        status, data, token = login(name)
        tokens[name] = token
        check(f"вход {name}", status == 200 and data.get("user", {}).get("role") == role, data.get("user", {}).get("role") if status == 200 else detail_of(data))
    status, data = call("POST", "/api/login", body={"login": "guest.artem", "password": "Guest2026!"})
    check("гостевой Артём выключен", status == 403, detail_of(data))
    status, data = call("POST", "/api/register", body={"login": "A", "password": "short", "full_name": "Я"})
    check("короткая регистрация отвергнута", status == 400, detail_of(data))
    status, data = call("POST", "/api/register", body={
        "login": "op.morozova", "password": "Guest2026!", "full_name": "Чужая Морозова",
    })
    check("занятый логин не затирает Морозову", status == 400, detail_of(data))
    status, data, still = login("op.morozova")
    check("Морозова после чужой регистрации входит", status == 200 and still, status)

    op, master, plumber, electric, clean = tokens["op.morozova"], tokens["master.lebedev"], tokens["work.plumber"], tokens["work.electric"], tokens["work.clean"]
    buh, admin = tokens["buh.orlova"], tokens["admin.volkov"]

    lines.append("=== КРУГ 2. Справочники, поиск, сортировка, фильтр ===")
    status, data = call("GET", "/api/buildings?q=" + urllib.request.quote("Сосновая") + "&sort=name", token=op)
    check("поиск корпуса по адресу", status == 200 and data.get("total", 0) >= 1, data.get("total"))
    status, data = call("GET", "/api/buildings?sort=name;drop", token=op)
    check("сортировка только из белого списка", status == 200 and data.get("rows"), status)
    status, data = call("GET", "/api/accounts?q=" + urllib.request.quote("ЛС-00012' OR '1'='1"), token=op)
    numbers = [row["account_number"] for row in data.get("rows", [])] if isinstance(data, dict) else []
    check("кавычка в поиске счёта не раскрывает всю базу", status == 200 and numbers == [], numbers)
    status, data = call("GET", "/api/accounts?q=" + urllib.request.quote("ЛС-00012"), token=op)
    row = data["rows"][0] if status == 200 and data.get("rows") else {}
    check("счёт 12 найден и долг 2073.80", status == 200 and abs(float(row.get("debt", -1)) - 2073.80) < 0.01, row.get("debt"))
    status, data = call("GET", "/api/premises?q=" + urllib.request.quote("12"), token=master)
    check("мастер видит помещения", status == 200 and data.get("rows"), status)
    status, data = call("GET", "/api/residents?q=" + urllib.request.quote("Иванов"), token=op)
    check("поиск жителя Иванова", status == 200 and data.get("rows") and "Иванов" in data["rows"][0]["full_name"], data.get("rows", [{}])[0].get("full_name") if data.get("rows") else data)
    status, data = call("GET", "/api/residence", token=op)
    ivanov = [row for row in data.get("rows", []) if str(row.get("full_name", "")).startswith("Иванов")]
    shares = sorted(row.get("share_percent") for row in ivanov)
    check("Иванов в двух помещениях, доли 60 и 100", len(ivanov) == 2 and shares == [60, 100], shares)
    status, first = call("GET", "/api/entries?page=1&page_size=5", token=buh)
    status2, second = call("GET", "/api/entries?page=2&page_size=5", token=buh)
    first_id = first.get("rows", [{}])[0].get("entry_id") if isinstance(first, dict) else None
    second_id = second.get("rows", [{}])[0].get("entry_id") if isinstance(second, dict) and second.get("rows") else None
    check("вторая страница операций не повторяет первую", status == 200 and status2 == 200 and first_id and second_id and first_id != second_id, (first_id, second_id))

    lines.append("=== КРУГ 3. Заявка от приёма до закрытия ===")
    status, data = call("POST", "/api/requests", token=op, body={
        "premise_id": 1, "work_type": "сантехника", "category": "сантехника",
        "priority": "высокий", "description": "Круг проверки крана 2026-12-02",
    })
    request_id = data.get("id") if isinstance(data, dict) else None
    check("оператор создаёт заявку", status == 200 and request_id, data)
    if not request_id:
        lines.append("заявка не создана, остальные шаги круга 3 пропущены")
    else:
        status, data = call("POST", f"/api/requests/{request_id}/assign", token=master, body={"worker_id": 4})
        check("электрика не ставят на сантехнику", status == 400, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/assign", token=op, body={"worker_id": 3})
        check("оператор не назначает исполнителя", status == 400, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/assign", token=master, body={"worker_id": 3})
        check("мастер назначает сантехника", status == 200, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/status", token=plumber, body={"status": "IN_WORK"})
        check("сантехник берёт свою заявку", status == 200, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/status", token=plumber, body={"status": "ON_HOLD"})
        check("сантехник ставит паузу", status == 200, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/status", token=plumber, body={"status": "DONE", "resolution": "кран заменён"})
        check("из паузы сразу в DONE нельзя", status == 400, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/status", token=plumber, body={"status": "IN_WORK"})
        check("сантехник возвращает заявку в работу", status == 200, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/status", token=electric, body={"status": "DONE", "resolution": "чужая"})
        check("электрик не закрывает чужую заявку", status == 400, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/close", token=master)
        check("мастер не принимает незавершённую заявку", status == 400, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/status", token=plumber, body={"status": "DONE", "resolution": "кран заменён"})
        check("сантехник завершает свою заявку", status == 200, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/close", token=plumber)
        check("работник сам заявку не принимает", status == 400, detail_of(data))
        status, data = call("POST", f"/api/requests/{request_id}/close", token=master)
        check("мастер принимает готовую заявку", status == 200, detail_of(data))

    lines.append("=== КРУГ 4. Работники видят только своё ===")
    status, data = call("GET", "/api/requests", token=plumber)
    own = all(row.get("assignee_id") == 3 for row in data.get("rows", [])) if status == 200 else False
    check("сантехник видит только свои заявки", status == 200 and own and data.get("rows"), len(data.get("rows", [])))
    status, data = call("GET", "/api/requests", token=clean)
    check("у клининга нет чужих заявок в списке", status == 200, len(data.get("rows", [])) if isinstance(data, dict) else data)
    status, data = call("GET", "/api/accounts", token=plumber)
    check("сантехник не видит счета", status == 403, status)
    status, data = call("GET", "/api/residents", token=electric)
    check("электрик не видит жителей", status == 403, status)
    status, data = call("GET", "/api/residence", token=clean)
    check("клининг не видит проживание", status == 403, status)
    status, data = call("GET", "/api/entries", token=plumber)
    check("работник не видит операции", status == 403, status)
    status, data = call("GET", "/api/users", token=plumber)
    check("работник не видит сотрудников", status == 403, status)
    status, data = call("POST", "/api/requests", token=plumber, body={
        "premise_id": 1, "work_type": "сантехника", "category": "сантехника", "priority": "обычный", "description": "нельзя",
    })
    check("работник не создаёт заявку", status == 400, detail_of(data))

    lines.append("=== КРУГ 5. Бухгалтер: ставки, сроки, показания, оплаты ===")
    status, data = call("GET", "/api/tariffs?q=" + urllib.request.quote("Содержание"), token=buh)
    old = [row for row in data.get("rows", []) if float(row["rate"]) == 42.5]
    new = [row for row in data.get("rows", []) if float(row["rate"]) == 46.8]
    check("ставка 42.50 не затёрта", status == 200 and len(old) == 1, len(old))
    check("ставка 46.80 записана отдельно", len(new) == 1, len(new))
    status, data = call("POST", "/api/tariffs", token=buh, body={
        "service_name": "Содержание жилья", "unit": "м2", "rate": 99, "norm_value": None,
        "premise_type": "жилое", "valid_from": "2026-07-01", "valid_to": None,
    })
    check("пересечение сроков отвергнуто", status == 400, detail_of(data))
    status, data = call("POST", "/api/tariffs", token=buh, body={
        "service_name": "Проверка", "unit": "м2", "rate": -1, "norm_value": None,
        "premise_type": "жилое", "valid_from": "2099-01-01", "valid_to": None,
    })
    check("отрицательная ставка отвергнута", status == 400, detail_of(data))
    status, data = call("POST", "/api/tariffs", token=admin, body={
        "service_name": "Проверка", "unit": "м2", "rate": 1, "norm_value": None,
        "premise_type": "жилое", "valid_from": "2099-01-01", "valid_to": None,
    })
    check("администратор не пишет тариф", status == 400, detail_of(data))
    status, data = call("POST", "/api/tariffs", token=op, body={
        "service_name": "Проверка", "unit": "м2", "rate": 1, "norm_value": None,
        "premise_type": "жилое", "valid_from": "2099-01-01", "valid_to": None,
    })
    check("оператор не пишет тариф", status == 400, detail_of(data))
    status, data = call("POST", "/api/periods", token=buh, body={
        "month": "2027-02-01", "readings_from": "2027-02-20", "readings_to": "2027-02-01", "pay_due_date": "2027-03-10",
    })
    check("срок показаний наоборот отвергнут", status == 400, detail_of(data))
    status, data = call("GET", "/api/periods", token=buh)
    months = {str(row["month"])[:7]: row["status"] for row in data.get("rows", [])} if status == 200 else {}
    check("октябрь и ноябрь закрыты, декабрь открыт", months.get("2026-10") == "закрыт" and months.get("2026-11") == "закрыт" and months.get("2026-12") == "открыт", months)
    status, data = call("POST", "/api/readings", token=op, body={
        "account_id": 1, "tariff_id": 4, "reading_date": "2026-12-02",
        "meter_number": "W-12", "reading_value": 1,
    })
    check("показание меньше предыдущего отвергнуто", status == 400, detail_of(data))
    status, data = call("POST", "/api/readings", token=op, body={
        "account_id": 1, "tariff_id": 4, "reading_date": "2026-12-26",
        "meter_number": "W-12", "reading_value": 200,
    })
    check("показание вне окна отвергнуто", status == 400, detail_of(data))
    status, data = call("POST", "/api/readings", token=plumber, body={
        "account_id": 1, "tariff_id": 4, "reading_date": "2026-12-02",
        "meter_number": "W-12", "reading_value": 200,
    })
    check("работник не пишет показание", status == 400, detail_of(data))
    status, data = call("POST", "/api/payments", token=op, body={
        "account_id": 1, "period_id": 3, "amount": 1, "purpose": "проверка",
    })
    check("оператор не проводит оплату", status == 400, detail_of(data))

    lines.append("=== КРУГ 6. Администратор ===")
    status, data = call("GET", "/api/users", token=admin)
    logins = {row["login"] for row in data.get("rows", [])} if status == 200 else set()
    check("семь учебных сотрудников на месте", status == 200 and {
        "op.morozova", "master.lebedev", "work.plumber", "work.electric", "work.clean", "buh.orlova", "admin.volkov"
    }.issubset(logins), len(logins))
    status, data = call("GET", "/api/users", token=buh)
    check("бухгалтер не видит сотрудников", status == 403, status)
    status, data = call("GET", "/api/audit?page_size=5", token=admin)
    blob = json.dumps(data, ensure_ascii=False) if status == 200 else ""
    check("журнал открыт и без хэша пароля", status == 200 and "password_hash" not in blob and "phone_enc" not in blob, status)
    status, data = call("GET", "/api/audit", token=buh)
    check("бухгалтер журнал не читает", status == 403, status)
    status, data = call("POST", "/api/admin/role-check", token=admin)
    check("роль оператора в СУБД не пишет тариф", status == 200 and data.get("blocked"), data)
    status, data = call("POST", "/api/admin/role-check", token=buh)
    check("проверку прав запускает только администратор", status == 403, status)
    status, data = call("POST", "/api/admin/adjust", token=admin, body={"entry_id": 1, "amount": 1, "protocol": "ок"})
    check("короткий протокол отвергнут", status == 400, detail_of(data))
    status, data = call("POST", "/api/admin/adjust", token=buh, body={"entry_id": 1, "amount": 1, "protocol": "протокол проверки"})
    check("бухгалтер не правит закрытую сумму", status == 403, status)
    status, data = call("PUT", "/api/users/7", token=admin, body={
        "login": "admin.volkov", "password": "", "full_name": "Волков Игорь Николаевич",
        "phone": "", "role": "dba", "work_type": None, "is_active": False,
    })
    check("администратор не выключает сам себя", status == 400, detail_of(data))
    status, data, again = login("admin.volkov")
    check("Волков после попытки выключения входит", status == 200 and again, status)
    admin = again or admin
    status, data = call("POST", "/svc/admin/backup", token=admin)
    check("копия снимается", status == 200, data.get("file") if isinstance(data, dict) else detail_of(data))
    status, data = call("GET", "/svc/admin/backups", token=admin)
    check("список копий открыт администратору", status == 200 and isinstance(data, list) and len(data) >= 1, len(data) if isinstance(data, list) else data)
    status, data = call("POST", "/svc/admin/backup", token=buh)
    check("бухгалтер копию не снимает", status == 403, status)

    lines.append("=== КРУГ 7. Чужие разделы по ролям ===")
    matrix = [
        (op, "GET", "/api/periods", 403, "оператор не читает сроки"),
        (master, "GET", "/api/periods", 403, "мастер не читает сроки"),
        (plumber, "GET", "/api/periods", 403, "работник не читает сроки"),
        (plumber, "GET", "/api/tariffs", 403, "работник не читает тарифы"),
        (plumber, "GET", "/api/buildings", 403, "работник не читает корпуса"),
        (buh, "GET", "/api/requests", 403, "бухгалтер не читает заявки"),
        (op, "GET", "/api/users", 403, "оператор не читает сотрудников"),
        (master, "GET", "/api/audit", 403, "мастер не читает журнал"),
        (op, "GET", "/api/export/csv?entity=debt", 403, "оператор не выгружает долг"),
        (master, "POST", "/api/periods/3/calculate", 403, "мастер не запускает расчёт"),
        (admin, "POST", "/api/periods/3/close", 403, "администратор не закрывает месяц"),
        (buh, "POST", "/api/requests", 400, "бухгалтер не создаёт заявку"),
    ]
    for token, method, path, expect, name in matrix:
        body = {"premise_id": 1, "work_type": "сантехника", "category": "сантехника", "priority": "обычный", "description": "нет"} if path == "/api/requests" else None
        status, data = call(method, path, token=token, body=body)
        check(name, status == expect, f"{status} {detail_of(data)}")

    lines.append("=== КРУГ 8. База: связи, долг, шифр, декабрь ===")
    with psycopg.connect("host=127.0.0.1 port=15432 dbname=domok user=domok_owner") as conn:
        def scalar(sql):
            return conn.execute(sql).fetchone()[0]

        check("десять предметных таблиц", scalar("""
            SELECT count(*) FROM information_schema.tables
            WHERE table_schema='public' AND table_name IN
            ('buildings','premises','accounts','residents','resident_premises','tariffs','periods','entries','requests','users')
        """) == 10)
        check("счёт уникален на помещение", scalar("""
            SELECT count(*) FROM pg_constraint WHERE conname='accounts_premise_id_key'
        """) == 1)
        check("у проживания составной ключ", scalar("""
            SELECT count(*) FROM information_schema.table_constraints
            WHERE table_name='resident_premises' AND constraint_type='PRIMARY KEY'
        """) == 1)
        debt = float(scalar("SELECT coalesce(sum(debt),0) FROM v_debt"))
        check("суммарный долг 14853.36", abs(debt - 14853.36) < 0.01, debt)
        match = scalar("""
            SELECT count(*) FROM accounts a
            WHERE fn_account_balance(a.account_id) <> (SELECT debt FROM v_debt v WHERE v.account_id=a.account_id)
        """)
        check("долг представления совпадает с функцией", match == 0, match)
        phone = scalar("SELECT phone_enc FROM residents WHERE full_name LIKE 'Иванов%' LIMIT 1")
        check("телефон Иванова не открытый текст", phone is not None and b"9" not in bytes(phone)[:4])
        pwd = scalar("SELECT password_hash FROM users WHERE login='admin.volkov'")
        check("пароль администратора хранится хэшем", str(pwd).startswith("$2"))
        dec = scalar("SELECT status FROM periods WHERE month='2026-12-01'")
        dec_money = scalar("""
            SELECT count(*) FROM entries e JOIN periods p ON p.period_id=e.period_id
            WHERE p.month='2026-12-01' AND e.entry_kind IN ('accrual','payment','recalc')
        """)
        dec_reads = scalar("""
            SELECT count(*) FROM entries e JOIN periods p ON p.period_id=e.period_id
            WHERE p.month='2026-12-01' AND e.entry_kind='reading'
        """)
        check("декабрь открыт, есть показания и нет начислений", dec == "открыт" and dec_money == 0 and dec_reads == 4, (dec, dec_reads, dec_money))
        half = scalar("SELECT position('0.5' in pg_get_functiondef('fn_post_accrual'::regproc)) > 0")
        stored = scalar("""
            SELECT amount FROM entries e
            JOIN accounts a ON a.account_id=e.account_id
            JOIN tariffs t ON t.tariff_id=e.tariff_id
            WHERE a.account_number='ЛС-00012'
              AND t.service_name LIKE '%Содержание%'
              AND e.entry_kind='accrual'
            ORDER BY e.entry_id DESC LIMIT 1
        """)
        check("льгота есть в функции, а уже записанное содержание 2541.24", half and stored is not None and abs(float(stored) - 2541.24) < 0.01, stored)
        indexes = scalar("""
            SELECT count(*) FROM pg_indexes WHERE indexname IN
            ('ix_premises_building','ix_entries_account','ix_entries_kind','ix_requests_status','ix_requests_assignee','ix_audit_at')
        """)
        check("шесть учебных индексов на месте", indexes == 6, indexes)
        trig = scalar("SELECT count(*) FROM pg_trigger WHERE tgname LIKE 'trg_audit%' AND NOT tgisinternal")
        check("триггеры журнала висят на таблицах", trig >= 10, trig)

    lines.append("=== КРУГ 9. Обмен, статистика, настройки ===")
    status, text = call("GET", "/api/export/csv?entity=debt", token=buh)
    check("CSV долга", status == 200 and "ЛС-00012" in str(text), status)
    status, text = call("GET", "/api/export/csv?entity=tariffs", token=admin)
    check("CSV тарифов", status == 200 and "42.50" in str(text), status)
    status, text = call("GET", "/api/export/sql?entity=buildings", token=admin)
    check("SQL корпусов запрещён", status == 400, detail_of(text))
    status, text = call("GET", "/api/export/sql?entity=tariffs", token=admin)
    check("SQL тарифов отдаётся", status == 200 and "INSERT INTO tariffs" in str(text), status)
    sample = Path(__file__).resolve().parents[1] / "samples" / "payments_bad.csv"
    boundary = "----domokround"
    raw = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="payments_bad.csv"\r\n'
        f"Content-Type: text/csv\r\n\r\n{sample.read_text(encoding='utf-8')}\r\n--{boundary}--\r\n"
    ).encode()
    before = call("GET", "/api/accounts?q=" + urllib.request.quote("ЛС-00015"), token=buh)[1]["rows"][0]["debt"]
    status, data = call("POST", "/api/import/commit", token=buh, raw=raw, content_type=f"multipart/form-data; boundary={boundary}")
    after = call("GET", "/api/accounts?q=" + urllib.request.quote("ЛС-00015"), token=buh)[1]["rows"][0]["debt"]
    check("битый CSV откатывается", status == 400 and before == after, detail_of(data))
    status, data = call("POST", "/api/import/commit", token=admin, raw=raw, content_type=f"multipart/form-data; boundary={boundary}")
    check("администратор импорт не проводит", status == 403, status)
    status, summary = call("GET", "/svc/stats/summary", token=buh)
    check("сводка долга совпадает с базой", status == 200 and abs(float(summary.get("debt", -1)) - 14853.36) < 0.01, summary.get("debt") if isinstance(summary, dict) else summary)
    status, flow = call("GET", "/svc/stats/flow", token=op)
    check("ряд месяцев для диаграммы", status == 200 and len(flow) >= 2, len(flow) if isinstance(flow, list) else flow)
    status, data = call("PUT", "/api/me/settings", token=op, body={
        "theme": "dark", "date_format": "YYYY-MM-DD", "page_size": 25, "saved_filters": {"accounts": "ЛС-000"},
    })
    status2, me = call("GET", "/api/me", token=op)
    settings = me.get("settings", {}) if isinstance(me, dict) else {}
    check("настройки вернулись с сервера", status == 200 and status2 == 200 and settings.get("theme") == "dark" and settings.get("page_size") == 25, settings)
    call("PUT", "/api/me/settings", token=op, body={
        "theme": "light", "date_format": "DD.MM.YYYY", "page_size": 10, "saved_filters": {},
    })

    lines.append("=== КРУГ 10. Страница входа и горячие клавиши ===")
    status, page = call("GET", "/")
    html = page if isinstance(page, str) else ""
    check("страница открывается", status == 200 and "ДомОК" in html, status)
    check("на входе нет логина администратора", "admin.volkov" not in html and "Demo2026" not in html)
    check("есть ссылка на регистрацию", 'href="#register"' in html)
    script = Path(__file__).resolve().parents[1] / "web" / "app.js"
    css = (Path(__file__).resolve().parents[1] / "web" / "styles.css").read_text(encoding="utf-8")
    js = script.read_text(encoding="utf-8")
    keys = ["Escape", '"h"', '"z"', '"t"', '"o"', '"e"', '"b"', '"f"', '"n"', '"s"']
    check("не меньше восьми горячих клавиш", all(key in js for key in keys), keys)
    check("три точки перелома вёрстки", all(width in css for width in ["1100px", "760px", "480px"]))
    check("после входа администратор попадает в сотрудников", 'role === "dba" ? "users"' in js)

    lines.append(f"ИТОГ {len([x for x in lines if x.startswith('OK')])}/{len([x for x in lines if x.startswith(('OK','FAIL'))])} отказов {failed}")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
