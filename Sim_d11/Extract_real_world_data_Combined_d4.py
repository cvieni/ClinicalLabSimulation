import os
import json
import numpy as np
import pandas as pd
import scipy.stats as stats
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path

sns.set_theme(style="whitegrid")
plt.rcParams.update({'font.size': 11})


def extract_all_specimen_metrics(csv_path, png_dir, json_dir, year, has_ttp=False, save_plots=True):
    base_filename = os.path.splitext(os.path.basename(csv_path))[0]
    os.makedirs(png_dir, exist_ok=True)
    os.makedirs(json_dir, exist_ok=True)

    df = pd.read_csv(csv_path)
    total_raw_records = len(df)
    print(f"\n================ ROW COUNT AUDIT: {base_filename} ================")
    print(f"1. Deduplicated CSV rows (unique specimens): {total_raw_records:,}")

    # -------------------------------------------------------------
    # 0. Datetime Parsing & Strict Cancellation Classification
    # -------------------------------------------------------------
    date_cols = ["IN_LAB_WHEN", "RECEIVE_WHEN", "CULTURE_START_WHEN", "CANCEL_WHEN", "RPT_WHEN", "COMPLETE_WHEN"]
    for col in date_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    NO_CANCEL = {"", "-1", "-1.0", "0", "0.0", "nan", "none", "null", "<na>", "nat"}
    if "is_canceled" in df.columns:
        has_cancel = df["is_canceled"].fillna(False).astype(bool)
    elif "CANCEL_CODE" in df.columns:
        has_cancel = df["CANCEL_CODE"].notna() & ~df["CANCEL_CODE"].astype(str).str.strip().str.lower().isin(NO_CANCEL)
    elif "CANCEL_BY" in df.columns:
        has_cancel = df["CANCEL_BY"].notna() & ~df["CANCEL_BY"].astype(str).str.strip().str.lower().isin(NO_CANCEL)
    else:
        has_cancel = pd.Series(False, index=df.index)

    if "CANCEL_WHEN" in df.columns:
        valid_cw = df["CANCEL_WHEN"].notna() & (df["CANCEL_WHEN"] > pd.Timestamp("2000-01-01"))
        pre_lab_mask = has_cancel & (df["IN_LAB_WHEN"].isna() | (valid_cw & (df["CANCEL_WHEN"] < df["IN_LAB_WHEN"])))
    else:
        pre_lab_mask = has_cancel & df["IN_LAB_WHEN"].isna()

    lab_cancel_mask = has_cancel & ~pre_lab_mask
    df["is_lab_canceled"] = lab_cancel_mask

    # Drop pre-lab cancellations and rows missing arrival timestamp
    df = df[~pre_lab_mask].dropna(subset=["IN_LAB_WHEN"]).copy()

    total_pre_lab = int(pre_lab_mask.sum())
    total_lab_canceled = int(df["is_lab_canceled"].sum())
    cancel_counts = (
        df.loc[df["is_lab_canceled"], "CANCEL_CODE"]
        .astype(str).str.strip()
        .replace({"": "Unspecified", "nan": "Unspecified", "NA": "Unspecified"})
        .value_counts()
        if "CANCEL_CODE" in df.columns else pd.Series(dtype=int)
    )

    cancellation_metrics = {
        "total_raw_records": int(total_raw_records),
        "pre_lab_canceled": total_pre_lab,
        "lab_processed_then_canceled": total_lab_canceled,
        "lab_cancel_rate_pct": round((total_lab_canceled / max(len(df), 1)) * 100, 3),
        "cancel_code_counts": cancel_counts.to_dict(),
    }

    # -------------------------------------------------------------
    # 1. Arrival Weights & Daily Mean Volumes (Observed Date Span)
    # -------------------------------------------------------------
    df["arrival_hour"] = df["IN_LAB_WHEN"].dt.hour
    df["is_weekend"] = df["IN_LAB_WHEN"].dt.dayofweek >= 5
    df["day_type"] = np.where(df["is_weekend"], "Weekend", "Weekday")

    # Use actual observed calendar span in the pull (handles partial years like 2026 Jan 1 - Nov 30 = 334 days)
    min_date = df["IN_LAB_WHEN"].dt.floor("D").min()
    max_date = df["IN_LAB_WHEN"].dt.floor("D").max()

    CALENDAR_DAYS_BY_YEAR = {
        2024: 365,
        2025: 365,
        2026: 334,
    }
    calendar_days = CALENDAR_DAYS_BY_YEAR.get(int(year), 365)

    # Exact weekday / weekend day counts within that pull window
    pull_start = pd.Timestamp(f"{int(year)}-01-01")
    pull_end = pull_start + pd.Timedelta(days=calendar_days - 1)
    all_dates = pd.date_range(pull_start, pull_end, freq="D")
    n_weekdays = int((all_dates.dayofweek < 5).sum())
    n_weekends = int((all_dates.dayofweek >= 5).sum())

    hourly_counts = df["arrival_hour"].value_counts().reindex(range(24), fill_value=0)
    hourly_arrival_weights = (hourly_counts / max(hourly_counts.sum(), 1)).round(4).tolist()

    weekday_counts = df[~df["is_weekend"]]["arrival_hour"].value_counts().reindex(range(24), fill_value=0)
    weekend_counts = df[df["is_weekend"]]["arrival_hour"].value_counts().reindex(range(24), fill_value=0)

    weekday_weights = (weekday_counts / max(weekday_counts.sum(), 1)).round(4).tolist()
    weekend_weights = (weekend_counts / max(weekend_counts.sum(), 1)).round(4).tolist()

    daily_volume_mean = round(len(df) / calendar_days, 2)
    weekday_daily_mean = round((~df["is_weekend"]).sum() / n_weekdays, 2)
    weekend_daily_mean = round(df["is_weekend"].sum() / n_weekends, 2)

    

    # -------------------------------------------------------------
    # 1B. Accessioning / Central Processing Time
    # -------------------------------------------------------------
    if "Time2Accession" in df.columns:
        df["accession_time_min"] = pd.to_numeric(df["Time2Accession"], errors="coerce")
    elif "CULTURE_START_WHEN" in df.columns:
        df["accession_time_min"] = (df["CULTURE_START_WHEN"] - df["IN_LAB_WHEN"]).dt.total_seconds() / 60.0
    else:
        df["accession_time_min"] = np.nan

    raw_acc = df["accession_time_min"].dropna()
    raw_acc = raw_acc[(raw_acc >= 0.1) & (raw_acc <= 120.0)]

    if not raw_acc.empty:
        valid_acc = raw_acc[(raw_acc >= raw_acc.quantile(0.025)) & (raw_acc <= raw_acc.quantile(0.975))]
        if valid_acc.empty:
            valid_acc = raw_acc
        m, s = float(valid_acc.mean()), float(valid_acc.std())
        if s > 0 and m > 0:
            log_var = np.log(1 + (s**2 / m**2))
            sigma_val, mu_val = float(np.sqrt(log_var)), float(np.log(m) - log_var / 2)
        else:
            mu_val, sigma_val = float(np.log(max(m, 0.1))), 0.1

        counts, bin_edges = np.histogram(valid_acc, bins=200)
        probs = counts / max(counts.sum(), 1)
        probs = probs / probs.sum()

        accession_config = {
            "units": "minutes",
            "min_accession_min": round(float(valid_acc.min()), 2),
            "max_accession_min": round(float(valid_acc.quantile(0.99)), 2),
            "mean_accession_min": round(m, 2),
            "std_accession_min": round(s, 2),
            "lognormal_sigma": sigma_val,
            "lognormal_mu": mu_val,
            "bin_probabilities": probs.tolist(),
            "bin_edges": bin_edges.round(3).tolist(),
        }
    else:
        valid_acc = pd.Series(dtype=float)
        default_edges = np.linspace(1.0, 5.0, 11)
        accession_config = {
            "units": "minutes",
            "min_accession_min": 2.0,
            "max_accession_min": 10.0,
            "mean_accession_min": 5.0,
            "std_accession_min": 2.0,
            "lognormal_sigma": 0.7,
            "lognormal_mu": float(np.log(5.0) - (0.7**2 / 2)),
            "bin_probabilities": np.full(10, 0.1).tolist(),
            "bin_edges": default_edges.round(3).tolist(),
        }

    # -------------------------------------------------------------
    # 2. Positivity & Organism Multiplicity Metrics (from R dedup)
    # -------------------------------------------------------------
    active_df = df[~df["is_lab_canceled"]].copy()
    n_active = max(len(active_df), 1)

    if "is_positive" in active_df.columns:
        is_pos = active_df["is_positive"].fillna(False).astype(bool)
    elif "n_organisms" in active_df.columns:
        is_pos = pd.to_numeric(active_df["n_organisms"], errors="coerce").fillna(0) >= 1
    else:
        is_pos = pd.Series(False, index=active_df.index)

    n_org = pd.to_numeric(active_df.get("n_organisms", is_pos.astype(int)), errors="coerce").fillna(0).astype(int)
    # Ensure any positive specimen has at least 1 organism
    n_org = np.where(is_pos & (n_org < 1), 1, n_org)
    n_org_capped = np.minimum(n_org, 4)

    n_pos = int(is_pos.sum())
    positivity_rate = round(n_pos / n_active, 4)

    if n_pos > 0:
        pos_orgs = n_org_capped[is_pos]
        p_1 = round(float((pos_orgs == 1).mean()), 4)
        p_2 = round(float((pos_orgs == 2).mean()), 4)
        p_3 = round(float((pos_orgs == 3).mean()), 4)
        p_4p = round(float((pos_orgs >= 4).mean()), 4)
        polymicrobial_rate = round(float((pos_orgs >= 2).mean()), 4)
    else:
        p_1, p_2, p_3, p_4p, polymicrobial_rate = 1.0, 0.0, 0.0, 0.0, 0.0

    positivity_metrics = {
        "active_specimens": int(len(active_df)),
        "positive_specimens": n_pos,
        "positivity_rate": positivity_rate,
        "polymicrobial_rate_given_positive": polymicrobial_rate,
        # Conditional distribution P(n_organisms = k | positive)
        "organism_dist_given_positive": {
            "1_organism": p_1,
            "2_organisms": p_2,
            "3_organisms": p_3,
            "4_plus_organisms": p_4p,
        },
        # Unconditional probabilities among all active specimens (for legacy colony_percent params)
        "second_colony_percent": round(float((n_org_capped >= 2).sum() / n_active), 4),
        "third_colony_percent": round(float((n_org_capped >= 3).sum() / n_active), 4),
        "four_colony_percent": round(float((n_org_capped >= 4).sum() / n_active), 4),
    }

    # -------------------------------------------------------------
    # 3. Turnaround Time (TAT) & Extended Read Metrics (All Types)
    # -------------------------------------------------------------
    if "TAT_hours" in active_df.columns:
        tat_hrs = pd.to_numeric(active_df["TAT_hours"], errors="coerce")
    elif "COMPLETE_WHEN" in active_df.columns:
        tat_hrs = (active_df["COMPLETE_WHEN"] - active_df["IN_LAB_WHEN"]).dt.total_seconds() / 3600.0
    else:
        tat_hrs = pd.Series(np.nan, index=active_df.index)

    valid_tat_mask = tat_hrs.notna() & (tat_hrs > 0) & (tat_hrs <= 720)  # cap at 30 days
    neg_tat = tat_hrs[valid_tat_mask & (~is_pos)]
    pos_tat = tat_hrs[valid_tat_mask & is_pos]

    # Extended hold threshold (e.g. > 240h = 10 days for 14-day fungal/AFB/anaerobe protocols)
    ext_thresh = 240.0
    if not neg_tat.empty:
        ext_mask = neg_tat > ext_thresh
        ext_frac = round(float(ext_mask.mean()), 4)
        std_neg_tat = neg_tat[~ext_mask] if (~ext_mask).any() else neg_tat
        ext_neg_tat = neg_tat[ext_mask]
        hold_range = (
            round(float(std_neg_tat.quantile(0.10)), 1),
            round(float(std_neg_tat.quantile(0.75)), 1),
        )
        ext_range = (
            (round(float(ext_neg_tat.quantile(0.10)), 1), round(float(ext_neg_tat.quantile(0.90)), 1))
            if not ext_neg_tat.empty else (0.0, 0.0)
        )
    else:
        ext_frac, hold_range, ext_range = 0.0, (24.0, 48.0), (0.0, 0.0)

    pos_delay = (
        round(max(float(pos_tat.median() - neg_tat.median()), 0.0), 1)
        if (not pos_tat.empty and not neg_tat.empty) else 0.0
    )

    tat_metrics = {
        "n_valid_tat": int(valid_tat_mask.sum()),
        "neg_median_hrs": round(float(neg_tat.median()), 2) if not neg_tat.empty else None,
        "neg_p90_hrs": round(float(neg_tat.quantile(0.90)), 2) if not neg_tat.empty else None,
        "pos_median_hrs": round(float(pos_tat.median()), 2) if not pos_tat.empty else None,
        "pos_p90_hrs": round(float(pos_tat.quantile(0.90)), 2) if not pos_tat.empty else None,
        "hold_hours": list(hold_range),
        "extended_fraction": ext_frac,
        "extended_hours": list(ext_range),
        "positive_delay_hours": pos_delay,
    }

    # -------------------------------------------------------------
    # 4. Time-to-Positivity (TTP) for Automated Bottles (BCx / BodyFluid)
    # -------------------------------------------------------------
    ttp_config = None
    if has_ttp and "Time2Pos_min" in active_df.columns:
        ttp_min = pd.to_numeric(active_df["Time2Pos_min"], errors="coerce")
        max_ttp_limit = 7500 if "bcx" in base_filename.lower() else 15000
        pos_ttp_hrs = ttp_min[is_pos & (ttp_min > 0) & (ttp_min <= max_ttp_limit)] / 60.0

        if not pos_ttp_hrs.empty:
            shape, loc, scale = stats.lognorm.fit(pos_ttp_hrs)
            counts, bin_edges = np.histogram(pos_ttp_hrs, bins=100)
            probs = counts / max(counts.sum(), 1)
            probs = probs / probs.sum()

            ttp_config = {
                "fit_model": "lognorm",
                "units": "hours",
                "params": {
                    "shape": round(float(shape), 4),
                    "loc": round(float(loc), 4),
                    "scale": round(float(scale), 4),
                },
                "min_ttp_hrs": round(float(pos_ttp_hrs.min()), 2),
                "max_ttp_hrs": round(float(pos_ttp_hrs.max()), 2),
                "hourly_weights_weekday": weekday_weights,
                "hourly_weights_weekend": weekend_weights,
                "distribution": "binned_categorical",
                "bin_probabilities": probs.tolist(),
                "bin_edges": bin_edges.round(3).tolist(),
            }

            if save_plots:
                plt.figure(figsize=(10, 5))
                sns.histplot(pos_ttp_hrs, stat="density", bins=40, color="#2b5c8f", edgecolor="black", alpha=0.6, label="Historical TTP")
                x_axis = np.linspace(0, pos_ttp_hrs.max(), 300)
                plt.plot(x_axis, stats.lognorm.pdf(x_axis, s=shape, loc=loc, scale=scale), "r-", lw=2.5,
                         label=f"LogNorm (s={shape:.2f}, scale={scale:.2f})")
                plt.title(f"{base_filename} - Time-to-Positivity (TTP)", fontsize=14, fontweight="bold")
                plt.xlabel("Hours")
                plt.legend()
                plt.tight_layout()
                plt.savefig(os.path.join(png_dir, f"{base_filename}_TimeToPositive_distribution.png"), dpi=300)
                plt.close()

            if save_plots:
                # Plot A: Hourly Arrivals (Weekday vs Weekend)
                hourly_daytype_avg = (
                    df.groupby(["day_type", "arrival_hour", df["IN_LAB_WHEN"].dt.date])
                    .size()
                    .groupby(["day_type", "arrival_hour"])
                    .mean()
                    .reset_index(name="avg_samples")
                )
                plt.figure(figsize=(12, 5))
                sns.barplot(
                    data=hourly_daytype_avg, x="arrival_hour", y="avg_samples",
                    hue="day_type", palette={"Weekday": "#1f77b4", "Weekend": "#ff7f0e"},
                    edgecolor="black", alpha=0.85,
                )
                plt.title(f"{base_filename} - Average Sample Volume Received by Hour", fontsize=14, fontweight="bold")
                plt.xlabel("Hour of Day (00:00 - 23:00)")
                plt.ylabel("Average Samples Received per Hour")
                plt.xticks(ticks=range(24), labels=[f"{h:02d}:00" for h in range(24)], rotation=45)
                plt.tight_layout()
                plt.savefig(os.path.join(png_dir, f"{base_filename}_hourly_arrivals_weekday_vs_weekend.png"), dpi=300)
                plt.close()

                # Plot B: Top Cancel Codes
                if not cancel_counts.empty:
                    top_cancels = cancel_counts.head(10).reset_index()
                    top_cancels.columns = ["Cancel_Code", "Count"]
                    plt.figure(figsize=(10, 5))
                    ax3 = sns.barplot(
                        data=top_cancels, x="Count", y="Cancel_Code",
                        hue="Cancel_Code", palette="Reds_r", legend=False, edgecolor="black"
                    )
                    plt.title(f"{base_filename} - Top Cancel Codes (Total: {total_lab_canceled:,} | Rate: {cancellation_metrics['lab_cancel_rate_pct']}%)",
                            fontsize=13, fontweight="bold")
                    for p in ax3.patches:
                        w = p.get_width()
                        ax3.annotate(f"{int(w):,}", (w, p.get_y() + p.get_height() / 2.0),
                                    ha="left", va="center", xytext=(5, 0), textcoords="offset points")
                    plt.tight_layout()
                    plt.savefig(os.path.join(png_dir, f"{base_filename}_cancel_codes_distribution.png"), dpi=300)
                    plt.close()

                # Plot C: Accessioning Time Distribution
                if not valid_acc.empty:
                    plt.figure(figsize=(10, 5))
                    sns.histplot(valid_acc, bins=40, kde=True, color="#2ca02c", edgecolor="black", alpha=0.65)
                    plt.axvline(accession_config["mean_accession_min"], color="red", linestyle="--", lw=2,
                                label=f"Mean: {accession_config['mean_accession_min']:.1f} min")
                    plt.axvline(accession_config["max_accession_min"], color="darkorange", linestyle=":", lw=2,
                                label=f"99th Pct: {accession_config['max_accession_min']:.1f} min")
                    plt.title(f"{base_filename} - Accessioning Processing Time Distribution", fontsize=14, fontweight="bold")
                    plt.xlabel("Accessioning Duration (Minutes)")
                    plt.xlim(0, max(accession_config["max_accession_min"] * 1.15, 10))
                    plt.legend()
                    plt.tight_layout()
                    plt.savefig(os.path.join(png_dir, f"{base_filename}_accession_time_distribution.png"), dpi=300)
                    plt.close()

    # -------------------------------------------------------------
    # 5. Summary Print & JSON Export
    # -------------------------------------------------------------
    print(f"Observed span: {calendar_days} days ({min_date.date()} -> {max_date.date()})")
    print(f"Daily Volume Mean: {daily_volume_mean} (Weekday: {weekday_daily_mean}, Weekend: {weekend_daily_mean})")
    print(f"Positivity Rate: {positivity_rate*100:.1f}% | Polymicrobial (given pos): {polymicrobial_rate*100:.1f}% "
          f"[1:{p_1:.2f}, 2:{p_2:.2f}, 3:{p_3:.2f}, 4+:{p_4p:.2f}]")
    print(f"TAT Median (Neg / Pos): {tat_metrics['neg_median_hrs']}h / {tat_metrics['pos_median_hrs']}h | "
          f"Extended (>240h): {ext_frac*100:.1f}%")

    output_data = {
        "observed_days": calendar_days,
        "daily_volume_mean": daily_volume_mean,
        "weekday_daily_volume_mean": weekday_daily_mean,
        "weekend_daily_volume_mean": weekend_daily_mean,
        "hourly_weights_overall": hourly_arrival_weights,
        "hourly_weights_weekday": weekday_weights,
        "hourly_weights_weekend": weekend_weights,
        "cancellation_metrics": cancellation_metrics,
        "accession_time_config": accession_config,
        "positivity_metrics": positivity_metrics,
        "tat_metrics": tat_metrics,
    }
    if ttp_config is not None:
        output_data["ttp_config"] = ttp_config

    json_out_path = os.path.join(json_dir, f"{base_filename}_calibrated_params.json")
    with open(json_out_path, "w") as f:
        json.dump(output_data, f, indent=4)
    print(f"--> Saved JSON: {json_out_path}")

    return output_data




