"""MongoDB queries and feature-name translation helpers."""

from datetime import timedelta
import re
from bson import ObjectId
from bson.errors import InvalidId

from app.db import mongo

_SENSOR_LABELS = {
    "volt": "Voltage",
    "rotate": "Rotation speed",
    "pressure": "Pressure",
    "vibration": "Vibration",
}


def humanize_feature_name(feature: str) -> str:
    """Translate ML feature names into plain-language labels per section 3 of the spec."""
    if feature == "age":
        return "Machine age"
    if feature == "errors_24h":
        return "Errors in last 24 hours"
    if feature.startswith("model_"):
        model_name = feature[len("model_"):]
        return f"Machine model ({model_name})"
    m_serviced = re.match(r"^hours_since_(comp\d+)$", feature)
    if m_serviced:
        return f"Hours since {m_serviced.group(1)} was serviced"
    m_mean_24 = re.match(r"^([a-z]+)_mean_24h$", feature)
    if m_mean_24:
        sensor = _SENSOR_LABELS.get(m_mean_24.group(1), m_mean_24.group(1).title())
        return f"{sensor}, 24-hour average"
    m_std_24 = re.match(r"^([a-z]+)_std_24h$", feature)
    if m_std_24:
        sensor = _SENSOR_LABELS.get(m_std_24.group(1), m_std_24.group(1).title())
        return f"{sensor}, 24-hour variation"
    m_mean_3 = re.match(r"^([a-z]+)_mean_3h$", feature)
    if m_mean_3:
        sensor = _SENSOR_LABELS.get(m_mean_3.group(1), m_mean_3.group(1).title())
        return f"{sensor}, 3-hour average"
    return feature.replace("_", " ")


def get_prediction_explanation(mongo_prediction_id: str | None, positive_only: bool = True, limit: int = 5) -> list[dict]:
    """Fetch SHAP explanation items for a prediction document and attach plain-language labels."""
    if not mongo_prediction_id:
        return []
    try:
        oid = ObjectId(mongo_prediction_id)
    except (InvalidId, TypeError):
        return []

    doc = mongo().predictions.find_one({"_id": oid}, {"explanation": 1, "ts": 1})
    if not doc or not doc.get("explanation"):
        return []

    items = doc["explanation"]
    if positive_only:
        items = [x for x in items if x.get("shap", 0) > 0]
    items = sorted(items, key=lambda x: abs(x.get("shap", 0)), reverse=True)[:limit]
    return [
        {
            "feature": x["feature"],
            "label": humanize_feature_name(x["feature"]),
            "shap": round(float(x["shap"]), 4),
        }
        for x in items
    ]


def get_machine_sensor_trend(machine_id: int, days: int = 3) -> dict:
    """Return hourly sensor readings for the last N days of telemetry data for this machine."""
    col = mongo().telemetry
    latest_doc = col.find_one({"machine_id": machine_id}, sort=[("ts", -1)], projection={"ts": 1})
    if not latest_doc or not latest_doc.get("ts"):
        return {"as_of": None, "labels": [], "volt": [], "rotate": [], "pressure": [], "vibration": []}

    as_of = latest_doc["ts"]
    start_ts = as_of - timedelta(days=days)
    cursor = col.find(
        {"machine_id": machine_id, "ts": {"$gte": start_ts, "$lte": as_of}},
        {"_id": 0, "ts": 1, "volt": 1, "rotate": 1, "pressure": 1, "vibration": 1},
    ).sort("ts", 1)

    labels, volt, rotate, pressure, vibration = [], [], [], [], []
    for row in cursor:
        labels.append(row["ts"].strftime("%d %b %H:%M"))
        volt.append(round(float(row["volt"]), 2))
        rotate.append(round(float(row["rotate"]), 2))
        pressure.append(round(float(row["pressure"]), 2))
        vibration.append(round(float(row["vibration"]), 2))

    return {
        "as_of": as_of.strftime("%d %b %Y %H:%M"),
        "labels": labels,
        "volt": volt,
        "rotate": rotate,
        "pressure": pressure,
        "vibration": vibration,
    }


# ===========================================================================
# Supervisor & Insight Aggregations (Phases 2 & 3)
# ===========================================================================

