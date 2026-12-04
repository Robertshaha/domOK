# -*- coding: utf-8 -*-
import json
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8080"
out = []

def call(method, path, token=None, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            try:
                return resp.status, json.loads(raw.decode())
            except Exception:
                return resp.status, raw.decode("utf-8", "replace")[:180]
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, raw[:180]

def login(name):
    _, data = call("POST", "/api/login", body={"login": name, "password": "Demo2026!"})
    return data["token"]

def check(name, ok, detail):
    out.append((ok, name, detail))
    print(("OK  " if ok else "FAIL") + " " + name)

admin = login("admin.volkov")
operator = login("op.morozova")
worker = login("work.plumber")
status, text = call("GET", "/api/export/sql?entity=tariffs", token=admin)
check("SQL тарифов", status == 200 and "INSERT INTO tariffs" in str(text), str(text)[:70])
status, data = call("POST", "/api/readings", token=operator, body={
    "account_id": 1, "tariff_id": 4, "reading_date": "2026-12-26",
    "meter_number": "W-12", "reading_value": 200,
})
check("показание вне окна отвергнуто", status == 400, data)
status, data = call("POST", "/api/requests/3/status", token=worker, body={"status": "IN_WORK", "resolution": None})
check("сантехник не берёт чужую заявку", status == 400, data)
status, data = call("POST", "/api/register", body={
    "login": "audit.guest", "password": "Guest2026!", "full_name": "Проверка Аудита", "phone": "",
})
check("регистрация создаёт запись", status == 200, data)
status, data = call("POST", "/api/login", body={"login": "audit.guest", "password": "Guest2026!"})
check("выключенная запись не входит", status == 403, data)
status, data = call("POST", "/svc/admin/backup", token=admin)
check("копия базы снимается", status == 200, data)
open(r"C:\Users\Robert\Desktop\соколова\domok\tests\edge_audit.txt", "w", encoding="utf-8").write(
    "\n".join(f"{'OK' if ok else 'FAIL'} {name} {detail}" for ok, name, detail in out)
)
if any(not ok for ok, _, _ in out):
    raise SystemExit(1)
