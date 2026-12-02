"""Live telemetry intake and on-demand ML scoring endpoints."""

from datetime import datetime, timedelta
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
import joblib
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
import shap

from app.db import mongo, service_conn
from app.security import require_role
from ml.features import COMPS, build_features

router = APIRouter(prefix="/api")

_MODEL_PATH = Path(__file__).resolve().parents[2] / "ml" / "model.joblib"
_MODEL_BUNDLE: dict | None = None
_T0 = pd.Timestamp("2026-01-01 06:00:00")
_TOP_N = 5


def _get_model_bundle() -> dict:
    global _MODEL_BUNDLE
    if _MODEL_BUNDLE is None:
        _MODEL_BUNDLE = joblib.load(_MODEL_PATH)
    return _MODEL_BUNDLE


def _shap_values_for_row(model, X_row: pd.DataFrame) -> np.ndarray:
    sv = shap.TreeExplainer(model).shap_values(X_row, check_additivity=False)
    if isinstance(sv, list):
        sv = sv[1]
    elif getattr(sv, "ndim", 2) == 3:
        sv = sv[:, :, 1]
    return np.asarray(sv)[0]


class TelemetryIn(BaseModel):
    machine_id: int = Field(..., ge=1, le=100)
    volt: float
    rotate: float
    pressure: float
    vibration: float
    error_id: str | None = None
    ts: datetime | None = None


class ScoreNowIn(BaseModel):
    machine_id: int | None = Field(default=None, ge=1, le=100)
    ts: datetime | None = None


@router.post("/telemetry")
def ingest_telemetry(request: Request, payload: TelemetryIn):
    require_role(request, "supervisor")
    ts = (payload.ts or datetime.now()).replace(microsecond=0)

    db = mongo()
    db.telemetry.insert_one(
        {
            "machine_id": int(payload.machine_id),
            "ts": ts,
            "volt": float(payload.volt),
            "rotate": float(payload.rotate),
            "pressure": float(payload.pressure),
            "vibration": float(payload.vibration),
        }
    )

    err_inserted = False
    clean_err = (payload.error_id or "").strip()
    if clean_err:
        db.errors.insert_one(
            {
                "machine_id": int(payload.machine_id),
                "ts": ts,
                "error_code": clean_err,
            }
        )
        err_inserted = True

    return {
        "ok": True,
        "machine_id": payload.machine_id,
        "ts": ts.isoformat(),
        "telemetry_inserted": True,
        "error_inserted": err_inserted,
    }