def get_latest_predictions_by_machine() -> tuple[dict[int, dict], str | None]:
    """Return {machine_id: latest prediction doc} and fleet-wide 'data as of' timestamp."""
    pipeline = [
        {"$sort": {"machine_id": 1, "ts": -1}},
        {
            "$group": {
                "_id": "$machine_id",
                "risk_score": {"$first": "$risk_score"},
                "threshold": {"$first": "$threshold"},
                "top_component": {"$first": "$top_component"},
                "ts": {"$first": "$ts"},
                "alert_id": {"$first": "$alert_id"},
            }
        },
    ]
    rows = list(mongo().predictions.aggregate(pipeline, allowDiskUse=True))
    latest_ts = max((r["ts"] for r in rows if r.get("ts")), default=None)
    as_of = latest_ts.strftime("%d %b %Y %H:%M") if latest_ts else None
    by_machine = {int(r["_id"]): r for r in rows}
    return by_machine, as_of


def get_machine_risk_history(machine_id: int, days: int = 14) -> dict:
    """Return risk_score and threshold series for the last N days of predictions for a machine."""
    col = mongo().predictions
    latest = col.find_one({"machine_id": machine_id}, sort=[("ts", -1)], projection={"ts": 1})
    if not latest or not latest.get("ts"):
        return {"as_of": None, "labels": [], "risk": [], "threshold": []}

    as_of = latest["ts"]
    start_ts = as_of - timedelta(days=days)
    cursor = col.find(
        {"machine_id": machine_id, "ts": {"$gte": start_ts, "$lte": as_of}},
        {"_id": 0, "ts": 1, "risk_score": 1, "threshold": 1},
    ).sort("ts", 1)

    labels, risk, threshold = [], [], []
    for row in cursor:
        labels.append(row["ts"].strftime("%d %b %H:%M"))
        risk.append(round(float(row["risk_score"]), 4))
        threshold.append(round(float(row["threshold"]), 4))

    return {
        "as_of": as_of.strftime("%d %b %Y %H:%M"),
        "labels": labels,
        "risk": risk,
        "threshold": threshold,
    }


