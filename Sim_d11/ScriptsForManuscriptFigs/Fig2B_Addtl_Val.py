#!/usr/bin/env python3
"""Figure 2B: Additional operational validation panels (beyond TAT).
Generates three multi-faceted validation figures (both _labelled.png and _unlabelled.png)
and writes table2b_validation_addtl.csv to OUTPUT_DIR:
  1. 02c_validation_volume_positivity : Daily volume & culture positivity rate (%) by specimen type
  2. 02d_validation_preanalytical_lag : Pre-analytical (receipt/arrival -> plated/in-lab) P50 & P95 lag (h)
  3. 02e_validation_report_hour       : Time-of-day final result verification profile (0-23 h, % of reports)

Run from anywhere:  python ScriptsForManuscriptFigs/Fig2B_Valid_Addtl.py
"""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

# Ensure fig_common can be imported regardless of current working directory
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import fig_common as fc

# =========================================================== SETTINGS (edit these) ===========================================================
OUTPUT_DIR = PROJECT_ROOT / "manuscript_png/Fig2B_Validation_Addtl"
PNG_WIDTH = 7.4                              # inches for 2-panel figures (02c, 02d)
PNG_WIDTH_HOUR = 6.2                         # inches for 24-hour verification profile (02e)
LEFT_MARGIN_IN = 1.75                        # room for y-axis specimen labels
LEGEND_COLUMNS = 3
PNG_HEIGHT = None                            # None = automatic from row count (0.3 in per row + 1.6)
DPI = 300

MC_DIR = PROJECT_ROOT / "results_experiments/scn_baseline"
OBS_2025 = [PROJECT_ROOT / "data/observed_2025_lis_clean.csv"]
OBS_2024 = [PROJECT_ROOT / "data/observed_2024_lis_clean.csv"]   # [] = none
OBS_EXCLUDE = None
LABEL_2025 = "LIS 2025 (tuned)"
LABEL_2024 = "LIS 2024 (validation)"
LABEL_SIM = "Simulated (mean, 95% CI)"

SPECIMEN_ORDER = [
    "Blood culture", "Body fluid", "Bone", "Tissue", "Tissue (FNA)", "Tissue (genital)", "Wound", "Wound (genital)",
    "Stool", "Stool 60134 (E. coli)", "Stool 60135 (Campylobacter)", "Stool 60136 (Vibrio)", "Stool 60137 (Yersinia)",
    "Respiratory (non-CF)", "Respiratory (CF)", "Urine",
]
# ==============================================================================================================================================


