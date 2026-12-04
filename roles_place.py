# -*- coding: utf-8 -*-
"""Кто что может менять и какие пустые значения база отвергает. Декабрь не считается."""
import json
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8080"
OUT = Path(__file__).with_name("roles_place.txt")
lines = []
failed = 0


def call(method, path, token=None, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read()
            try:
                parsed = json.loads(payload.decode())
            except Exception:
                parsed = payload.decode("utf-8", "replace")[:180]
            return response.status, parsed
    except urllib.error.HTTPError as exc:
        payload = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(payload)
        except Exception:
            parsed = payload[:180]
        return exc.code, parsed


def text_of(data):
    if isinstance(data, dict):
        return str(data.get("error") or data.get("detail") or data)
    return str(data)


def check(name, ok, detail=""):
    global failed
    if not ok:
        failed += 1
    lines.append(("OK  " if ok else "FAIL") + " " + name + (" | " + str(detail)[:180] if detail != "" else ""))


def login(name):
    status, data = call("POST", "/api/login", body={"login": name, "password": "Demo2026!"})
    if status != 200:
        raise SystemExit(name)
    return data["token"]


def main():
    tokens = {name: login(name) for name in (
        "admin.volkov", "buh.orlova", "op.morozova", "master.lebedev",
        "work.plumber", "work.electric", "work.clean",
    )}
    admin, buh, op, master = tokens["admin.volkov"], tokens["buh.orlova"], tokens["op.morozova"], tokens["master.lebedev"]
    plumber = tokens["work.plumber"]

    status, data = call("POST", "/api/buildings", token=admin, body={"name": "", "address": "ул. Пустая"})
    check("пустой корпус отвергнут", status == 400 and "название" in text_of(data), text_of(data))
    status, data = call("POST", "/api/buildings", token=buh, body={"name": "Чужой", "address": "нет"})
    check("бухгалтер не заводит корпус", status == 400, text_of(data))
    status, data = call("POST", "/api/buildings", token=op, body={"name": "Чужой", "address": "нет"})
    check("оператор не заводит корпус", status == 400, text_of(data))
    status, created = call("POST", "/api/buildings", token=admin, body={"name": "Корпус проверки", "address": "ул. Проверочная, 1"})
    building_id = created.get("id") if isinstance(created, dict) else None
    check("администратор заводит корпус", status == 200 and building_id, created)
    if building_id:
        status, data = call("PUT", f"/api/buildings/{building_id}", token=admin, body={"name": "Корпус проверки 2", "address": "ул. Проверочная, 2"})
        check("администратор правит корпус", status == 200, data)
        status, data = call("DELETE", f"/api/buildings/{building_id}", token=admin)
        check("администратор удаляет пустой корпус", status == 200, data)

    status, data = call("POST", "/api/premises", token=admin, body={
        "building_id": 1, "entrance_no": 1, "number": "99", "premise_type": "жилое", "area_m2": 0,
    })
    check("нулевая площадь отвергнута", status == 400, text_of(data))
    status, data = call("POST", "/api/premises", token=admin, body={
        "building_id": 1, "entrance_no": 0, "number": "99", "premise_type": "жилое", "area_m2": 10,
    })
    check("нулевой подъезд отвергнут", status == 400, text_of(data))
    status, data = call("POST", "/api/premises", token=buh, body={
        "building_id": 1, "entrance_no": 1, "number": "99", "premise_type": "жилое", "area_m2": 10,
    })
    check("бухгалтер не заводит помещение", status == 400, text_of(data))

    status, data = call("POST", "/api/accounts", token=buh, body={
        "premise_id": 1, "account_number": "ЛС-ПОВТОР", "status": "открыт", "opened_on": "2026-12-01", "closed_on": None,
    })
    check("второй счёт на то же помещение отвергнут", status == 400, text_of(data))
    status, data = call("POST", "/api/accounts", token=buh, body={
        "premise_id": 1, "account_number": "ЛС-ЗАКР", "status": "закрыт", "opened_on": "2026-12-01", "closed_on": None,
    })
    check("закрытый счёт без даты отвергнут", status == 400, text_of(data))
    status, data = call("POST", "/api/accounts", token=admin, body={
        "premise_id": 1, "account_number": "ЛС-АДМИН", "status": "открыт", "opened_on": "2026-12-01", "closed_on": None,
    })
    check("администратор не открывает лицевой счёт", status == 400, text_of(data))

    status, data = call("POST", "/api/residents", token=admin, body={"full_name": "Новый Житель", "phone": "", "benefit_category": ""})
    check("администратор не заводит жителя", status == 400, text_of(data))
    status, data = call("POST", "/api/residents", token=op, body={"full_name": "Я", "phone": "", "benefit_category": ""})
    check("короткое ФИО жителя отвергнуто", status == 400, text_of(data))
    status, data = call("POST", "/api/residence", token=op, body={
        "resident_id": 1, "premise_id": 1, "relation_type": "собственник", "share_percent": 0, "valid_from": "2026-01-01", "valid_to": None,
    })
    check("нулевая доля отвергнута", status == 400, text_of(data))
    status, data = call("POST", "/api/residence", token=master, body={
        "resident_id": 1, "premise_id": 1, "relation_type": "собственник", "share_percent": 10, "valid_from": "2026-01-01", "valid_to": None,
    })
    check("мастер не селит жителя", status == 400, text_of(data))

    status, data = call("POST", "/api/users", token=admin, body={
        "login": "ab", "password": "123", "full_name": "Короткий", "role": "operator", "work_type": None, "is_active": True,
    })
    check("короткий пароль сотрудника отвергнут", status == 400, text_of(data))
    status, data = call("POST", "/api/users", token=admin, body={
        "login": "work.temp", "password": "Demo2026!", "full_name": "Без вида", "role": "worker", "work_type": None, "is_active": True,
    })
    check("работник без вида работ отвергнут", status == 400, text_of(data))
    status, data = call("POST", "/api/users", token=buh, body={
        "login": "buh.temp", "password": "Demo2026!", "full_name": "Чужой Бухгалтер", "role": "operator", "is_active": True,
    })
    check("бухгалтер не заводит сотрудника", status == 403, status)

    for name, token in tokens.items():
        status, data = call("GET", "/api/me", token=token)
        check(f"профиль {name}", status == 200 and data.get("user", {}).get("login") == name, status)

    status, _ = call("GET", "/api/requests", token=buh)
    check("бухгалтер заявки не ведёт", status == 403, status)
    status, data = call("GET", "/api/requests", token=plumber)
    check("сантехник видит только своё", status == 200 and data.get("rows") and all(row.get("assignee_id") == 3 for row in data["rows"]), len(data.get("rows", [])))
    status, _ = call("GET", "/api/entries", token=master)
    check("мастер операции не читает", status == 403, status)
    status, _ = call("GET", "/api/periods", token=admin)
    check("администратор сроки читает", status == 200, status)
    status, _ = call("POST", "/api/periods/3/calculate", token=admin)
    check("администратор декабрь не считает", status == 403, status)
    status, summary = call("GET", "/svc/stats/summary", token=admin)
    check("долг не изменился", status == 200 and abs(float(summary.get("debt", -1)) - 14853.36) < 0.01, summary.get("debt") if isinstance(summary, dict) else summary)

    lines.append(f"итог отказов {failed}")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
