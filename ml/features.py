import numpy as np
import pandas as pd

SENSORS = ["volt", "rotate", "pressure", "vibration"]
COMPS = ["comp1", "comp2", "comp3", "comp4"]


def build_features(tel, err, maint, machines, t0=None):
    """tel: machine_id, ts, 4 sensors | err: machine_id, ts | maint: machine_id, ts, component_id
    machines: machine_id, model, age. Returns one feature row per machine per hour."""
    tel = tel.sort_values(["machine_id", "ts"]).reset_index(drop=True)
    g = tel.groupby("machine_id")
    feats = tel[["machine_id", "ts"]].copy()

    for s in SENSORS:
        feats[f"{s}_mean_24h"] = g[s].rolling(24).mean().reset_index(level=0, drop=True)
        feats[f"{s}_std_24h"] = g[s].rolling(24).std().reset_index(level=0, drop=True)
        feats[f"{s}_mean_3h"] = g[s].rolling(3).mean().reset_index(level=0, drop=True)

    # errors in the last 24 hours
    counts = err.groupby(["machine_id", "ts"]).size().rename("n").reset_index()
    tmp = tel[["machine_id", "ts"]].merge(counts, on=["machine_id", "ts"], how="left")
    tmp["n"] = tmp["n"].fillna(0)
    feats["errors_24h"] = (tmp.groupby("machine_id")["n"]
                           .rolling(24, min_periods=1).sum().reset_index(level=0, drop=True))

    # hours since each component was last maintained (only past events are used)
    t0 = t0 if t0 is not None else tel["ts"].min()
    left = feats[["machine_id", "ts"]].copy()
    left["row"] = np.arange(len(left))
    left = left.sort_values("ts")
    for c in COMPS:
        ev = maint[maint["component_id"] == c][["machine_id", "ts"]].copy()
        ev["last_ts"] = ev["ts"]
        ev = ev.sort_values("ts")
        merged = pd.merge_asof(left, ev, on="ts", by="machine_id", direction="backward")
        hrs = (merged["ts"] - merged["last_ts"]).dt.total_seconds() / 3600
        hrs = hrs.fillna((merged["ts"] - t0).dt.total_seconds() / 3600)
        feats.loc[merged["row"].values, f"hours_since_{c}"] = hrs.values

    # machine info
    feats = feats.merge(machines[["machine_id", "model", "age"]], on="machine_id", how="left")
    dummies = pd.get_dummies(feats["model"], prefix="model").astype(int)
    feats = pd.concat([feats.drop(columns="model"), dummies], axis=1)
    return feats


def add_labels(feats, failures, hours=24):
    """label = 1 if the machine fails within the NEXT `hours` hours (failure hour itself excluded)."""
    feats = feats.reset_index(drop=True)
    ts = feats["ts"].values
    label = np.zeros(len(feats), dtype=int)
    idx = feats.groupby("machine_id").indices
    for mid, T in failures[["machine_id", "ts"]].drop_duplicates().itertuples(index=False):
        pos = idx[mid]
        t = ts[pos]
        T64 = np.datetime64(T)
        mask = (t >= T64 - np.timedelta64(hours, "h")) & (t < T64)
        label[pos[mask]] = 1
    feats["label"] = label
    return feats