import os
import statistics
import time
from datetime import datetime

import pandas as pd
import pymysql
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import create_engine
from urllib.parse import quote_plus

load_dotenv()
conn = pymysql.connect(host=os.getenv("MYSQL_HOST"), port=int(os.getenv("MYSQL_PORT")),
                       user=os.getenv("MYSQL_USER"), password=os.getenv("MYSQL_PASSWORD"),
                       database=os.getenv("MYSQL_DB"), autocommit=True)
cur = conn.cursor()
dcur = conn.cursor(pymysql.cursors.DictCursor)
mongo = MongoClient(os.getenv("MONGO_URI"))[os.getenv("MONGO_DB")]
engine = create_engine(
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{quote_plus(os.getenv('MYSQL_PASSWORD'))}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)

# ---------- benchmark copy of telemetry in MySQL (benchmark only) ----------
cur.execute("""CREATE TABLE IF NOT EXISTS telemetry_bench (
  machine_id INT NOT NULL, ts DATETIME NOT NULL,
  volt DOUBLE, rotate DOUBLE, pressure DOUBLE, vibration DOUBLE) ENGINE=InnoDB""")
cur.execute("SELECT COUNT(*) FROM telemetry_bench")
if cur.fetchone()[0] == 0:
    print("Loading telemetry into MySQL benchmark table (2 to 4 minutes)...")
    df = pd.read_csv("data/PdM_telemetry.csv", parse_dates=["datetime"]).rename(
        columns={"datetime": "ts", "machineID": "machine_id"})
    df.to_sql("telemetry_bench", engine, if_exists="append", index=False,
              chunksize=20000, method="multi")
cur.execute("SELECT COUNT(*) FROM telemetry_bench")
print("telemetry_bench rows:", cur.fetchone()[0])

# ---------- queries ----------
Q1 = ("SELECT DATE(ts) d, AVG(vibration), MAX(pressure) FROM telemetry_bench "
      "WHERE machine_id = 42 AND ts >= '2015-11-01' AND ts < '2015-12-01' "
      "GROUP BY DATE(ts) ORDER BY d")
Q2 = "SELECT machine_id, AVG(vibration) FROM telemetry_bench GROUP BY machine_id"

M1 = [{"$match": {"machine_id": 42, "ts": {"$gte": datetime(2015, 11, 1), "$lt": datetime(2015, 12, 1)}}},
      {"$group": {"_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$ts"}},
                  "avg_vib": {"$avg": "$vibration"}, "max_pressure": {"$max": "$pressure"}}},
      {"$sort": {"_id": 1}}]
M2 = [{"$group": {"_id": "$machine_id", "avg_vib": {"$avg": "$vibration"}}}]


def median_ms(fn, runs=5):
    fn()  # warm-up
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def sql_runner(q):
    return lambda: (cur.execute(q), cur.fetchall())


def explain(q):
    dcur.execute("EXPLAIN " + q)
    r = dcur.fetchone()
    return f"type={r['type']}, key={r['key']}, rows examined ~{r['rows']}"


results = {}

# ---------- MySQL without index ----------
try:
    cur.execute("DROP INDEX idx_bench ON telemetry_bench")
except Exception:
    pass
print("\nMySQL without index:", explain(Q1))
results["MySQL, no index"] = (median_ms(sql_runner(Q1)), median_ms(sql_runner(Q2)))

# ---------- MySQL with index ----------
cur.execute("CREATE INDEX idx_bench ON telemetry_bench (machine_id, ts)")
cur.execute("ANALYZE TABLE telemetry_bench")
cur.fetchall()
print("MySQL with index:   ", explain(Q1))
results["MySQL, index (machine_id, ts)"] = (median_ms(sql_runner(Q1)), median_ms(sql_runner(Q2)))

# ---------- MongoDB time-series ----------
results["MongoDB time-series"] = (
    median_ms(lambda: list(mongo.telemetry.aggregate(M1))),
    median_ms(lambda: list(mongo.telemetry.aggregate(M2))))

print("\nMedian time in milliseconds (5 runs)")
print(f"{'setup':32s} {'Q1 one machine, one month':>27s} {'Q2 all machines, whole year':>29s}")
for k, (a, b) in results.items():
    print(f"{k:32s} {a:27.1f} {b:29.1f}")

# ---------- MongoDB aggregation: machines with rising vibration ----------
pipeline = [
    {"$match": {"ts": {"$gte": datetime(2015, 11, 1), "$lt": datetime(2015, 11, 15)}}},
    {"$group": {"_id": {"m": "$machine_id",
                        "week": {"$cond": [{"$lt": ["$ts", datetime(2015, 11, 8)]}, "prev", "last"]}},
                "avg_vib": {"$avg": "$vibration"}}},
    {"$group": {"_id": "$_id.m", "weeks": {"$push": {"k": "$_id.week", "v": "$avg_vib"}}}},
    {"$project": {"w": {"$arrayToObject": "$weeks"}}},
    {"$project": {"prev": "$w.prev", "last": "$w.last",
                  "change_pct": {"$multiply": [{"$divide": [{"$subtract": ["$w.last", "$w.prev"]}, "$w.prev"]}, 100]}}},
    {"$sort": {"change_pct": -1}},
    {"$limit": 5},
]
print("\nTop 5 machines with rising vibration (week of 8 to 15 Nov vs 1 to 8 Nov 2015)")
for r in mongo.telemetry.aggregate(pipeline):
    print(f"machine {r['_id']:>3}: {r['prev']:.1f} -> {r['last']:.1f}  ({r['change_pct']:+.1f}%)")