def get_machine_error_counts(machine_id: int, days: int = 30) -> dict:
    """Return error counts by error_code over the last N days of errors data."""
    col = mongo().errors
    latest = col.find_one(sort=[("ts", -1)], projection={"ts": 1})
    if not latest or not latest.get("ts"):
        return {"as_of": None, "labels": [], "counts": []}

    as_of = latest["ts"]
    start_ts = as_of - timedelta(days=days)
    pipeline = [
        {"$match": {"machine_id": machine_id, "ts": {"$gte": start_ts, "$lte": as_of}}},
        {"$group": {"_id": "$error_code", "cnt": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
    ]
    rows = list(col.aggregate(pipeline))
    return {
        "as_of": as_of.strftime("%d %b %Y %H:%M"),
        "labels": [r["_id"] for r in rows],
        "counts": [int(r["cnt"]) for r in rows],
    }


def get_analytics_b1_risk_buckets() -> dict:
    """B1: Risk distribution of the latest prediction per machine using $bucket."""
    pipeline = [
        {"$sort": {"machine_id": 1, "ts": -1}},
        {"$group": {"_id": "$machine_id", "risk_score": {"$first": "$risk_score"}}},
        {
            "$bucket": {
                "groupBy": "$risk_score",
                "boundaries": [0.0, 0.2, 0.5, 0.8, 1.01],
                "default": "other",
                "output": {"count": {"$sum": 1}},
            }
        },
    ]
    rows = list(mongo().predictions.aggregate(pipeline, allowDiskUse=True))
    bucket_labels = {0.0: "Low (0–20%)", 0.2: "Moderate (20–50%)", 0.5: "Elevated (50–80%)", 0.8: "Critical (80–100%)"}
    counts_by_key = {r["_id"]: int(r["count"]) for r in rows}
    return {
        "labels": list(bucket_labels.values()),
        "counts": [counts_by_key.get(k, 0) for k in bucket_labels],
    }


def get_analytics_b2_rising_vibration() -> dict:
    """B2: Top 5 machines with rising vibration (last 7 days vs prior 7 days)."""
    col = mongo().telemetry
    latest = col.find_one(sort=[("ts", -1)], projection={"ts": 1})
    if not latest or not latest.get("ts"):
        return {"as_of": None, "rows": []}

    as_of = latest["ts"]
    recent_start = as_of - timedelta(days=7)
    prior_start = as_of - timedelta(days=14)

    pipeline = [
        {"$match": {"ts": {"$gte": prior_start, "$lte": as_of}}},
        {
            "$project": {
                "machine_id": 1,
                "vibration": 1,
                "period": {"$cond": [{"$gte": ["$ts", recent_start]}, "recent", "prior"]},
            }
        },
        {
            "$group": {
                "_id": {"machine_id": "$machine_id", "period": "$period"},
                "avg_vib": {"$avg": "$vibration"},
            }
        },
        {
            "$group": {
                "_id": "$_id.machine_id",
                "periods": {"$push": {"k": "$_id.period", "v": "$avg_vib"}},
            }
        },
        {"$project": {"p": {"$arrayToObject": "$periods"}}},
        {
            "$project": {
                "machine_id": "$_id",
                "recent": {"$ifNull": ["$p.recent", 0]},
                "prior": {"$ifNull": ["$p.prior", 0]},
                "delta": {"$subtract": [{"$ifNull": ["$p.recent", 0]}, {"$ifNull": ["$p.prior", 0]}]},
            }
        },
        {"$sort": {"delta": -1}},
        {"$limit": 5},
    ]
    rows = list(col.aggregate(pipeline, allowDiskUse=True))
    formatted = [
        {
            "machine_id": int(r["machine_id"]),
            "prior": round(float(r["prior"]), 2),
            "recent": round(float(r["recent"]), 2),
            "delta": round(float(r["delta"]), 2),
        }
        for r in rows
    ]
    return {"as_of": as_of.strftime("%d %b %Y %H:%M"), "rows": formatted}


def get_analytics_b3_fleet_daily_sensors() -> dict:
    """B3: Fleet-wide daily average of each sensor over the last 30 days of telemetry."""
    col = mongo().telemetry
    latest = col.find_one(sort=[("ts", -1)], projection={"ts": 1})
    if not latest or not latest.get("ts"):
        return {"as_of": None, "labels": [], "volt": [], "rotate": [], "pressure": [], "vibration": []}

    as_of = latest["ts"]
    start_ts = as_of - timedelta(days=30)
    pipeline = [
        {"$match": {"ts": {"$gte": start_ts, "$lte": as_of}}},
        {
            "$group": {
                "_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$ts"}},
                "volt": {"$avg": "$volt"},
                "rotate": {"$avg": "$rotate"},
                "pressure": {"$avg": "$pressure"},
                "vibration": {"$avg": "$vibration"},
            }
        },
        {"$sort": {"_id": 1}},
    ]
    rows = list(col.aggregate(pipeline, allowDiskUse=True))
    return {
        "as_of": as_of.strftime("%d %b %Y %H:%M"),
        "labels": [r["_id"] for r in rows],
        "volt": [round(float(r["volt"]), 2) for r in rows],
        "rotate": [round(float(r["rotate"]), 2) for r in rows],
        "pressure": [round(float(r["pressure"]), 2) for r in rows],
        "vibration": [round(float(r["vibration"]), 2) for r in rows],
    }


def get_analytics_b4_predictions_per_day() -> dict:
    """B4: Predictions per day and share above threshold."""
    pipeline = [
        {
            "$group": {
                "_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$ts"}},
                "total": {"$sum": 1},
                "flagged": {"$sum": {"$cond": [{"$gte": ["$risk_score", "$threshold"]}, 1, 0]}},
            }
        },
        {"$sort": {"_id": 1}},
    ]
    rows = list(mongo().predictions.aggregate(pipeline))
    labels = [r["_id"] for r in rows]
    totals = [int(r["total"]) for r in rows]
    pct_flagged = [round(100.0 * r["flagged"] / r["total"], 2) if r["total"] else 0.0 for r in rows]
    return {"labels": labels, "totals": totals, "pct_flagged": pct_flagged}


def get_model_runs() -> list[dict]:
    """Return all model registry entries from MongoDB model_runs."""
    rows = list(mongo().model_runs.find({}, {"_id": 0}).sort([("is_active", -1), ("created_at", -1)]))
    return rows


def get_collection_counts() -> dict[str, int]:
    """Return document counts for all MongoDB collections."""
    db = mongo()
    return {
        name: db[name].count_documents({})
        for name in ["telemetry", "errors", "predictions", "model_runs"]
    }


def get_prediction_by_id(mongo_prediction_id: str | None) -> dict | None:
    """Fetch a single prediction document by ObjectId string for the Alert Trace view."""
    if not mongo_prediction_id:
        return None
    try:
        oid = ObjectId(mongo_prediction_id)
    except (InvalidId, TypeError):
        return None
    doc = mongo().predictions.find_one(
        {"_id": oid},
        {"_id": 0, "ts": 1, "model_version": 1, "risk_score": 1, "threshold": 1, "top_component": 1},
    )
    return doc


