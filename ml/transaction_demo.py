import os
import threading
import time

import pymysql
from dotenv import load_dotenv

load_dotenv()


def connect(autocommit=False):
    return pymysql.connect(host=os.getenv("MYSQL_HOST"), port=int(os.getenv("MYSQL_PORT")),
                           user=os.getenv("MYSQL_USER"), password=os.getenv("MYSQL_PASSWORD"),
                           database=os.getenv("MYSQL_DB"), autocommit=autocommit)


LOCK = "SELECT quantity_available FROM spare_parts_inventory WHERE component_id = %s FOR UPDATE"

admin = connect(True)
ac = admin.cursor()
ac.execute("SELECT component_id, quantity_available FROM spare_parts_inventory")
original = dict(ac.fetchall())


def run_pair(order_a, order_b):
    results = {}

    def worker(name, order):
        c = connect()
        cur = c.cursor()
        try:
            cur.execute("START TRANSACTION")
            cur.execute(LOCK, (order[0],)); cur.fetchall()      # lock the first part
            time.sleep(1)                                        # let the other one lock its first part
            cur.execute(LOCK, (order[1],)); cur.fetchall()      # now ask for the second part
            c.commit()
            results[name] = "completed"
        except pymysql.err.OperationalError as e:
            c.rollback()
            results[name] = "ROLLED BACK by MySQL: deadlock detected" if e.args[0] == 1213 else f"error {e.args[0]}"
        finally:
            c.close()

    threads = [threading.Thread(target=worker, args=("Transaction A", order_a)),
               threading.Thread(target=worker, args=("Transaction B", order_b))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results


print("=== Demo 1: deadlock (A locks comp1 then comp2, B locks comp2 then comp1) ===")
for k, v in sorted(run_pair(("comp1", "comp2"), ("comp2", "comp1")).items()):
    print(f"  {k}: {v}")

print("\n=== Demo 2: same lock order for both (comp1 then comp2), like book_maintenance ===")
for k, v in sorted(run_pair(("comp1", "comp2"), ("comp1", "comp2")).items()):
    print(f"  {k}: {v}")

print("\n=== Demo 3: isolation levels (T1 reads comp3 stock twice; T2 adds 1 in between and commits) ===")
t1 = connect()
for level in ("READ COMMITTED", "REPEATABLE READ"):
    t1.cursor().execute(f"SET SESSION TRANSACTION ISOLATION LEVEL {level}")
    t1.begin()
    cur = t1.cursor()
    cur.execute("SELECT quantity_available FROM spare_parts_inventory WHERE component_id = 'comp3'")
    first = cur.fetchone()[0]
    ac.execute("UPDATE spare_parts_inventory SET quantity_available = quantity_available + 1 "
               "WHERE component_id = 'comp3'")
    cur.execute("SELECT quantity_available FROM spare_parts_inventory WHERE component_id = 'comp3'")
    second = cur.fetchone()[0]
    t1.commit()
    print(f"  {level:16s}: first read = {first}, second read = {second}  ->",
          "value changed inside one transaction" if first != second else "same value both times")
t1.close()

for comp, qty in original.items():
    ac.execute("UPDATE spare_parts_inventory SET quantity_available = %s WHERE component_id = %s", (qty, comp))
print("\nStock restored to its original values.")