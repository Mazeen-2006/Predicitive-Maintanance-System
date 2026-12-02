import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import WriteError

load_dotenv()
db = MongoClient(os.getenv("MONGO_URI"))[os.getenv("MONGO_DB")]
existing = db.list_collection_names()

# telemetry: time-series collection (huge, append-only, queried by time range)
if "telemetry" not in existing:
    db.create_collection(
        "telemetry",
        timeseries={"timeField": "ts", "metaField": "machine_id", "granularity": "hours"},
    )

# errors: one document per error event
if "errors" not in existing:
    db.create_collection("errors")
db.errors.create_index([("machine_id", ASCENDING), ("ts", ASCENDING)])

# predictions: risk score + SHAP explanation embedded in the same document
prediction_rules = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["machine_id", "model_version", "ts", "risk_score", "explanation"],
        "properties": {
            "machine_id": {"bsonType": ["int", "long"]},
            "model_version": {"bsonType": "string"},
            "ts": {"bsonType": "date"},
            "risk_score": {"bsonType": "number", "minimum": 0, "maximum": 1},
            "threshold": {"bsonType": "number"},
            "alert_id": {"bsonType": ["int", "long", "null"]},
            "top_component": {"bsonType": ["string", "null"]},
            "explanation": {
                "bsonType": "array",
                "items": {
                    "bsonType": "object",
                    "required": ["feature", "shap"],
                    "properties": {
                        "feature": {"bsonType": "string"},
                        "shap": {"bsonType": "number"},
                    },
                },
            },
        },
    }
}
if "predictions" not in existing:
    db.create_collection("predictions", validator=prediction_rules)
db.predictions.create_index([("machine_id", ASCENDING), ("ts", DESCENDING)])
db.predictions.create_index([("alert_id", ASCENDING)], sparse=True)

# model_runs: one document per training run (params differ per algorithm)
if "model_runs" not in existing:
    db.create_collection("model_runs")

print("Collections:", sorted(db.list_collection_names()))
info = list(db.list_collections(filter={"name": "telemetry"}))[0]
print("telemetry type:", info.get("type"))

# quick tests of the validator
good = {"machine_id": 1, "model_version": "test", "ts": datetime.now(timezone.utc),
        "risk_score": 0.5, "explanation": []}
res = db.predictions.insert_one(good)
print("valid prediction inserted: OK")
db.predictions.delete_one({"_id": res.inserted_id})
bad = dict(good, risk_score=1.5)
try:
    db.predictions.insert_one(bad)
    print("PROBLEM: invalid prediction was accepted")
except WriteError:
    print("invalid prediction (risk 1.5) rejected: OK")