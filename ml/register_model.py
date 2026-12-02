import json
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
mongo = MongoClient(os.getenv("MONGO_URI"))[os.getenv("MONGO_DB")]

with open("ml/runs.json") as f:
    info = json.load(f)

mongo.model_runs.update_many({}, {"$set": {"is_active": False}})
for r in info["runs"]:
    mongo.model_runs.insert_one({
        "algorithm": r["algorithm"], "params": r["params"], "metrics": r["metrics"],
        "train_period": "2015-01 to 2015-08", "test_period": "2015-09 to 2015-12",
        "features": info["features"], "created_at": datetime.now(timezone.utc),
        "is_active": r["algorithm"] == info["best"],
    })
print("Registered", len(info["runs"]), "runs. Active model:", info["best"], info["version"])