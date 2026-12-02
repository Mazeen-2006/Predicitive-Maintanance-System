import os
from urllib.parse import quote_plus

import pandas as pd
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import create_engine

from features import add_labels, build_features

load_dotenv()
engine = create_engine(
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{quote_plus(os.getenv('MYSQL_PASSWORD'))}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
mongo = MongoClient(os.getenv("MONGO_URI"))[os.getenv("MONGO_DB")]

print("Reading data from MongoDB and MySQL (about a minute)...")
tel = pd.DataFrame.from_records(mongo.telemetry.find({}, {"_id": 0}))
err = pd.DataFrame.from_records(mongo.errors.find({}, {"_id": 0}))
machines = pd.read_sql("SELECT machine_id, model, age FROM machines", engine)
maint = pd.read_sql("SELECT machine_id, component_id, event_time AS ts FROM maintenance_log "
                    "WHERE is_failure = 0", engine)
failures = pd.read_sql("SELECT machine_id, component_id, event_time AS ts FROM maintenance_log "
                       "WHERE is_failure = 1", engine)

print("Building features and labels...")
feats = add_labels(build_features(tel, err, maint, machines), failures)
feat_cols = [c for c in feats.columns if c not in ("machine_id", "ts", "label")]
data = feats.dropna(subset=feat_cols)
data = data[data["ts"].dt.hour % 3 == 0]      # every third hour keeps the file small

data.to_parquet("data/features_train.parquet")
print("rows:", len(data), "| features:", len(feat_cols), "| positives:", int(data["label"].sum()))
print("Saved data/features_train.parquet")