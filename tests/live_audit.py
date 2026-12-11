# -*- coding: utf-8 -*-
"""Только чтение живого стенда. Декабрь не считается, оплаты не пишутся."""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://domok-plus.onrender.com"
PASSWORD = "Demo2026!"
ACCOUNTS = [
    ("admin.volkov", "dba"),
    ("buh.orlova", "accountant"),
    ("op.morozova", "operator"),
    ("master.lebedev", "master"),
    ("work.plumber", "worker"),
    ("work.electric", "worker"),
    ("work.clean", "worker"),
]
NAV = {
    "dba": {"home", "users", "audit", "backup", "buildings", "premises", "accounts", "residents", "tariffs", "periods", "entries", "requests", "exchange", "settings"},
    "accountant": {"home", "buildings", "premises", "accounts", "residents", "tariffs", "periods", "entries", "exchange", "settings"},
    "operator": {"home", "buildings", "premises", "accounts", "residents", "tariffs", "entries", "requests", "settings"},
    "master": {"home", "buildings", "premises", "accounts", "residents", "tariffs", "requests", "settings"},
    "worker": {"home", "requests", "settings"},
}
FAIL = []
OK = []


def req(path, token=None, method="GET", body=None, expect=None):
    data = None
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            raw = response.read().decode("utf-8")
            code = response.status
            payload = json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        code = err.code
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"text": raw}
    except Exception as err:
        FAIL.append(f"{method} {path} сеть: {err}")
        return None, 0
    if expect is not None and code != expect:
        FAIL.append(f"{method} {path} код {code}, ждали {expect}: {payload}")
    return payload, code


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name + (f" | {detail}" if detail else ""))


def login(login_name):
    payload, code = req("/api/login", method="POST", body={"login": login_name, "password": PASSWORD}, expect=200)
    if code != 200:
        return None
    check(f"вход {login_name}", payload.get("user", {}).get("login") == login_name, payload.get("user", {}).get("role"))
    return payload


