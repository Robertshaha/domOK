# -*- coding: utf-8 -*-
"""Сверяет контрольные суммы записки с базой. Печатает только совпало или нет."""
import psycopg

EXPECTED = {
    ("ЛС-00012", "2026-10", "Содержание жилья", "accrual"): 2541.24,
    ("ЛС-00012", "2026-10", "Холодная вода", "accrual"): 505.08,
    ("ЛС-00012", "2026-10", "Электроэнергия", "accrual"): 1028.80,
    ("ЛС-00012", "2026-11", "Содержание жилья", "accrual"): 2541.24,
    ("ЛС-00012", "2026-11", "Холодная вода", "accrual"): 448.96,
    ("ЛС-00012", "2026-11", "Электроэнергия", "accrual"): 1157.40,
    ("ЛС-200Н1", "2026-10", "Содержание нежилого", "accrual"): 2520.00,
    ("ЛС-200Н1", "2026-11", "Содержание нежилого", "accrual"): 2520.00,
}

conn = psycopg.connect("host=127.0.0.1 port=15432 dbname=domok user=domok_owner")
rows = conn.execute(
    """
    SELECT a.account_number, to_char(p.month, 'YYYY-MM'), t.service_name, e.entry_kind, e.amount::float
    FROM entries e
    JOIN accounts a ON a.account_id = e.account_id
    JOIN periods p ON p.period_id = e.period_id
    JOIN tariffs t ON t.tariff_id = e.tariff_id
    WHERE e.entry_kind = 'accrual'
    """
).fetchall()
found = {(a, m, s, k): v for a, m, s, k, v in rows}
bad = 0
for key, amount in EXPECTED.items():
    actual = found.get(key)
    ok = actual is not None and abs(actual - amount) < 0.01
    bad += not ok
    print(("OK  " if ok else "FAIL") + " " + "|".join(key))
debts = dict(conn.execute("SELECT account_number, debt::float FROM v_debt").fetchall())
for number, amount in {
    "ЛС-00012": 2073.80,
    "ЛС-00015": 2557.04,
    "ЛС-00021": 7702.52,
    "ЛС-20003": 0,
    "ЛС-200Н1": 2520.00,
}.items():
    actual = debts.get(number)
    ok = actual is not None and abs(actual - amount) < 0.01
    bad += not ok
    print(("OK  " if ok else "FAIL") + " debt " + number)
names = conn.execute(
    """
    SELECT DISTINCT t.service_name, t.premise_type, t.rate::float
    FROM tariffs t
    WHERE t.rate = 90
    """
).fetchall()
print("rate90", names)
