#!/usr/bin/env python3
"""Figure 3B: Cost per scenario. Generates cost curves across volume sweeps (or scenario comparisons)
with stacked/component breakdowns (Staff, Media, Biochem, MALDI, AST) and cost per completed specimen.
Saves both _labelled.png (white bg, axes & labels) and _unlabelled.png (transparent bg, tight crop),
plus table3b_costs_by_scenario.csv to OUTPUT_DIR.

Run:  python "Fig 3B_CostPerScenario.py"
"""
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import stats

import fig_common as fc

# =========================================================== SETTINGS (edit these) ===========================================================
OUTPUT_DIR = Path("manuscript_png/Fig3B_CostPerScenario")
SCENARIO_DIR = Path("results_experiments")

PNG_WIDTH = 5.5                              # inches
LEFT_MARGIN_IN = 0.85                        # inches
DPI = 300

# 1. Volume-sweep curve scenarios (ordered left-to-right along the x-axis)
VOLUME_CURVE_SCENARIOS = [
    ("1.0x\n(Baseline)", SCENARIO_DIR / "scn_baseline"),
    ("1.25x",             SCENARIO_DIR / "scn_all_x1.25"),
    ("1.5x",              SCENARIO_DIR / "scn_all_x1.5"),
    ("2.0x",              SCENARIO_DIR / "scn_all_x2"),
    ("2.5x",              SCENARIO_DIR / "scn_all_x2.5"),
]

# 2. Discrete what-if scenarios for horizontal comparison (top-to-bottom)
DISCRETE_SCENARIOS = {
    "baseline":                    SCENARIO_DIR / "scn_baseline",
    "no_biochem":                  SCENARIO_DIR / "scn_no_biochem",
    "no_float":                    SCENARIO_DIR / "scn_no_float",
    "evening_routine_plus2":       SCENARIO_DIR / "scn_evening_routine_plus2",
    "stool_biochem_x2":            SCENARIO_DIR / "scn_stool_biochem_x2",
    "BCx_Bottle_Shortage":         SCENARIO_DIR / "scn_BCx_Bottle_Shortage",
    "BloodAgar__Shortage":         SCENARIO_DIR / "scn_BloodAgar__Shortage",
    "Accessioning_tech_day_0pt5":  SCENARIO_DIR / "scn_Accessioning_tech_day_0pt5",
    "Routine_day_0pt5":            SCENARIO_DIR / "scn_Routine_day_0pt5",
}

DISCRETE_ORDER = [
    "baseline",
    "no_biochem",
    "no_float",
    "evening_routine_plus2",
    "stool_biochem_x2",
    "BCx_Bottle_Shortage",
    "BloodAgar__Shortage",
    "Accessioning_tech_day_0pt5",
    "Routine_day_0pt5",
]

COST_COMPONENTS = [
    ("staff_cost_per_day",   "Scheduled staffing", "#1f77b4"),
    ("media_cost_per_day",   "Media & bottles",    "#2ca02c"),
    ("biochem_cost_per_day", "Biochemical tests",  "#ff7f0e"),
    ("maldi_cost_per_day",   "MALDI-TOF",          "#9467bd"),
    ("ast_cost_per_day",     "Phoenix AST",        "#d62728"),
]
# ==============================================================================================================================================