if __name__ == "__main__":

    # =========================================================================
    # TOGGLE YEAR HERE ("2024",  "2025", "2026")
    # =========================================================================
    TARGET_YEAR = "2024"
    # TARGET_YEAR = "2025"
    # TARGET_YEAR = "2026"

    BASE_DIR = Path(__file__).resolve().parent.parent
    # print("BASE_DIR == :", BASE_DIR_parent)
    proj_dir = BASE_DIR / "ARUP_data"
    data_dir = proj_dir / f"Filtered_{TARGET_YEAR}_sql"
    png_dir = proj_dir / f"png_{TARGET_YEAR}_direct"
    json_dir = proj_dir / f"json_clned_data_{TARGET_YEAR}"

    # Automated bottle-incubated specimen types (extract TTP curves)
    ttp_specimen_files = {
        "BCx":       data_dir / f"BCx_Filtered_{TARGET_YEAR}.csv",
        "BodyFluid": data_dir / f"BodyFluid_Filtered_{TARGET_YEAR}.csv",
    }

    # Manual / WASP plated specimen types
    plated_specimen_files = {
        "Bone":           data_dir / f"Bone_Filtered_{TARGET_YEAR}.csv",
        "Urine_Inv":      data_dir / f"InvUrine_{TARGET_YEAR}.csv",
        "Urine_Inv_UofU": data_dir / f"Inv_Urine_UofU_{TARGET_YEAR}.csv",
        "Urine_NonInv":   data_dir / f"NonInv_Urine_{TARGET_YEAR}.csv",
        "Urine_NonInv_UofU": data_dir / f"NonInv_Urine_UofU_{TARGET_YEAR}.csv",
        "Resp_NonCF":     data_dir / f"RespNonCF_Filtered_{TARGET_YEAR}.csv",
        "Resp_CF":        data_dir / f"RespCF_Filtered_{TARGET_YEAR}.csv",
        "Tissue_genital": data_dir / f"Tiss_genital_{TARGET_YEAR}.csv",
        "Tissue_FNA":     data_dir / f"Tiss_FNA_{TARGET_YEAR}.csv",
        "Tissue_other":   data_dir / f"TissueCleaned_{TARGET_YEAR}.csv",
        "Wound_genital":  data_dir / f"Wound_genital_{TARGET_YEAR}.csv",
        "Wound_other":    data_dir / f"Wound_Cleaned_{TARGET_YEAR}.csv",
        "Stool_Ecoli":    data_dir / f"Stool_Ecoli_{TARGET_YEAR}.csv",
        "Stool_Campy":    data_dir / f"Stool_Campy_{TARGET_YEAR}.csv",
        "Stool_Vibrio":   data_dir / f"Stool_Vibrio_{TARGET_YEAR}.csv",
        "Stool_Yersinia": data_dir / f"Stool_Yersinia_{TARGET_YEAR}.csv",
    }

    for spec_type, csv_path in ttp_specimen_files.items():
        if csv_path.exists():
            extract_all_specimen_metrics(str(csv_path), str(png_dir), str(json_dir), TARGET_YEAR, has_ttp=True)
        else:
            print(f"Warning: Missing {spec_type} at {csv_path}")

    for spec_type, csv_path in plated_specimen_files.items():
        if csv_path.exists():
            extract_all_specimen_metrics(str(csv_path), str(png_dir), str(json_dir), TARGET_YEAR, has_ttp=False)
        else:
            print(f"Warning: Missing {spec_type} at {csv_path}")