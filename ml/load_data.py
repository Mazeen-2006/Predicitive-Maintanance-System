import os
import random
from urllib.parse import quote_plus

import pandas as pd
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import create_engine, text

load_dotenv()
D = "data/"

engine = create_engine(
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{quote_plus(os.getenv('MYSQL_PASSWORD'))}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
mongo = MongoClient(os.getenv("MONGO_URI"))[os.getenv("MONGO_DB")]

# ---------- MySQL ----------
with engine.begin() as conn:
    already = conn.execute(text("SELECT COUNT(*) FROM machines")).scalar()

if already:
    print("MySQL already loaded, skipping.")
else:
    comps = pd.DataFrame({
        "component_id": ["comp1", "comp2", "comp3", "comp4"],
        "component_name": ["Component 1", "Component 2", "Component 3", "Component 4"],
    })
    comps.to_sql("components", engine, if_exists="append", index=False)

    m = pd.read_csv(D + "PdM_machines.csv").rename(columns={"machineID": "machine_id"})
    # SIMULATED: the dataset has no costs, so we generate them (fixed seed = repeatable)
    random.seed(42)
    m["false_alarm_cost"] = [random.choice([1000, 1500, 2000]) for _ in range(len(m))]
    m["missed_failure_cost"] = [random.choice([4000, 6000, 8000]) for _ in range(len(m))]
    m.to_sql("machines", engine, if_exists="append", index=False)

    maint = pd.read_csv(D + "PdM_maint.csv", parse_dates=["datetime"]).rename(
        columns={"datetime": "event_time", "machineID": "machine_id", "comp": "component_id"})
    maint["maintenance_type"] = "scheduled"
    maint["is_failure"] = 0

    fail = pd.read_csv(D + "PdM_failures.csv", parse_dates=["datetime"]).rename(
        columns={"datetime": "event_time", "machineID": "machine_id", "failure": "component_id"})
    fail["maintenance_type"] = "reactive"
    fail["is_failure"] = 1

    log = pd.concat([maint, fail], ignore_index=True)
    log.to_sql("maintenance_log", engine, if_exists="append", index=False)
    print("MySQL loaded.")

# ---------- MongoDB ----------
def load_collection(name, df, batch=20000):
    if mongo[name].count_documents({}) > 0:
        print(f"{name} already loaded, skipping.")
        return
    for i in range(0, len(df), batch):
        mongo[name].insert_many(df.iloc[i:i + batch].to_dict("records"), ordered=False)
        print(f"  {name}: {min(i + batch, len(df))}/{len(df)}")

tel = pd.read_csv(D + "PdM_telemetry.csv", parse_dates=["datetime"]).rename(
    columns={"datetime": "ts", "machineID": "machine_id"})
load_collection("telemetry", tel)

err = pd.read_csv(D + "PdM_errors.csv", parse_dates=["datetime"]).rename(
    columns={"datetime": "ts", "machineID": "machine_id", "errorID": "error_code"})
load_collection("errors", err)

# ---------- verify ----------
with engine.begin() as conn:
    for t in ["components", "machines", "maintenance_log"]:
        print("MySQL", t, conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar())
print("Mongo telemetry", mongo.telemetry.count_documents({}))
print("Mongo errors", mongo.errors.count_documents({}))