def _score_single_machine(machine_id: int, target_ts: datetime | None = None) -> dict:
    db = mongo()
    now_dt = datetime.now()

    if target_ts is None:
        latest = db.telemetry.find_one(
            {"machine_id": machine_id, "ts": {"$lte": now_dt}},
            sort=[("ts", -1)],
            projection={"ts": 1},
        )
        if not latest:
            latest = db.telemetry.find_one(
                {"machine_id": machine_id},
                sort=[("ts", -1)],
                projection={"ts": 1},
            )
        if not latest:
            raise HTTPException(status_code=404, detail=f"No telemetry found for machine {machine_id}.")
        target_ts = latest["ts"]

    lo_dt = target_ts - timedelta(hours=48)
    rng = {"machine_id": machine_id, "ts": {"$gte": lo_dt, "$lte": target_ts}}
    tel_docs = list(db.telemetry.find(rng, {"_id": 0}))
    if len(tel_docs) < 24:
        raise HTTPException(
            status_code=400,
            detail=f"Need at least 24 hourly telemetry rows up to {target_ts.isoformat()} (found {len(tel_docs)}).",
        )

    tel_df = pd.DataFrame.from_records(tel_docs)
    tel_df["ts"] = pd.to_datetime(tel_df["ts"])

    err_docs = list(db.errors.find(rng, {"_id": 0}))
    if err_docs:
        err_df = pd.DataFrame.from_records(err_docs)
        err_df["ts"] = pd.to_datetime(err_df["ts"])
    else:
        err_df = pd.DataFrame(
            {"machine_id": pd.Series(dtype="int64"), "ts": pd.Series(dtype="datetime64[ns]")}
        )

    with service_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT machine_id, model, age, computed_threshold FROM machines WHERE machine_id = %s",
                (machine_id,),
            )
            m_row = cur.fetchone()
            if not m_row:
                raise HTTPException(status_code=404, detail=f"Machine {machine_id} not found.")
            cur.execute(
                "SELECT machine_id, component_id, event_time AS ts FROM maintenance_log "
                "WHERE machine_id = %s AND is_failure = 0",
                (machine_id,),
            )
            maint_rows = cur.fetchall()

    machines_df = pd.DataFrame([m_row])
    if maint_rows:
        maint_df = pd.DataFrame(maint_rows)
        maint_df["ts"] = pd.to_datetime(maint_df["ts"])
    else:
        maint_df = pd.DataFrame(
            {
                "machine_id": pd.Series(dtype="int64"),
                "component_id": pd.Series(dtype="object"),
                "ts": pd.Series(dtype="datetime64[ns]"),
            }
        )

    bundle = _get_model_bundle()
    model, feat_cols, version = bundle["model"], bundle["features"], bundle["version"]

    feats = build_features(tel_df, err_df, maint_df, machines_df, t0=_T0)
    for col in feat_cols:
        if col not in feats.columns:
            feats[col] = 0

    valid = feats.dropna(subset=feat_cols).sort_values("ts")
    if valid.empty:
        raise HTTPException(status_code=400, detail="Insufficient rolling-window telemetry to build features.")

    last_row = valid.iloc[[-1]]
    X = last_row[feat_cols]
    risk_score = float(model.predict_proba(X)[:, 1][0])
    threshold = float(m_row["computed_threshold"])
    flagged = risk_score >= threshold

    explanation = []
    top_component = None
    if flagged:
        sv = _shap_values_for_row(model, X)
        top_idx = np.argsort(-np.abs(sv))[:_TOP_N]
        explanation = [{"feature": feat_cols[j], "shap": float(sv[j])} for j in top_idx]
        hs = last_row[[f"hours_since_{c}" for c in COMPS]].values[0]
        top_component = COMPS[int(np.argmax(hs))]

    scored_ts = pd.Timestamp(last_row["ts"].values[0]).to_pydatetime()
    pred_doc = {
        "machine_id": int(machine_id),
        "model_version": str(version),
        "ts": scored_ts,
        "risk_score": risk_score,
        "threshold": threshold,
        "alert_id": None,
        "top_component": top_component,
        "explanation": explanation,
    }
    pred_id = db.predictions.insert_one(pred_doc).inserted_id

    alert_id = None
    existing_open = False
    if flagged:
        with service_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT alert_id FROM alerts WHERE machine_id = %s AND status <> 'resolved' LIMIT 1",
                    (machine_id,),
                )
                existing = cur.fetchone()
                if existing:
                    existing_open = True
                    alert_id = int(existing["alert_id"])
                else:
                    cur.execute(
                        "INSERT INTO alerts (machine_id, mongo_prediction_id, risk_score, "
                        "likely_component_id, status, created_at) VALUES (%s, %s, %s, %s, 'open', %s)",
                        (machine_id, str(pred_id), round(risk_score, 4), top_component, scored_ts),
                    )
                    alert_id = int(cur.lastrowid)
        if alert_id is not None and not existing_open:
            db.predictions.update_one({"_id": pred_id}, {"$set": {"alert_id": alert_id}})

    return {
        "ok": True,
        "machine_id": machine_id,
        "ts": scored_ts.isoformat(),
        "risk_score": round(risk_score, 4),
        "threshold": round(threshold, 4),
        "flagged": flagged,
        "alert_id": alert_id,
        "existing_open_alert": existing_open,
        "prediction_id": str(pred_id),
        "top_component": top_component,
        "explanation": explanation,
    }


@router.post("/score-now")
def score_now(request: Request, payload: ScoreNowIn):
    require_role(request, "supervisor")
    if payload.machine_id is not None:
        return _score_single_machine(payload.machine_id, payload.ts)

    results = []
    for mid in range(1, 101):
        try:
            results.append(_score_single_machine(mid, payload.ts))
        except HTTPException:
            continue
    flagged_count = sum(1 for r in results if r["flagged"])
    return {
        "ok": True,
        "scored": len(results),
        "flagged": flagged_count,
        "results": results[:10],
    }