def save_both(fig, stem, out_dir=OUTPUT_DIR, dpi=DPI):
    """Save <stem>_labelled.png (white bg, visible axes & labels) and <stem>_unlabelled.png (transparent bg, tight crop)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Labelled version: solid white background, visible axes, tick labels, titles, and legends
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

    # 2. Strip all titles, axis labels, tick values, legends, and text annotations (keep tick marks & axis lines)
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

    # 3. Unlabelled version: transparent background, tight crop around axes & tick marks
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


def _load_run_table(folder: Path, label: str) -> pd.DataFrame | None:
    csv_path = Path(folder) / "run_table.csv"
    if not csv_path.exists():
        print(f"  WARNING: skipping missing {csv_path}")
        return None
    df = pd.read_csv(csv_path)
    required = {"total_cost_per_day", "approx_cost_per_specimen"}
    if not required <= set(df.columns):
        missing = sorted(required - set(df.columns))
        raise SystemExit(f"{csv_path} is missing cost columns {missing}. Re-run simulations with updated simulation_d4.py.")
    df["scenario"] = label
    return df


def _summarize_costs(df: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c, _, _ in COST_COMPONENTS] + ["total_cost_per_day", "approx_cost_per_specimen"]
    rows = []
    for (scn, order_idx), g in df.groupby(["scenario", "_order"], sort=False):
        rec = {"scenario": scn, "_order": order_idx, "n": len(g)}
        for col in cols:
            if col not in g.columns:
                continue
            vals = g[col].dropna().astype(float)
            n = len(vals)
            mean = float(vals.mean()) if n else np.nan
            se = float(vals.sem()) if n > 1 else 0.0
            ci = float(stats.t.ppf(0.975, max(n - 1, 1)) * se) if n > 1 else 0.0
            rec[f"{col}_mean"] = mean
            rec[f"{col}_ci"] = ci
        rows.append(rec)
    return pd.DataFrame(rows).sort_values("_order").reset_index(drop=True)


def plot_volume_cost_curve(summary: pd.DataFrame):
    """Two-panel cost curve across volume scaling:
    Top: stacked daily operating cost breakdown + total cost curve (mean +/- 95% CI).
    Bottom: approximate cost per completed specimen curve (mean +/- 95% CI).
    """
    x = np.arange(len(summary))
    labels = summary["scenario"].tolist()

    fig, (ax_top, ax_bot) = plt.subplots(
        2, 1, figsize=(PNG_WIDTH, 5.2), sharex=True,
        gridspec_kw={"height_ratios": [1.35, 1.0], "hspace": 0.16}
    )

    # Top panel: stacked bars by cost component + total cost curve with 95% CI
    bottom = np.zeros(len(summary))
    for col, disp_name, color in COST_COMPONENTS:
        mean_col = f"{col}_mean"
        if mean_col not in summary.columns:
            continue
        vals = summary[mean_col].fillna(0.0).values
        ax_top.bar(x, vals, bottom=bottom, width=0.52, color=color, alpha=0.82,
                   edgecolor="white", linewidth=0.6, label=disp_name, zorder=2)
        bottom += vals

    tot_mean = summary["total_cost_per_day_mean"].values
    tot_ci = summary["total_cost_per_day_ci"].values
    ax_top.errorbar(
        x, tot_mean, yerr=tot_ci, fmt="o-", color=fc.INK, linewidth=1.6,
        markersize=4.5, capsize=3, capthick=1.0, label="Total daily cost (95% CI)", zorder=4
    )
    ax_top.set_ylabel("Daily operating cost ($/day)")
    ax_top.grid(axis="y", alpha=0.25, zorder=0)
    ax_top.legend(loc="upper left", ncol=2, frameon=False, fontsize=7.5)

    # Bottom panel: cost per completed specimen curve
    cps_mean = summary["approx_cost_per_specimen_mean"].values
    cps_ci = summary["approx_cost_per_specimen_ci"].values
    ax_bot.plot(x, cps_mean, "-", color="#d62728", linewidth=1.8, zorder=3)
    ax_bot.fill_between(x, cps_mean - cps_ci, cps_mean + cps_ci, color="#d62728", alpha=0.18, lw=0, zorder=2)
    ax_bot.errorbar(
        x, cps_mean, yerr=cps_ci, fmt="o", color="#d62728", markersize=4.5,
        capsize=3, capthick=1.0, zorder=4
    )
    ax_bot.set_xticks(x)
    ax_bot.set_xticklabels(labels)
    ax_bot.set_xlabel("Testing volume multiplier")
    ax_bot.set_ylabel("Approx. cost / specimen ($)")
    ax_bot.set_ylim(bottom=0)
    ax_bot.grid(axis="y", alpha=0.25, zorder=0)

    save_both(fig, "03b_volume_cost_curve", OUTPUT_DIR, DPI)


def plot_discrete_scenario_costs(summary: pd.DataFrame):
    """Horizontal stacked bar chart of daily cost components + 95% CI error bars across discrete scenarios."""
    y = np.arange(len(summary))
    labels = [textwrap.fill(s.replace("_", " "), 22) for s in summary["scenario"]]

    h_in = max(3.2, 0.45 * len(summary) + 1.3)
    fig, ax = fc.new_fig(PNG_WIDTH, h_in, left_in=1.55, right_in=0.25, bottom_in=0.55, top_in=0.75)

    left = np.zeros(len(summary))
    for col, disp_name, color in COST_COMPONENTS:
        mean_col = f"{col}_mean"
        if mean_col not in summary.columns:
            continue
        vals = summary[mean_col].fillna(0.0).values
        ax.barh(y, vals, left=left, height=0.62, color=color, alpha=0.85,
                edgecolor="white", linewidth=0.5, label=disp_name, zorder=2)
        left += vals

    tot_mean = summary["total_cost_per_day_mean"].values
    tot_ci = summary["total_cost_per_day_ci"].values
    ax.errorbar(
        tot_mean, y, xerr=tot_ci, fmt="none", ecolor=fc.INK,
        elinewidth=1.1, capsize=2.5, zorder=4
    )

    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel("Daily operating cost ($/day)")
    ax.set_ylabel("Scenario")
    ax.grid(axis="x", alpha=0.25, zorder=0)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=3, frameon=False, fontsize=7.5)

    save_both(fig, "03b_scenarios_daily_cost", OUTPUT_DIR, DPI)


def main():
    fc.apply_style()
    plt.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white"})

    all_tables = []

    # 1. Volume-scaling cost curve
    vol_frames = []
    for idx, (label, folder) in enumerate(VOLUME_CURVE_SCENARIOS):
        df = _load_run_table(folder, label)
        if df is not None:
            df["_order"] = idx
            vol_frames.append(df)

    if vol_frames:
        vol_summary = _summarize_costs(pd.concat(vol_frames, ignore_index=True))
        plot_volume_cost_curve(vol_summary)
        all_tables.append(vol_summary.drop(columns=["_order"]).assign(group="volume_curve"))
    else:
        print("  WARNING: no volume sweep folders found for 03b_volume_cost_curve")

    # 2. Discrete what-if scenarios cost breakdown
    disc_frames = []
    ordered_names = [k for k in DISCRETE_ORDER if k in DISCRETE_SCENARIOS] + [
        k for k in DISCRETE_SCENARIOS if k not in DISCRETE_ORDER
    ]
    for idx, name in enumerate(ordered_names):
        df = _load_run_table(DISCRETE_SCENARIOS[name], name)
        if df is not None:
            df["_order"] = idx
            disc_frames.append(df)

    if disc_frames:
        disc_summary = _summarize_costs(pd.concat(disc_frames, ignore_index=True))
        plot_discrete_scenario_costs(disc_summary)
        all_tables.append(disc_summary.drop(columns=["_order"]).assign(group="discrete_scenarios"))
    else:
        print("  WARNING: no discrete scenario folders found for 03b_scenarios_daily_cost")

    if all_tables:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        pd.concat(all_tables, ignore_index=True).to_csv(
            OUTPUT_DIR / "table3b_costs_by_scenario.csv", index=False, float_format="%.3f"
        )
        print(f"  wrote {OUTPUT_DIR / 'table3b_costs_by_scenario.csv'}")


if __name__ == "__main__":
    main()