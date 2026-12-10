#!/usr/bin/env python3
"""
Figure 4: Real-world disruption trajectories vs. calibrated simulation regimes.
Produces two independent sub-panel PNG pairs (labelled + transparent unlabelled) for vector layout:
  - Panel 4A (04a_bcx_shortage_monthly): 2024 monthly Blood Culture TAT & volume vs. Baseline & Shortage sim.
  - Panel 4B (04b_stool_surge_monthly): Monthly Stool Culture TAT & volume during surge vs. Baseline & Surge sim.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import fig_common as fc

# =========================================================== SETTINGS (edit these) ===========================================================
OUTPUT_DIR = Path("manuscript_png/Fig4_RealWorldDisruptions")
SCENARIO_DIR = Path("results_experiments")

PNG_WIDTH = 4.6          # inches per independent sub-panel
PNG_HEIGHT = 3.1         # inches per independent sub-panel
LEFT_MARGIN_IN = 0.65
RIGHT_MARGIN_IN = 0.65
BOTTOM_MARGIN_IN = 0.55
DPI = 300

# Real-world LIS files (must contain: specimen_type, month, TAT_Hours)
OBS_BCX_2024 = Path("data/observed_2024_lis_clean.csv")
OBS_STOOL_SURGE = Path("data/observed_2024_lis_clean.csv")  # replace with your surge-year LIS CSV if separate

# Simulation folders (from run_scenarios.py)
SIM_BASELINE_DIR = SCENARIO_DIR / "scn_baseline"
SIM_BCX_SHORTAGE_DIR = SCENARIO_DIR / "scn_BCx_Bottle_Shortage_0pt5"   # or scn_BCx_x0.7
SIM_STOOL_SURGE_DIR = SCENARIO_DIR / "scn_Stool_Vol_2pt0x"             # or scn_Stool_Vol_1pt5x

LABEL_SIM_BASE = "Sim: Calibrated baseline"
LABEL_SIM_BCX_SHORT = "Sim: BCx shortage scenario"
LABEL_SIM_STOOL_SURGE = "Sim: Stool surge (2.0x)"

MONTH_ORDER = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# ==============================================================================================================================================

SHORTAGE_C = "#1baf7a"   # distinct green from fig_common FALLBACK_PALETTE for the counterfactual sim line
VOL_BAR_C = "#d8d6cf"


def save_both(fig, stem, out_dir=OUTPUT_DIR, dpi=DPI):
    """Exact Fig2/Fig3 dual-export: white-bg labelled PNG + transparent-bg unlabelled PNG keeping tick marks."""
    out_dir.mkdir(parents=True, exist_ok=True)

    fig.patch.set_facecolor("white")
    fig.patch.set_alpha(1.0)
    for ax in fig.axes:
        ax.set_facecolor("white")
        ax.patch.set_alpha(1.0)
        ax.spines["top"].set_visible(False)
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
            bottom=True, left=True, right=True,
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


def _load_monthly_obs(csv_path: Path, target_group: str) -> pd.DataFrame:
    """Aggregate raw LIS rows by 'month' into n, p50, and p95 TAT."""
    df = pd.read_csv(csv_path, low_memory=False)
    df["group"] = df["specimen_type"].map(lambda x: fc.OBS_TO_GROUP.get(fc.norm(x)))
    df = df[df["group"] == target_group].copy()
    df["tat_h"] = pd.to_numeric(df["TAT_Hours"], errors="coerce")
    df = df.dropna(subset=["tat_h", "month"])
    df["month"] = df["month"].astype(str).str.strip().str[:3].str.title()

    rows = []
    for m in MONTH_ORDER:
        sub = df[df["month"] == m]["tat_h"].values
        if len(sub) > 0:
            rows.append({
                "month": m,
                "n": len(sub),
                "p50": float(np.percentile(sub, 50)),
                "p95": float(np.percentile(sub, 95)),
            })
    return pd.DataFrame(rows)


def _load_sim_summary(mc_dir: Path, target_group: str) -> dict | None:
    """Return mean and 95% CI across replications for p50 and p95 TAT."""
    if not mc_dir.exists():
        print(f"  WARNING: {mc_dir} not found; skipping overlay.")
        return None
    sim, _, _ = fc.load_sim(mc_dir, fc.invert(fc.GROUPS_VALIDATION))
    sub = sim[sim["group"] == target_group]
    if sub.empty:
        return None
    r50 = sub.groupby("rep")["tat_h"].quantile(0.50)
    r95 = sub.groupby("rep")["tat_h"].quantile(0.95)
    m50, c50 = fc.tci(r50)
    m95, c95 = fc.tci(r95)
    return {"p50": m50, "p50_ci": c50, "p95": m95, "p95_ci": c95}


def plot_monthly_panel(
    obs_df: pd.DataFrame,
    sim_base: dict | None,
    sim_alt: dict | None,
    alt_label: str,
    stem: str,
    highlight_months: tuple[str, str] | None = None,
    highlight_label: str = "",
):
    """Build a single dual-axis monthly panel (TAT lines on left axis, specimen volume bars on right axis)."""
    top_in = fc.legend_height_in(6, ncol=2)
    fig, ax = fc.new_fig(
        PNG_WIDTH,
        PNG_HEIGHT + top_in,
        left_in=LEFT_MARGIN_IN,
        right_in=RIGHT_MARGIN_IN,
        bottom_in=BOTTOM_MARGIN_IN,
        top_in=top_in,
    )

    x = np.arange(len(obs_df))

    # Secondary axis (background specimen volume bars)
    ax_vol = ax.twinx()
    ax_vol.spines["top"].set_visible(False)
    ax_vol.spines["left"].set_visible(False)
    ax_vol.spines["right"].set_visible(True)
    ax_vol.spines["right"].set_color(fc.MUTED)
    ax_vol.tick_params(axis="y", colors=fc.MUTED)
    ax_vol.grid(False)
    ax_vol.bar(x, obs_df["n"], width=0.58, color=VOL_BAR_C, alpha=0.55, zorder=1)
    ax_vol.set_ylim(0, obs_df["n"].max() * 1.45)
    ax_vol.set_ylabel("Monthly specimens (n)", color=fc.MUTED)

    # Keep TAT axis drawn on top of volume bars
    ax.set_zorder(ax_vol.get_zorder() + 1)
    ax.patch.set_visible(False)

    # Optional shaded disruption window (e.g., Jul–Oct shortage or surge months)
    if highlight_months is not None:
        m_list = list(obs_df["month"])
        if highlight_months[0] in m_list and highlight_months[1] in m_list:
            i0, i1 = m_list.index(highlight_months[0]), m_list.index(highlight_months[1])
            ax.axvspan(i0 - 0.45, i1 + 0.45, color=fc.OBS24_C, alpha=0.08, zorder=0)
            if highlight_label:
                ax.text((i0 + i1) / 2.0, 0.96, highlight_label, transform=ax.get_xaxis_transform(),
                        ha="center", va="top", fontsize=6.5, color=fc.OBS24_C, fontweight="bold")

    # Simulation reference lines + 95% CI bands (Baseline vs. Counterfactual Scenario)
    for sim_dict, col, ls in [(sim_base, fc.SIM_C, "--"), (sim_alt, SHORTAGE_C, "-.")]:
        if sim_dict is None:
            continue
        for stat in ("p50", "p95"):
            val = sim_dict[stat]
            ci = sim_dict[f"{stat}_ci"]
            ax.axhline(val, color=col, linestyle=ls, linewidth=1.1, zorder=3)
            if np.isfinite(ci):
                ax.axhspan(val - ci, val + ci, color=col, alpha=0.10, zorder=2)

    # Historical LIS trajectories (P95 upper curve, P50 lower curve)
    ax.plot(x, obs_df["p95"], marker="D", markersize=3.8, linestyle="--", linewidth=1.3,
            color=fc.OBS24_C, markerfacecolor="white", markeredgewidth=1.0, zorder=5)
    ax.plot(x, obs_df["p50"], marker="D", markersize=3.8, linestyle="-", linewidth=1.4,
            color=fc.OBS24_C, zorder=5)

    ax.set_xticks(x)
    ax.set_xticklabels(obs_df["month"])
    ax.set_xlim(-0.5, len(obs_df) - 0.5)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Month")
    ax.set_ylabel("Turnaround time (h)")

    handles = [
        Line2D([0], [0], marker="D", color=fc.OBS24_C, linestyle="-", markersize=4, label="LIS P50 (median)"),
        Line2D([0], [0], marker="D", color=fc.OBS24_C, markerfacecolor="white", linestyle="--", markersize=4, label="LIS P95"),
        Patch(facecolor=VOL_BAR_C, edgecolor="none", alpha=0.7, label="Monthly volume (n)"),
    ]
    if sim_base is not None:
        handles.append(Line2D([0], [0], color=fc.SIM_C, linestyle="--", linewidth=1.2, label=LABEL_SIM_BASE))
    if sim_alt is not None:
        handles.append(Line2D([0], [0], color=SHORTAGE_C, linestyle="-.", linewidth=1.2, label=alt_label))

    fc.top_legend(ax, handles, ncol=2)
    save_both(fig, stem, OUTPUT_DIR, DPI)


def main():
    fc.apply_style()
    plt.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white"})

    # --- Panel 4A: 2024 Blood Culture Bottle Shortage ---
    obs_bcx = _load_monthly_obs(OBS_BCX_2024, "Blood culture")
    sim_bcx_base = _load_sim_summary(SIM_BASELINE_DIR, "Blood culture")
    sim_bcx_short = _load_sim_summary(SIM_BCX_SHORTAGE_DIR, "Blood culture")
    obs_bcx.to_csv(OUTPUT_DIR / "table4a_bcx_monthly.csv", index=False, float_format="%.2f")
    plot_monthly_panel(
        obs_df=obs_bcx,
        sim_base=sim_bcx_base,
        sim_alt=sim_bcx_short,
        alt_label=LABEL_SIM_BCX_SHORT,
        stem="04a_bcx_shortage_monthly",
        highlight_months=("Jul", "Oct"),
        highlight_label="2024 Bottle Shortage",
    )

    # --- Panel 4B: Stool Culture Volume Surge ---
    obs_stool = _load_monthly_obs(OBS_STOOL_SURGE, "Stool")
    sim_stool_base = _load_sim_summary(SIM_BASELINE_DIR, "Stool")
    sim_stool_surge = _load_sim_summary(SIM_STOOL_SURGE_DIR, "Stool")
    obs_stool.to_csv(OUTPUT_DIR / "table4b_stool_monthly.csv", index=False, float_format="%.2f")
    plot_monthly_panel(
        obs_df=obs_stool,
        sim_base=sim_stool_base,
        sim_alt=sim_stool_surge,
        alt_label=LABEL_SIM_STOOL_SURGE,
        stem="04b_stool_surge_monthly",
        highlight_months=None,  # set e.g. ("Jun", "Aug") once you confirm your surge months
        highlight_label="Stool Surge",
    )


if __name__ == "__main__":
    main()