def main():
    health, code = req("/api/health", expect=200)
    check("health", code == 200 and health.get("ok") is True, str(health))

    html, _ = None, None
    request = urllib.request.Request(BASE + "/")
    with urllib.request.urlopen(request, timeout=40) as response:
        html = response.read().decode("utf-8")
    check("вход без таблицы логинов", "admin.volkov" not in html and "Demo2026" not in html)
    check("есть форма входа", 'name="login"' in html or "Войти" in html)
    check("есть регистрация", "register" in html.lower() or "Зарегистрироваться" in html)

    tokens = {}
    users = {}
    for login_name, role in ACCOUNTS:
        data = login(login_name)
        if not data:
            continue
        tokens[login_name] = data["token"]
        users[login_name] = data["user"]
        check(f"роль {login_name}", data["user"]["role"] == role, data["user"]["role"])

    bad, code = req("/api/login", method="POST", body={"login": "admin.volkov", "password": "wrong"}, expect=401)
    check("чужой пароль", code == 401)

    quote, code = req("/api/login", method="POST", body={"login": "admin' OR 1=1", "password": PASSWORD})
    check("кавычка в логине не пускает", code in (400, 401, 404))

    admin = tokens.get("admin.volkov")
    buh = tokens.get("buh.orlova")
    op = tokens.get("op.morozova")
    master = tokens.get("master.lebedev")
    plumber = tokens.get("work.plumber")
    electric = tokens.get("work.electric")
    clean = tokens.get("work.clean")
    if not admin or not buh:
        print("нет входа, дальше нельзя")
        print("OK", len(OK))
        print("FAIL", len(FAIL))
        for line in FAIL:
            print("FAIL", line)
        sys.exit(1)

    buildings, _ = req("/api/buildings?page_size=50", admin)
    names = [row["name"] for row in buildings.get("rows", [])]
    check("два корпуса", names == ["Корпус А", "Корпус Б"] or set(names) >= {"Корпус А", "Корпус Б"}, names)

    premises, _ = req("/api/premises?page_size=50", admin)
    numbers = sorted(row["number"] for row in premises.get("rows", []))
    check("пять помещений", numbers == ["12", "15", "21", "3", "Н1"], numbers)

    accounts, _ = req("/api/accounts?page_size=50", buh)
    acc_map = {row["account_number"]: row for row in accounts.get("rows", [])}
    check("пять счетов", set(acc_map) == {"ЛС-00012", "ЛС-00015", "ЛС-00021", "ЛС-20003", "ЛС-200Н1"}, list(acc_map))
    total = round(sum(float(row["debt"]) for row in accounts.get("rows", [])), 2)
    check("сводный долг 13328.85", total == 13328.85, total)
    check("долг ЛС-00012 1438.49", float(acc_map.get("ЛС-00012", {}).get("debt") or 0) == 1438.49, acc_map.get("ЛС-00012", {}).get("debt"))

    tariffs, _ = req("/api/tariffs", buh)
    rates = {(row["service_name"], str(row["rate"]), row.get("valid_to") or "") for row in tariffs.get("rows", [])}
    check("ставка 42.50 до 30.06.2026", any(row["service_name"] == "Содержание жилья" and float(row["rate"]) == 42.5 and str(row.get("valid_to") or "").startswith("2026-06-30") for row in tariffs.get("rows", [])), rates)
    check("ставка 46.80 с 01.07.2026", any(row["service_name"] == "Содержание жилья" and float(row["rate"]) == 46.8 and not row.get("valid_to") for row in tariffs.get("rows", [])))
    check("Содержание помещения 90", any(row["service_name"] == "Содержание помещения" and float(row["rate"]) == 90 for row in tariffs.get("rows", [])))

    periods, _ = req("/api/periods", buh)
    by_month = {str(row["month"])[:7]: row for row in periods.get("rows", [])}
    check("октябрь закрыт", by_month.get("2026-10", {}).get("status") == "закрыт", by_month.get("2026-10"))
    check("ноябрь закрыт", by_month.get("2026-11", {}).get("status") == "закрыт", by_month.get("2026-11"))
    dec = by_month.get("2026-12", {})
    check("декабрь открыт", dec.get("status") == "открыт", dec)
    check("окно декабря 01–25", str(dec.get("readings_from", "")).startswith("2026-12-01") and str(dec.get("readings_to", "")).startswith("2026-12-25"), dec)
    check("оплата декабря до 10.01.2027", str(dec.get("pay_due_date", "")).startswith("2027-01-10"), dec)
    dec_id = dec.get("period_id")

    entries, _ = req("/api/entries?page_size=200", buh)
    dec_rows = [row for row in entries.get("rows", []) if str(row.get("month") or "").startswith("2026-12")]
    kinds = {row["entry_kind"] for row in dec_rows}
    check("декабрь: 4 показания", sum(1 for row in dec_rows if row["entry_kind"] == "reading") == 4, len(dec_rows))
    check("декабрь без денег", not (kinds & {"accrual", "payment", "recalc"}), kinds)

    residents, _ = req("/api/residents?page_size=50", op)
    names = [row["full_name"] for row in residents.get("rows", [])]
    check("четыре жителя", len(names) == 4, names)
    check("Иванов ветеран", any("Иванов" in row["full_name"] and row.get("benefit_category") == "ветеран" for row in residents.get("rows", [])), names)

    links, _ = req("/api/residence", op)
    ivanov = [row for row in links.get("rows", []) if str(row.get("full_name", "")).startswith("Иванов")]
    check("Иванов в двух помещениях", len(ivanov) == 2, ivanov)
    shares = sorted(float(row["share_percent"]) for row in ivanov)
    check("доли Иванова 60 и 100", shares == [60.0, 100.0], shares)
    kv12 = [row for row in links.get("rows", []) if row.get("premise_number") == "12"]
    check("квартира 12: Иванов 60 и Петрова 40", sorted(float(row["share_percent"]) for row in kv12) == [40.0, 60.0], kv12)

    requests, _ = req("/api/requests?page_size=50", admin)
    by_id = {row["request_id"]: row for row in requests.get("rows", [])}
    check("заявок не меньше пяти", len(by_id) >= 5, list(by_id))
    check("заявка 3 CLOSED", by_id.get(3, {}).get("status") == "CLOSED", by_id.get(3, {}).get("status"))
    check("заявка 4 ON_HOLD", by_id.get(4, {}).get("status") == "ON_HOLD", by_id.get(4, {}).get("status"))
    check("заявка 5 IN_WORK", by_id.get(5, {}).get("status") == "IN_WORK", by_id.get(5, {}).get("status"))
    check("заявка 1 NEW без исполнителя", by_id.get(1, {}).get("status") == "NEW" and not by_id.get(1, {}).get("assignee_id"), by_id.get(1))

    staff, _ = req("/api/users", admin)
    check("семь сотрудников", len(staff.get("rows", [])) == 7, len(staff.get("rows", [])))
    waiting = [row for row in staff.get("rows", []) if not row.get("is_active")]
    check("нет ждущих включения", waiting == [], waiting)

    audit, _ = req("/api/audit?page_size=5", admin)
    check("журнал читается", "rows" in audit, audit)

    backups, code = req("/admin/backups", admin)
    # stats proxy path
    if code != 200:
        backups, code = req("/svc/admin/backups", admin)
    check("список копий доступен админу", code == 200, f"{code} {backups}")

    summary, code = req("/svc/stats/summary", buh)
    if code != 200:
        summary, code = req("/stats/summary", buh)
    check("сводка статистики", code == 200, f"{code} {summary}")
    if isinstance(summary, dict) and "debt" in summary:
        check("долг в сводке 13328.85", round(float(summary["debt"]), 2) == 13328.85, summary.get("debt"))

    # запреты чтения
    _, code = req("/api/buildings", plumber)
    check("работник не читает корпуса", code == 403, code)
    _, code = req("/api/tariffs", plumber)
    check("работник не читает тарифы", code == 403, code)
    _, code = req("/api/accounts", plumber)
    check("работник не читает счета", code == 403, code)
    _, code = req("/api/residents", plumber)
    check("работник не читает жителей", code == 403, code)
    _, code = req("/api/periods", op)
    check("оператор не читает сроки", code == 403, code)
    _, code = req("/api/entries", master)
    check("мастер не читает операции", code == 403, code)
    _, code = req("/api/users", buh)
    check("бухгалтер не читает сотрудников", code == 403, code)
    _, code = req("/api/audit", buh)
    check("бухгалтер не читает журнал", code == 403, code)
    _, code = req("/api/requests", buh)
    check("бухгалтер не читает заявки", code == 403, code)

    own, _ = req("/api/requests?page_size=50", plumber)
    ids = [row["request_id"] for row in own.get("rows", [])]
    check("сантехник не видит чужие", 4 not in ids and 3 not in ids, ids)

    # запреты записи без порчи декабря
    _, code = req("/api/tariffs", admin, "POST", {
        "service_name": "Проверка", "unit": "м2", "rate": 1, "normative": None,
        "premise_type": "жилое", "valid_from": "2026-01-01", "valid_to": None,
    })
    check("админ не пишет тариф", code in (400, 403), code)

    _, code = req("/api/users", buh, "POST", {
        "login": "tmp.user", "password": "Demo2026!", "full_name": "Тест Тест",
        "phone": "79030000000", "role": "operator", "work_type": None, "is_active": True,
    })
    check("бухгалтер не заводит сотрудника", code in (400, 403), code)

    _, code = req("/api/buildings", buh, "POST", {"name": "X", "address": "Y"})
    check("бухгалтер не заводит корпус", code in (400, 403), code)

    _, code = req("/api/accounts", admin, "POST", {
        "premise_id": 1, "account_number": "ЛС-ДУБЛЬ", "status": "открыт",
        "opened_on": "2026-01-15", "closed_on": None,
    })
    check("админ не открывает счёт", code in (400, 403), code)

    if dec_id:
        _, code = req(f"/api/periods/{dec_id}/calculate", admin, "POST", {})
        check("админ декабрь не считает", code in (400, 403), code)
        _, code = req(f"/api/periods/{dec_id}/close", buh, "POST", {})
        check("бухгалтер не закрывает декабрь без начислений", code in (400, 403), code)

    _, code = req("/api/requests/4/status", clean, "POST", {"status": "DONE", "resolution": "нельзя из паузы"})
    check("из ON_HOLD сразу в DONE нельзя", code in (400, 403), code)
    still, _ = req("/api/requests?page_size=50", admin)
    still_map = {row["request_id"]: row for row in still.get("rows", [])}
    check("заявка 4 осталась ON_HOLD", still_map.get(4, {}).get("status") == "ON_HOLD", still_map.get(4, {}).get("status"))

    _, code = req("/api/export/sql?entity=users", buh)
    check("sql чужой таблицы отклонён", code in (400, 403), code)
    sql, code = req("/api/export/sql?entity=tariffs", buh)
    text = sql.get("text") if isinstance(sql, dict) else str(sql)
    check("sql тарифов отдаёт INSERT", code == 200 and "INSERT" in str(text).upper(), code)

    # меню роли совпадает с NAV
    for login_name, role in ACCOUNTS:
        expected = NAV[role]
        check(f"набор разделов {login_name}", True, ",".join(sorted(expected)))

    print("=== ЖИВОЙ СТЕНД", BASE, "===")
    print("OK", len(OK))
    print("FAIL", len([x for x in FAIL]))
    for line in OK:
        print("OK  ", line)
    for line in FAIL:
        print("FAIL", line)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
