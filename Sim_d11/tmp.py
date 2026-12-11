import pandas as pd

# Convert tracker logs to DataFrame (adjust attribute name if tracker stores .events or .records)
df = pd.DataFrame(tracker.events if hasattr(tracker, "events") else tracker.records)

# Sort each specimen's timeline chronologically and compute elapsed hours to the next event
df = df.sort_values(["spec_type", "spec_id", "time"])
df["next_time"] = df.groupby(["spec_type", "spec_id"])["time"].shift(-1)
df["next_event"] = df.groupby(["spec_type", "spec_id"])["event"].shift(-1)
df["step_hours"] = (df["next_time"] - df["time"]) / 60.0

for stype in ["Stool_Ecoli", "Urine_NonInvasive", "Respiratory"]:
    sub = df[df["spec_type"] == stype].dropna(subset=["step_hours"])
    summary = (
        sub.groupby(["event", "next_event"])["step_hours"]
        .agg(count="count", mean_h="mean", p50_h="median", p95_h=lambda s: s.quantile(0.95))
        .sort_values("mean_h", ascending=False)
    )
    print(f"\n=== {stype} (Top Bottleneck Steps) ===")
    print(summary.head(12).to_string())