# -*- coding: utf-8 -*-
import psycopg

conn = psycopg.connect("host=127.0.0.1 port=15432 dbname=domok user=domok_owner")
rows = conn.execute(
    """
    DELETE FROM requests
    WHERE description = 'Круг проверки крана 2026-12-02' AND status = 'CLOSED'
    RETURNING request_id
    """
).fetchall()
conn.commit()
print("removed", [row[0] for row in rows])