def get_analytics_b5_sensor_facet() -> dict:
    """B5: One-pass sensor summary (count, min, avg, max per sensor) using MongoDB $facet."""
    pipeline = [
        {
            "$facet": {
                "volt": [
                    {
                        "$group": {
                            "_id": None,
                            "count": {"$sum": 1},
                            "min": {"$min": "$volt"},
                            "avg": {"$avg": "$volt"},
                            "max": {"$max": "$volt"},
                        }
                    }
                ],
                "rotate": [
                    {
                        "$group": {
                            "_id": None,
                            "count": {"$sum": 1},
                            "min": {"$min": "$rotate"},
                            "avg": {"$avg": "$rotate"},
                            "max": {"$max": "$rotate"},
                        }
                    }
                ],
                "pressure": [
                    {
                        "$group": {
                            "_id": None,
                            "count": {"$sum": 1},
                            "min": {"$min": "$pressure"},
                            "avg": {"$avg": "$pressure"},
                            "max": {"$max": "$pressure"},
                        }
                    }
                ],
                "vibration": [
                    {
                        "$group": {
                            "_id": None,
                            "count": {"$sum": 1},
                            "min": {"$min": "$vibration"},
                            "avg": {"$avg": "$vibration"},
                            "max": {"$max": "$vibration"},
                        }
                    }
                ],
            }
        }
    ]
    res = list(mongo().telemetry.aggregate(pipeline, allowDiskUse=True))
    if not res:
        return {}
    raw = res[0]
    summary = {}
    for sensor in ("volt", "rotate", "pressure", "vibration"):
        row = (raw.get(sensor) or [{}])[0]
        if row:
            summary[sensor] = {
                "count": int(row.get("count", 0)),
                "min": round(float(row.get("min", 0)), 2),
                "avg": round(float(row.get("avg", 0)), 2),
                "max": round(float(row.get("max", 0)), 2),
            }
    return summary


def get_collection_indexes() -> dict[str, list[dict]]:
    """Return index definitions for all MongoDB collections (F7 DB Lab)."""
    db = mongo()
    out = {}
    for name in ["telemetry", "errors", "predictions", "model_runs"]:
        info = db[name].index_information()
        out[name] = [
            {"name": idx_name, "keys": str(spec.get("key", []))}
            for idx_name, spec in info.items()
        ]
    return out


def explain_mongo_query(qkey: str) -> dict:
    """Run explain('executionStats') for predefined MongoDB queries in DB Lab."""
    from datetime import datetime
    import time

    db = mongo()
    t0 = time.perf_counter()
    if qkey == "mongo_telemetry":
        plan = db.command(
            "explain",
            {
                "find": "telemetry",
                "filter": {
                    "machine_id": 1,
                    "ts": {"$gte": datetime(2015, 11, 1), "$lte": datetime(2015, 12, 1)},
                },
            },
            verbosity="executionStats",
        )
        query_text = 'db.telemetry.find({machine_id: 1, ts: {$gte: "2015-11-01", $lte: "2015-12-01"}})'
    else:
        plan = db.command(
            "explain",
            {
                "find": "predictions",
                "filter": {"machine_id": 1},
                "sort": {"ts": -1},
                "limit": 1,
            },
            verbosity="executionStats",
        )
        query_text = "db.predictions.find({machine_id: 1}).sort({ts: -1}).limit(1)"

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    stats = plan.get("executionStats", {})
    winning = (plan.get("queryPlanner") or {}).get("winningPlan", {})
    return {
        "store": "MongoDB",
        "query": query_text,
        "index_used": _extract_mongo_stage(winning),
        "examined": stats.get("totalDocsExamined", stats.get("nReturned", "—")),
        "returned": stats.get("nReturned", "—"),
        "exec_ms": stats.get("executionTimeMillis", elapsed_ms),
    }


def _extract_mongo_stage(node: dict) -> str:
    if not isinstance(node, dict):
        return "COLLSCAN"
    if "indexName" in node:
        return f"{node.get('stage', 'IXSCAN')} ({node['indexName']})"
    if "inputStage" in node:
        return _extract_mongo_stage(node["inputStage"])
    if "inputStages" in node and node["inputStages"]:
        return _extract_mongo_stage(node["inputStages"][0])
    return node.get("stage", "COLLSCAN")
