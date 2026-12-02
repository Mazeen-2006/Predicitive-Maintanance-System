import os
from urllib.parse import quote_plus

import joblib
import numpy as np
import pandas as pd
import pymysql
import shap
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import create_engine

from features import COMPS, build_features

load_dotenv()
START, END = pd.Timestamp("2015-11-01"), pd.Timestamp("2015-11-15")   # unseen by the model
JOB_HOURS, COOLDOWN_H, TOP_N = 6, 48, 5
T0 = pd.Timestamp("2015-01-01 06:00:00")

engine = create_engine(
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{quote_plus(os.getenv('MYSQL_PASSWORD'))}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
my = pymysql.connect(host=os.getenv("MYSQL_HOST"), port=int(os.getenv("MYSQL_PORT")),
                     user=os.getenv("MYSQL_USER"), password=os.getenv("MYSQL_PASSWORD"),
                     database=os.getenv("MYSQL_DB"), autocommit=True)
cur = my.cursor()
mongo = MongoClient(os.getenv("MONGO_URI"))[os.getenv("MONGO_DB")]

bundle = joblib.load("ml/model.joblib")
model, feat_cols, version = bundle["model"], bundle["features"], bundle["version"]

# ---- fresh replay each run: clear earlier replay results ----
for sql in ["DELETE FROM maintenance_schedule", "DELETE FROM alert_audit", "DELETE FROM alerts",
            "DELETE FROM maintenance_log WHERE event_time > '2020-01-01'",
            "UPDATE users SET availability_status = 'free' WHERE role = 'technician'",
            "UPDATE spare_parts_inventory SET quantity_available = 3"]:
    cur.execute(sql)
mongo.predictions.delete_many({})
print("Cleared earlier replay results.")

# ---- read the window (plus 2 days before, for the 24h rolling features) ----
lo = START - pd.Timedelta(days=2)
rng = {"ts": {"$gte": lo.to_pydatetime(), "$lte": END.to_pydatetime()}}
tel = pd.DataFrame.from_records(mongo.telemetry.find(rng, {"_id": 0}))
err = pd.DataFrame.from_records(mongo.errors.find(rng, {"_id": 0}))
machines = pd.read_sql("SELECT machine_id, model, age, computed_threshold FROM machines", engine)
thresholds = dict(zip(machines["machine_id"], machines["computed_threshold"].astype(float)))
maint = pd.read_sql("SELECT machine_id, component_id, event_time AS ts FROM maintenance_log "
                    "WHERE is_failure = 0 AND event_time < '2020-01-01'", engine)
failures = pd.read_sql("SELECT machine_id, component_id, event_time AS ts FROM maintenance_log "
                       "WHERE is_failure = 1 AND event_time < '2020-01-01'", engine)
fails = failures.groupby("machine_id")["ts"].apply(lambda s: np.sort(s.values)).to_dict()
EMPTY = np.array([], dtype="datetime64[ns]")

# ---- features, risk scores ----
feats = build_features(tel, err, maint, machines, t0=T0)
rows = feats[(feats["ts"] >= START) & (feats["ts"] < END) & (feats["ts"].dt.hour % 3 == 0)]
rows = rows.dropna(subset=feat_cols).reset_index(drop=True)
X = rows[feat_cols]
rows["risk"] = model.predict_proba(X)[:, 1]
rows["thr"] = rows["machine_id"].map(thresholds)
flag = (rows["risk"] >= rows["thr"]).values
print(f"Scored {len(rows)} machine-hours; {int(flag.sum())} are above their machine's threshold.")

# ---- SHAP explanations (only for flagged rows, to save time and space) ----
def shap_matrix(explainer, data):
    sv = explainer.shap_values(data, check_additivity=False)
    if isinstance(sv, list):
        sv = sv[1]
    elif getattr(sv, "ndim", 2) == 3:
        sv = sv[:, :, 1]
    return np.asarray(sv)

expl = {}
if flag.any():
    idxs = np.where(flag)[0]
    sv = shap_matrix(shap.TreeExplainer(model), X.iloc[idxs])
    for k, i in enumerate(idxs):
        top = np.argsort(-np.abs(sv[k]))[:TOP_N]
        expl[i] = [{"feature": feat_cols[j], "shap": float(sv[k][j])} for j in top]

# Likely component: HEURISTIC placeholder = component unserviced the longest (per-component models later)
hs = rows[[f"hours_since_{c}" for c in COMPS]].values
comp_guess = [COMPS[int(np.argmax(h))] for h in hs]

mids, tss = rows["machine_id"].values, rows["ts"].dt.to_pydatetime()
risks, thrs = rows["risk"].values, rows["thr"].values
docs = [{"machine_id": int(mids[i]), "model_version": version, "ts": tss[i],
         "risk_score": float(risks[i]), "threshold": float(thrs[i]), "alert_id": None,
         "top_component": comp_guess[i] if flag[i] else None, "explanation": expl.get(i, [])}
        for i in range(len(rows))]
rows["pid"] = mongo.predictions.insert_many(docs).inserted_ids
rows["flag"], rows["comp"] = flag, comp_guess
print("Predictions stored in MongoDB:", len(docs))

# ---- replay the timeline ----
last_alert, raised, booked, refused = {}, 0, 0, {}
for ts, sub in rows.groupby("ts"):
    ts_py = ts.to_pydatetime()
    if ts.hour == 0:   # SIMULATED supplier delivery: +2 parts per component per day, max 6
        cur.execute("UPDATE spare_parts_inventory SET quantity_available = LEAST(quantity_available + 2, 6)")

    # simulated technicians finish due jobs and report what they found
    cur.execute("SELECT s.schedule_id, s.scheduled_start, a.machine_id, a.created_at "
                "FROM maintenance_schedule s JOIN alerts a ON a.alert_id = s.alert_id "
                "WHERE s.status = 'scheduled'")
    for sid, start, m, created in cur.fetchall():
        start = pd.Timestamp(start)
        if ts >= start + pd.Timedelta(hours=JOB_HOURS):
            arr = fails.get(m, EMPTY)
            lo_t, hi_t = pd.Timestamp(created).to_datetime64(), (ts + pd.Timedelta(hours=24)).to_datetime64()
            outcome = "fault_confirmed" if ((arr >= lo_t) & (arr <= hi_t)).any() else "no_fault_found"
            cur.execute("UPDATE maintenance_schedule SET status = 'completed', started_at = %s, "
                        "completed_at = %s, outcome = %s, notes = %s WHERE schedule_id = %s",
                        (start.to_pydatetime(), (start + pd.Timedelta(hours=JOB_HOURS)).to_pydatetime(),
                         outcome, "Simulated technician report", sid))

    # raise new alerts
    cur.execute("SELECT machine_id FROM alerts WHERE status <> 'resolved'")
    open_m = {r[0] for r in cur.fetchall()}
    for r in sub[sub["flag"]].itertuples():
        m = int(r.machine_id)
        if m in open_m:
            continue
        last = last_alert.get(m)
        if last is not None and ts - last < pd.Timedelta(hours=COOLDOWN_H):
            continue
        cur.execute("INSERT INTO alerts (machine_id, mongo_prediction_id, risk_score, "
                    "likely_component_id, status, created_at) VALUES (%s, %s, %s, %s, 'open', %s)",
                    (m, str(r.pid), round(float(r.risk), 4), r.comp, ts_py))
        mongo.predictions.update_one({"_id": r.pid}, {"$set": {"alert_id": cur.lastrowid}})
        open_m.add(m)
        last_alert[m] = ts
        raised += 1

    # try to book every waiting alert
    cur.execute("SELECT alert_id FROM alerts WHERE status = 'open' ORDER BY created_at, alert_id")
    for (aid,) in cur.fetchall():
        cur.execute("CALL book_maintenance(%s, %s, @r)", (aid, ts_py))
        cur.execute("SELECT @r")
        res = cur.fetchone()[0]
        if res.startswith("BOOKED"):
            booked += 1
        else:
            refused[res] = refused.get(res, 0) + 1

# ---- summary ----
print("\n===== SUMMARY (1 Nov to 15 Nov 2015 replay) =====")
print("Alerts raised:", raised, "| bookings made:", booked)
print("Refused booking attempts:", refused)
cur.execute("SELECT status, COUNT(*) FROM alerts GROUP BY status")
print("Alerts by status:", dict(cur.fetchall()))
cur.execute("SELECT outcome, COUNT(*) FROM maintenance_schedule WHERE status = 'completed' GROUP BY outcome")
print("Completed jobs by outcome:", dict(cur.fetchall()))

al = pd.read_sql("SELECT machine_id, created_at FROM alerts", engine)
wf = failures[(failures["ts"] >= START) & (failures["ts"] < END)]
caught = 0
for f in wf.itertuples():
    a = al[al["machine_id"] == f.machine_id]["created_at"]
    if ((a >= f.ts - pd.Timedelta(hours=48)) & (a <= f.ts)).any():
        caught += 1
print(f"Real failures in the window: {len(wf)} | had an alert in the 48h before: {caught}")