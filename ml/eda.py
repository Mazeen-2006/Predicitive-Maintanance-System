import pandas as pd

D = "data/"
m = pd.read_csv(D + "PdM_machines.csv")
t = pd.read_csv(D + "PdM_telemetry.csv", parse_dates=["datetime"])
e = pd.read_csv(D + "PdM_errors.csv", parse_dates=["datetime"])
mt = pd.read_csv(D + "PdM_maint.csv", parse_dates=["datetime"])
f = pd.read_csv(D + "PdM_failures.csv", parse_dates=["datetime"])

print("== 1. Shapes and columns")
for name, df in [("machines", m), ("telemetry", t), ("errors", e), ("maint", mt), ("failures", f)]:
    print(name, df.shape, list(df.columns), "nulls:", int(df.isna().sum().sum()), "dup rows:", int(df.duplicated().sum()))

print("\n== 2. Machines")
print("count:", len(m), "| age range:", m.age.min(), "-", m.age.max())
print(m.model.value_counts().to_string())

print("\n== 3. Telemetry")
print("time range:", t.datetime.min(), "to", t.datetime.max())
rows = t.groupby("machineID").size()
print("rows per machine min/max:", rows.min(), rows.max())
print("duplicate (machine, time):", int(t.duplicated(["machineID", "datetime"]).sum()))
print(t[["volt", "rotate", "pressure", "vibration"]].describe().round(1).to_string())
print("negative values:", int((t[["volt", "rotate", "pressure", "vibration"]] < 0).sum().sum()))

print("\n== 4. Errors by type")
print(e.errorID.value_counts().sort_index().to_string())

print("\n== 5. Maintenance by component")
print(mt.comp.value_counts().sort_index().to_string())

print("\n== 6. Failures")
print("total failure rows:", len(f))
print(f.failure.value_counts().sort_index().to_string())
print("machines with zero failures:", 100 - f.machineID.nunique())

print("\n== 7. Class imbalance (hours within 24h before a failure)")
t["label"] = 0
for mid, ts in f[["machineID", "datetime"]].drop_duplicates().itertuples(index=False):
    mask = (t.machineID == mid) & (t.datetime > ts - pd.Timedelta(hours=24)) & (t.datetime <= ts)
    t.loc[mask, "label"] = 1
print("positive rows:", int(t.label.sum()), "of", len(t), "=", round(100 * t.label.mean(), 2), "%")

print("\n== 8. Do failure times match telemetry times?")
joined = f.merge(t[["machineID", "datetime"]], on=["machineID", "datetime"], how="left", indicator=True)
print(joined["_merge"].value_counts().to_string())