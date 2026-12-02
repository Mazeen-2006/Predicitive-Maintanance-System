import os
import pymysql
from dotenv import load_dotenv

load_dotenv()


def connect(user, password):
    return pymysql.connect(host=os.getenv("MYSQL_HOST"), port=int(os.getenv("MYSQL_PORT")),
                           user=user, password=password, database=os.getenv("MYSQL_DB"), autocommit=True)


def attempt(label, user, password, sql, args=None):
    try:
        c = connect(user, password)
        cur = c.cursor()
        cur.execute(sql, args)
        rows = cur.fetchall() if cur.description else None
        c.close()
        print(f"[ALLOWED] {label}" + (f" -> {len(rows)} row(s)" if rows is not None else ""))
    except Exception as e:
        print(f"[DENIED ] {label} -> {str(e)[:70]}")


admin = connect(os.getenv("MYSQL_USER"), os.getenv("MYSQL_PASSWORD"))
ac = admin.cursor()
ac.execute("INSERT INTO alerts (machine_id, risk_score, likely_component_id, status, created_at) "
           "VALUES (1, 0.9, 'comp1', 'scheduled', NOW())")
aid = ac.lastrowid
ac.execute("INSERT INTO maintenance_schedule (alert_id, technician_id, part_id, scheduled_start, status) "
           "VALUES (%s, (SELECT user_id FROM users WHERE username='m.khan'), "
           "(SELECT part_id FROM spare_parts_inventory WHERE component_id='comp1'), NOW(), 'scheduled')", (aid,))
sid = ac.lastrowid
print(f"Test job {sid} belongs to technician m.khan\n")

T, M, S = ("t.rao", "tech123"), ("m.khan", "tech123"), ("r.sharma", "sup123")
for name in ("t.rao", "m.khan"):
    ac.execute("SELECT COUNT(*) FROM maintenance_schedule s JOIN users u ON u.user_id = s.technician_id "
               "WHERE u.username = %s", (name,))
    expected = ac.fetchone()[0]
    tc = connect(name, "tech123")
    tcur = tc.cursor()
    tcur.execute("SELECT COUNT(*) FROM v_my_jobs")
    got = tcur.fetchone()[0]
    tc.close()
    print(f"{name}: the view shows {got} jobs, he really has {expected} ->",
          "OK" if got == expected else "PROBLEM")
attempt("t.rao reads password hashes", *T, "SELECT password_hash FROM users")
attempt("t.rao edits an alert directly", *T, "UPDATE alerts SET status='open'")
attempt("t.rao starts m.khan's job", *T, "CALL start_job(%s)", (sid,))
attempt("m.khan starts his job", *M, "CALL start_job(%s)", (sid,))
attempt("m.khan completes his job", *M, "CALL complete_job(%s, 'fault_confirmed', 'security test')", (sid,))
attempt("r.sharma lists technicians", *S, "SELECT username, shift_name FROM users")
attempt("r.sharma reads password hashes", *S, "SELECT password_hash FROM users")
attempt("r.sharma deletes alerts", *S, "DELETE FROM alerts")

ac.execute("SELECT status FROM alerts WHERE alert_id=%s", (aid,))
print("\nAlert status after m.khan finished:", ac.fetchone()[0], "(trigger should make it 'resolved')")
ac.execute("SELECT availability_status FROM users WHERE username='m.khan'")
print("m.khan availability:", ac.fetchone()[0])

ac.execute("DELETE FROM maintenance_schedule WHERE schedule_id=%s", (sid,))
ac.execute("DELETE FROM alert_audit WHERE alert_id=%s", (aid,))
ac.execute("DELETE FROM alerts WHERE alert_id=%s", (aid,))
ac.execute("DELETE FROM maintenance_log WHERE event_time > NOW() - INTERVAL 5 MINUTE")
print("Test data cleaned up.")