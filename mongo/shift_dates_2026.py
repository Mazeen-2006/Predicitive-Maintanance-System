import os
from datetime import datetime
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
client = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017"))
db = client[os.getenv("MONGO_DB", "pdm")]
cutoff = datetime(2020, 1, 1)

# 1. Shift predictions and errors in-place
for col_name in ("predictions", "errors"):
    col = db[col_name]
    sample = col.find_one()
    if not sample:
        print(f"{col_name}: empty, skipped")
        continue
    ts_field = "ts" if "ts" in sample else "datetime"
    res = col.update_many(
        {ts_field: {"$lt": cutoff}},
        [{"$set": {ts_field: {"$dateAdd": {"startDate": f"${ts_field}", "unit": "year", "amount": 11}}}}],
    )
    print(f"{col_name}: shifted {res.modified_count} docs")

# 2. Shift telemetry (time-series collections can't update ts in-place, so rebuild via temp collection)
tel = db["telemetry"]
if tel.count_documents({"ts": {"$lt": cutoff}}) == 0:
    print("telemetry: already shifted, skipped")
else:
    print("telemetry: shifting 876k rows (takes ~15-20s)...")
    tmp = db["telemetry_shift_tmp"]
    tmp.drop()

    batch = []
    for doc in tel.find({}, {"_id": 0}):
        if doc["ts"] < cutoff:
            doc["ts"] = doc["ts"].replace(year=doc["ts"].year + 11)
        batch.append(doc)
        if len(batch) >= 50000:
            tmp.insert_many(batch, ordered=False)
            batch.clear()
    if batch:
        tmp.insert_many(batch, ordered=False)

    tel.drop()
    db.create_collection(
        "telemetry",
        timeseries={"timeField": "ts", "metaField": "machine_id", "granularity": "hours"},
    )
    tel = db["telemetry"]

    batch = []
    for doc in tmp.find({}, {"_id": 0}):
        batch.append(doc)
        if len(batch) >= 50000:
            tel.insert_many(batch, ordered=False)
            batch.clear()
    if batch:
        tel.insert_many(batch, ordered=False)

    tmp.drop()
    print(f"telemetry: rebuilt with {tel.count_documents({})} docs")

# 3. Verify min/max dates
for col_name in ("predictions", "errors", "telemetry"):
    col = db[col_name]
    sample = col.find_one()
    if not sample:
        continue
    ts_field = "ts" if "ts" in sample else "datetime"
    mn = col.find_one(sort=[(ts_field, 1)])[ts_field]
    mx = col.find_one(sort=[(ts_field, -1)])[ts_field]
    print(f"{col_name} range: {mn} -> {mx}")