def save_both(fig, stem, out_dir=OUTPUT_DIR, dpi=DPI):
    """Save <stem>_labelled.png (white bg, visible axes & labels) and <stem>_unlabelled.png (transparent bg, tight crop)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    fig.patch.set_facecolor("white")
    fig.patch.set_alpha(1.0)
    for ax in fig.axes:
        ax.set_facecolor("white")
        ax.patch.set_alpha(1.0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["bottom"].set_visible(True)
        ax.spines["left"].set_visible(True)
        ax.tick_params(which="both", bottom=True, left=True)

    fig.savefig(
        out_dir / f"{stem}_labelled.png",
        dpi=dpi,
        transparent=False,
        facecolor="white",
        edgecolor="none",
        bbox_inches="tight",
        pad_inches=0.04,
    )

    for ax in fig.axes:
        ax.set_title("")
        ax.set_xlabel("")
        ax.set_ylabel("")
        ax.tick_params(
            which="both",
            bottom=True, left=True,
            labelbottom=False, labelleft=False, labelright=False, labeltop=False,
        )
        if ax.get_legend():
            ax.get_legend().remove()
        for t in ax.texts:
            t.set_visible(False)

    for lg in list(fig.legends):
        lg.remove()
    if fig._suptitle is not None:
        fig._suptitle.set_visible(False)

    fig.patch.set_facecolor("none")
    fig.patch.set_alpha(0.0)
    for ax in fig.axes:
        ax.set_facecolor("none")
        ax.patch.set_alpha(0.0)

    fig.savefig(
        out_dir / f"{stem}_unlabelled.png",
        dpi=dpi,
        transparent=True,
        facecolor="none",
        edgecolor="none",
        bbox_inches="tight",
        pad_inches=0.02,
    )
    plt.close(fig)
    print(f"  wrote {stem}_labelled.png & {stem}_unlabelled.png")


def _find_col(df: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    low = {c.lower(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in low:
            return low[cand.lower()]
    return None


def _extract_sim_extras(sim: pd.DataFrame) -> pd.DataFrame:
    """Derive positivity flag, pre-analytical lag (h), and completion hour-of-day (0-23) on simulated specimens."""
    out = sim.copy()

    # 1. Positivity flag
    pos_col = _find_col(out, ("is_positive", "positive", "pos", "culture_positive"))
    if pos_col is not None:
        out["_pos"] = pd.to_numeric(out[pos_col], errors="coerce").fillna(0) > 0
    else:
        # Infer from positive pathway timestamps (Bactec positive, MALDI, Phoenix, repeat workup)
        pos_markers = [c for c in out.columns if any(k in c.lower() for k in (
            "bactec_positive", "maldi", "phoenix", "repeat_workup", "biochem", "gram_stain"
        ))]
        if pos_markers:
            out["_pos"] = out[pos_markers].notna().any(axis=1)
        else:
            out["_pos"] = np.nan

    # 2. Pre-analytical lag (hours): arrival -> accession/plating completion
    arr_col = _find_col(out, ("arrived", "1. arrived", "arrival_time", "arrival_min"))
    acc_end_col = _find_col(out, (
        "plating_done", "manual_plating_done", "automated_wasp_done",
        "accession_done", "accession_completed", "in_lab", "inlab"
    ))
    if arr_col and acc_end_col:
        a = pd.to_numeric(out[arr_col], errors="coerce")
        b = pd.to_numeric(out[acc_end_col], errors="coerce")
        lag = (b - a) / 60.0
        out["_pre_lag_h"] = lag.where((lag >= 0) & (lag < 240))
    else:
        out["_pre_lag_h"] = np.nan

    # 3. Completion hour of day (0..23)
    comp_col = _find_col(out, ("completed", "10. completed", "finish_time", "complete_min"))
    if comp_col:
        comp_min = pd.to_numeric(out[comp_col], errors="coerce")
        out["_comp_hour"] = np.floor((comp_min % 1440.0) / 60.0).astype("Int64")
    elif arr_col and "tat_h" in out.columns:
        comp_min = pd.to_numeric(out[arr_col], errors="coerce") + pd.to_numeric(out["tat_h"], errors="coerce") * 60.0
        out["_comp_hour"] = np.floor((comp_min % 1440.0) / 60.0).astype("Int64")
    else:
        out["_comp_hour"] = pd.Series(pd.NA, index=out.index, dtype="Int64")

    return out


def _extract_obs_extras(obs: pd.DataFrame | None) -> pd.DataFrame | None:
    """Derive positivity flag, pre-analytical lag (h), and completion hour-of-day (0-23) from cleaned LIS rows."""
    if obs is None or obs.empty:
        return None
    out = obs.copy()

    # 1. Positivity flag
    pos_col = _find_col(out, ("is_positive", "positive", "pos", "pos_flag", "culture_positive", "abnormal"))
    if pos_col is not None:
        s = out[pos_col]
        if s.dtype == bool:
            out["_pos"] = s
        elif pd.api.types.is_numeric_dtype(s):
            out["_pos"] = s.fillna(0) > 0
        else:
            out["_pos"] = s.astype(str).str.strip().str.lower().isin({"1", "true", "yes", "pos", "positive", "y"})
    else:
        org_col = _find_col(out, ("organism", "organisms", "n_organisms", "isolate_count"))
        if org_col is not None:
            if pd.api.types.is_numeric_dtype(out[org_col]):
                out["_pos"] = out[org_col].fillna(0) > 0
            else:
                out["_pos"] = out[org_col].notna() & (~out[org_col].astype(str).str.lower().isin({"", "nan", "none", "negative", "no growth"}))
        else:
            out["_pos"] = np.nan

    # 2. Pre-analytical lag (hours): direct column or timestamp difference
    lag_col = _find_col(out, ("pre_analytical_lag_h", "accession_lag_h", "receipt_to_inlab_h", "collect_to_receive_h"))
    if lag_col is not None:
        lag = pd.to_numeric(out[lag_col], errors="coerce")
        out["_pre_lag_h"] = lag.where((lag >= 0) & (lag < 240))
    else:
        t0_col = _find_col(out, ("receive_dt", "received_dt", "receipt_time", "collect_dt", "collected_dt"))
        t1_col = _find_col(out, ("inlab_dt", "in_lab_dt", "accession_dt", "plated_dt", "start_dt"))
        if t0_col and t1_col:
            t0 = pd.to_datetime(out[t0_col], errors="coerce")
            t1 = pd.to_datetime(out[t1_col], errors="coerce")
            lag = (t1 - t0).dt.total_seconds() / 3600.0
            out["_pre_lag_h"] = lag.where((lag >= 0) & (lag < 240))
        else:
            out["_pre_lag_h"] = np.nan

    # 3. Result verification hour-of-day (0..23)
    hr_col = _find_col(out, ("verify_hour", "complete_hour", "result_hour", "completed_hour"))
    if hr_col is not None:
        out["_comp_hour"] = pd.to_numeric(out[hr_col], errors="coerce").astype("Int64")
    else:
        comp_dt_col = _find_col(out, ("verify_dt", "verified_dt", "complete_dt", "completed_dt", "result_dt"))
        if comp_dt_col is not None:
            dt = pd.to_datetime(out[comp_dt_col], errors="coerce")
            out["_comp_hour"] = dt.dt.hour.astype("Int64")
        else:
            out["_comp_hour"] = pd.Series(pd.NA, index=out.index, dtype="Int64")

    return out


def _ci95(series: pd.Series) -> float:
    vals = series.dropna().to_numpy(dtype=float)
    if len(vals) < 2:
        return np.nan
    return float(1.96 * np.std(vals, ddof=1) / np.sqrt(len(vals)))


def build_addtl_table(sim: pd.DataFrame, obs25: pd.DataFrame | None, obs24: pd.DataFrame | None, n_days: float) -> pd.DataFrame:
    """Summarize daily volume, positivity %, and pre-analytical lag P50/P95 by specimen group."""
    groups = sorted(set(sim["group"].dropna().unique()) | (set(obs25["group"].dropna().unique()) if obs25 is not None else set()))
    n_reps = max(1, sim["rep"].nunique())

    def _obs_days(df):
        if df is None or df.empty:
            return 365.0
        dt_col = _find_col(df, ("receive_dt", "received_dt", "collect_dt", "verify_dt", "completed_dt"))
        if dt_col:
            d = pd.to_datetime(df[dt_col], errors="coerce").dropna()
            if len(d) > 1:
                span = (d.max() - d.min()).total_seconds() / 86400.0
                if span >= 7:
                    return float(span)
        return 365.0

    days_25 = _obs_days(obs25)
    days_24 = _obs_days(obs24)

    rows = []
    for g in groups:
        sg = sim[sim["group"] == g]
        by_rep = sg.groupby("rep")
        rep_vol = by_rep.size() / max(n_days, 1.0)
        rep_pos = by_rep["_pos"].mean() * 100.0
        rep_lag50 = by_rep["_pre_lag_h"].median()
        rep_lag95 = by_rep["_pre_lag_h"].quantile(0.95)

        r = {
            "group": g,
            "sim_n": int(len(sg)),
            "sim_vol_day": float(rep_vol.mean()) if len(rep_vol) else np.nan,
            "sim_vol_day_ci": _ci95(rep_vol),
            "sim_pos_pct": float(rep_pos.mean()) if len(rep_pos) else np.nan,
            "sim_pos_pct_ci": _ci95(rep_pos),
            "sim_lag_p50": float(rep_lag50.mean()) if len(rep_lag50) else np.nan,
            "sim_lag_p50_ci": _ci95(rep_lag50),
            "sim_lag_p95": float(rep_lag95.mean()) if len(rep_lag95) else np.nan,
            "sim_lag_p95_ci": _ci95(rep_lag95),
        }

        for tag, odf, odays in (("obs2025", obs25, days_25), ("obs2024", obs24, days_24)):
            if odf is None:
                continue
            og = odf[odf["group"] == g]
            r[f"{tag}_n"] = int(len(og))
            r[f"{tag}_vol_day"] = float(len(og) / odays) if len(og) else np.nan
            r[f"{tag}_pos_pct"] = float(og["_pos"].mean() * 100.0) if len(og) and og["_pos"].notna().any() else np.nan
            lag_v = og["_pre_lag_h"].dropna()
            r[f"{tag}_lag_p50"] = float(np.percentile(lag_v, 50)) if len(lag_v) else np.nan
            r[f"{tag}_lag_p95"] = float(np.percentile(lag_v, 95)) if len(lag_v) else np.nan

        rows.append(r)
    return pd.DataFrame(rows)


def _plot_dumbbell_pair(tab: pd.DataFrame, order: list[str], panels: list[tuple[str, str, bool]],
                        has_25: bool, has_24: bool, stem: str):
    """Two-panel horizontal dumbbell plot matching Fig2_ValidationPlot styling."""
    h_in = PNG_HEIGHT if PNG_HEIGHT else 0.3 * len(order) + 1.6
    n_leg = 1 + int(has_25) + int(has_24)
    fig, axes = plt.subplots(1, len(panels), figsize=(PNG_WIDTH, h_in), sharey=True)
    if len(panels) == 1:
        axes = [axes]

    for ax, (metric, xlabel, use_log) in zip(axes, panels):
        for k, g in enumerate(order):
            r = tab[tab["group"] == g].iloc[0]
            sim_v = r.get(f"sim_{metric}", np.nan)
            ci_v = r.get(f"sim_{metric}_ci", np.nan)
            v25 = r.get(f"obs2025_{metric}", np.nan)
            v24 = r.get(f"obs2024_{metric}", np.nan)

            if pd.notna(sim_v) and pd.notna(v25):
                ax.plot([sim_v, v25], [k, k], color=fc.GRID, linewidth=2.2, zorder=1)
            if pd.notna(v25):
                ax.scatter(v25, k, marker="D", s=26, color=fc.OBS_C, zorder=4)
            if pd.notna(v24):
                ax.scatter(v24, k, marker="D", s=26, facecolor="white", edgecolor=fc.OBS24_C, linewidth=1.0, zorder=3)
            if pd.notna(sim_v):
                ax.errorbar(
                    sim_v, k, xerr=ci_v if pd.notna(ci_v) else 0,
                    fmt="o", markersize=4.6, color=fc.SIM_C, ecolor=fc.SIM_C,
                    elinewidth=1, markeredgecolor="white", markeredgewidth=0.6, zorder=5,
                )

        if use_log:
            ax.set_xscale("log")
        else:
            ax.set_xlim(left=0)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel(xlabel)

    axes[0].set_yticks(range(len(order)))
    axes[0].set_yticklabels(order)
    axes[0].set_ylim(-0.6, len(order) - 0.4)
    axes[0].invert_yaxis()
    axes[0].set_ylabel("Specimen type")

    handles = [Line2D([0], [0], marker="o", color="w", markerfacecolor=fc.SIM_C, markersize=5, label=LABEL_SIM)]
    if has_25:
        handles.append(Line2D([0], [0], marker="D", color="w", markerfacecolor=fc.OBS_C, markersize=5, label=LABEL_2025))
    if has_24:
        handles.append(Line2D([0], [0], marker="D", color="w", markerfacecolor="white", markeredgecolor=fc.OBS24_C, markersize=5, label=LABEL_2024))

    fig.subplots_adjust(left=LEFT_MARGIN_IN / PNG_WIDTH, right=0.98, bottom=0.14, top=0.86, wspace=0.12)
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.55, 0.99), ncol=LEGEND_COLUMNS, frameon=False)
    save_both(fig, stem, OUTPUT_DIR, DPI)


def _plot_report_hour_profile(sim: pd.DataFrame, obs25: pd.DataFrame | None, obs24: pd.DataFrame | None, stem: str):
    """24-hour distribution (% of daily reports verified by hour of day) with shift shading."""
    hours = np.arange(24)
    fig, ax = plt.subplots(figsize=(PNG_WIDTH_HOUR, 3.4))

    # Shift background bands: Night (0-7, 23-24), Day (7-15), Evening (15-23)
    ax.axvspan(0, 7, color="#E8EEF5", alpha=0.55, zorder=0)
    ax.axvspan(7, 15, color="#FFF8E6", alpha=0.55, zorder=0)
    ax.axvspan(15, 23, color="#FDECE2", alpha=0.55, zorder=0)
    ax.axvspan(23, 24, color="#E8EEF5", alpha=0.55, zorder=0)

    # Simulated hourly % across replications (mean + 95% band)
    valid_sim = sim.dropna(subset=["_comp_hour"])
    rep_curves = []
    for _, rdf in valid_sim.groupby("rep"):
        counts = rdf["_comp_hour"].value_counts().reindex(hours, fill_value=0).to_numpy(dtype=float)
        tot = counts.sum()
        if tot > 0:
            rep_curves.append(100.0 * counts / tot)

    if rep_curves:
        arr = np.vstack(rep_curves)
        mean_c = arr.mean(axis=0)
        lo_c = np.percentile(arr, 2.5, axis=0)
        hi_c = np.percentile(arr, 97.5, axis=0)
        ax.fill_between(hours + 0.5, lo_c, hi_c, color=fc.SIM_C, alpha=0.22, zorder=2)
        ax.plot(hours + 0.5, mean_c, marker="o", markersize=3.8, linewidth=1.8, color=fc.SIM_C, label=LABEL_SIM, zorder=4)

    for odf, lbl, col, ls in (
        (obs25, LABEL_2025, fc.OBS_C, "-"),
        (obs24, LABEL_2024, fc.OBS24_C, "--"),
    ):
        if odf is not None and odf["_comp_hour"].notna().any():
            counts = odf["_comp_hour"].dropna().value_counts().reindex(hours, fill_value=0).to_numpy(dtype=float)
            tot = counts.sum()
            if tot > 0:
                ax.plot(hours + 0.5, 100.0 * counts / tot, marker="D", markersize=3.6,
                        linewidth=1.5, linestyle=ls, color=col, label=lbl, zorder=3)

    ax.set_xlim(0, 24)
    ax.set_xticks(range(0, 25, 3))
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Hour of day (result verification)")
    ax.set_ylabel("Share of verified reports (%)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.18), ncol=LEGEND_COLUMNS, frameon=False)
    fig.tight_layout()
    save_both(fig, stem, OUTPUT_DIR, DPI)


def main():
    fc.apply_style()
    plt.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white"})

    sim, rt, n_days = fc.load_sim(str(MC_DIR), fc.invert(fc.GROUPS_VALIDATION))
    obs25_raw = fc.load_obs([str(p) for p in OBS_2025], OBS_EXCLUDE) if OBS_2025 else None
    obs24_raw = fc.load_obs([str(p) for p in OBS_2024], OBS_EXCLUDE) if OBS_2024 else None

    simv = _extract_sim_extras(fc.with_stool_split(sim, "sim"))
    o25 = _extract_obs_extras(fc.with_stool_split(obs25_raw, "obs")) if obs25_raw is not None else None
    o24 = _extract_obs_extras(fc.with_stool_split(obs24_raw, "obs")) if obs24_raw is not None else None

    tab = build_addtl_table(simv, o25, o24, n_days)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    tab.to_csv(OUTPUT_DIR / "table2b_validation_addtl.csv", index=False, float_format="%.2f")
    print(f"Wrote {OUTPUT_DIR / 'table2b_validation_addtl.csv'} ({len(tab)} specimen groups)")

    order = fc.ordered(SPECIMEN_ORDER, tab["group"])
    has_25 = o25 is not None
    has_24 = o24 is not None

    # 1. Daily specimen volume & culture positivity rate (%)
    _plot_dumbbell_pair(
        tab, order,
        panels=[("vol_day", "Daily arrivals (specimens/day)", True), ("pos_pct", "Culture positivity (%)", False)],
        has_25=has_25, has_24=has_24,
        stem="02c_validation_volume_positivity",
    )

    # 2. Pre-analytical lag P50 & P95 (hours)
    if tab["sim_lag_p50"].notna().any() or (has_25 and tab.get("obs2025_lag_p50", pd.Series(dtype=float)).notna().any()):
        _plot_dumbbell_pair(
            tab, order,
            panels=[("lag_p50", "Pre-analytical lag P50 (h)", False), ("lag_p95", "Pre-analytical lag P95 (h)", False)],
            has_25=has_25, has_24=has_24,
            stem="02d_validation_preanalytical_lag",
        )
    else:
        print("Skipping 02d_validation_preanalytical_lag (no pre-analytical timestamp columns found).")

    # 3. Time-of-day result verification distribution (0-23 h)
    if simv["_comp_hour"].notna().any():
        _plot_report_hour_profile(simv, o25, o24, stem="02e_validation_report_hour")
    else:
        print("Skipping 02e_validation_report_hour (no completion hour column found).")


if __name__ == "__main__":
    main()