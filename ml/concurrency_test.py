import os
import threading
import pymysql
from dotenv import load_dotenv

load_dotenv()

def conn():
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST"), port=int(os.getenv("MYSQL_PORT")),
        user=os.getenv("MYSQL_USER"), password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DB"), autocommit=True)

AT = "2026-12-01 10:00:00"
all_ok = True

for rnd in range(1, 6):
    c = conn(); cur = c.cursor()
    cur.execute("UPDATE spare_parts_inventory SET quantity_available = 1 WHERE component_id = 'comp2'")
    ids = []
    for machine in (1, 2):
        cur.execute("INSERT INTO alerts (machine_id, risk_score, likely_component_id, status, created_at) "
                    "VALUES (%s, 0.9, 'comp2', 'acknowledged', NOW())", (machine,))
        ids.append(cur.lastrowid)

    results, barrier = {}, threading.Barrier(2)

    def worker(alert_id):
        wc = conn(); wcur = wc.cursor()
        barrier.wait()  # both start at the same instant
        wcur.execute("CALL book_maintenance(%s, %s, @r)", (alert_id, AT))
        wcur.execute("SELECT @r")
        results[alert_id] = wcur.fetchone()[0]
        wc.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in ids]
    [t.start() for t in threads]; [t.join() for t in threads]

    booked = sum(1 for r in results.values() if r.startswith("BOOKED"))
    print(f"Round {rnd}: {list(results.values())}")
    all_ok = all_ok and booked == 1

    marks = ",".join(str(i) for i in ids)
    cur.execute(f"DELETE FROM maintenance_schedule WHERE alert_id IN ({marks})")
    cur.execute(f"DELETE FROM alert_audit WHERE alert_id IN ({marks})")
    cur.execute(f"DELETE FROM alerts WHERE alert_id IN ({marks})")
    cur.execute("UPDATE users SET availability_status = 'free' WHERE user_id > 0 AND role = 'technician'")
    cur.execute("UPDATE spare_parts_inventory SET quantity_available = 3 WHERE component_id = 'comp2'")
    c.close()

print("PASS: exactly one booking in every round" if all_ok else "FAIL: overbooking happened")