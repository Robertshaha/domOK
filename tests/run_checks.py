"""Проверки API ДомОК+. Результат пишется в tests/results.json."""
import json
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

BASE = "http://127.0.0.1:8080"
OUT = Path(__file__).with_name("results.json")
results = []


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
        with urllib.request.urlopen(request, timeout=30) as response:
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


def check(name, ok, detail):
    results.append({"name": name, "ok": bool(ok), "detail": str(detail)[:400]})
    print(("OK  " if ok else "FAIL") + " " + name)


def login(name):
    status, data = call("POST", "/api/login", body={"login": name, "password": "Demo2026!"})
    check(f"вход {name}", status == 200 and "token" in data, data if status != 200 else data["user"]["role"])
    return data.get("token")


def main():
    status, _ = call("GET", "/api/health")
    check("ядро отвечает", status == 200, status)

    bad, _ = call("POST", "/api/login", body={"login": "op.morozova", "password": "wrong-pass"})
    check("чужой пароль отвергнут", bad == 401, bad)

    operator = login("op.morozova")
    master = login("master.lebedev")
    worker = login("work.plumber")
    accountant = login("buh.orlova")
    admin = login("admin.volkov")

    status, data = call("GET", "/api/accounts?q=" + quote("ЛС-00012"), token=operator)
    check("поиск лицевого счёта", status == 200 and data["rows"], data.get("rows", data)[:1] if isinstance(data, dict) else data)

    status, data = call("POST", "/api/tariffs", token=admin, body={
        "service_name": "Проверка", "unit": "м2", "rate": 10, "norm_value": None,
        "premise_type": "жилое", "valid_from": "2031-01-01", "valid_to": None,
    })
    check("администратор не создаёт тариф", status == 400, data)

    status, data = call("POST", "/api/tariffs", token=accountant, body={
        "service_name": "Содержание жилья", "unit": "м2", "rate": 99, "norm_value": None,
        "premise_type": "жилое", "valid_from": "2026-07-01", "valid_to": None,
    })
    check("пересечение сроков тарифа отвергнуто", status == 400, data)

    status, data = call("GET", "/api/tariffs?q=" + quote("Содержание"), token=accountant)
    old = [row for row in data.get("rows", []) if row["rate"] == 42.5]
    check("старая ставка 42.50 на месте", status == 200 and len(old) == 1, len(old))

    status, data = call("GET", "/api/residence", token=operator)
    ivanov = [row for row in data.get("rows", []) if row["full_name"].startswith("Иванов")]
    check("многие ко многим: Иванов в двух помещениях", len(ivanov) == 2, len(ivanov))

    status, data = call("GET", "/api/accounts", token=worker)
    check("работник не видит лицевые счета", status == 403, data)

    status, data = call("POST", "/api/requests/2/assign", token=master, body={"worker_id": 4})
    check("электрика не назначают на сантехнику", status == 400, data)

    status, data = call("POST", "/api/requests", token=operator, body={
        "premise_id": 2, "work_type": "сантехника", "category": "сантехника",
        "priority": "обычный", "description": "Проверка крана в ходе испытаний",
    })
    check("оператор создаёт заявку", status == 200, data)
    new_id = data.get("id") if isinstance(data, dict) else None

    if new_id:
        status, data = call("POST", f"/api/requests/{new_id}/assign", token=master, body={"worker_id": 3})
        check("мастер назначает сантехника", status == 200, data)
        status, data = call("POST", f"/api/requests/{new_id}/close", token=master)
        check("закрыть без DONE нельзя", status == 400, data)

    status, data = call("POST", "/api/readings", token=operator, body={
        "account_id": 1, "tariff_id": 4, "reading_date": "2026-12-02",
        "meter_number": "W-12", "reading_value": 1,
    })
    check("показание меньше предыдущего отвергнуто", status == 400, data)

    sample = Path(__file__).resolve().parents[1] / "samples" / "payments_bad.csv"
    boundary = "----domoktest"
    raw = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="payments_bad.csv"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
        f"{sample.read_text(encoding='utf-8')}\r\n"
        f"--{boundary}--\r\n"
    ).encode()
    before, debt_before = call("GET", "/api/accounts?q=" + quote("ЛС-00015"), token=accountant)
    status, data = call(
        "POST", "/api/import/commit", token=accountant, raw=raw,
        content_type=f"multipart/form-data; boundary={boundary}",
    )
    after, debt_after = call("GET", "/api/accounts?q=" + quote("ЛС-00015"), token=accountant)
    same = before == 200 and after == 200 and debt_before["rows"][0]["debt"] == debt_after["rows"][0]["debt"]
    check("ошибочный импорт откатывается целиком", status == 400 and same, data)

    status, summary = call("GET", "/svc/stats/summary", token=accountant)
    check("сервис статистики отвечает", status == 200 and "debt" in summary, summary)
    status, flow = call("GET", "/svc/stats/flow", token=accountant)
    check("есть ряд начислений и оплат", status == 200 and len(flow) >= 2, flow)
    status, csv_text = call("GET", "/api/export/csv?entity=debt", token=accountant)
    check("экспорт CSV", status == 200 and "account_number" in str(csv_text), str(csv_text)[:80])

    status, data = call("POST", "/api/admin/role-check", token=admin)
    check("роль оператора в СУБД не пишет тариф", status == 200 and data.get("blocked"), data)

    status, data = call("POST", "/api/login", body={"login": "blocked.petrov", "password": "Demo2026!"})
    check("заблокированный не входит", status == 403 and "заблокирована" in str(data), data)

    status, html = call("GET", "/app.js")
    check("на входе нет таблицы логинов", status == 200 and "admin.volkov" not in str(html) and "Demo2026" not in str(html), status)

    status, staff = call("GET", "/svc/stats/staff", token=admin)
    totals = staff.get("totals") if isinstance(staff, dict) else {}
    check("статистика штата", status == 200 and totals.get("blocked_count", 0) >= 1 and totals.get("total", 0) >= 8, staff)

    status, tstat = call("GET", "/svc/stats/tariffs", token=accountant)
    check("статистика тарифов", status == 200 and tstat.get("active_count", 0) >= 1, tstat)

    status, data = call("POST", "/api/users/8/block", token=operator, body={"reason": "попытка оператора"})
    check("оператор не блокирует", status in (400, 403), data)

    status, data = call("POST", f"/api/users/{3}/block", token=admin, body={"reason": "аб"})
    check("короткая причина блокировки отвергнута", status == 400, data)

    status, data = call("PUT", "/api/me/settings", token=operator, body={
        "theme": "dark", "date_format": "DD.MM.YYYY", "page_size": 10, "saved_filters": {"accounts": "ЛС"},
    })
    check("настройки хранятся на сервере", status == 200, data)
    call("PUT", "/api/me/settings", token=operator, body={
        "theme": "light", "date_format": "DD.MM.YYYY", "page_size": 10, "saved_filters": {},
    })

    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [item for item in results if not item["ok"]]
    print(f"итог {len(results) - len(failed)}/{len(results)}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
