#!/usr/bin/env python3
"""Generate publication-ready figures for Approximate Bayesian Computation (ABC) calibration.
Saves both <stem>_labelled.png and <stem>_unlabelled.png for every figure.

Produces:
  1. abc_prior_vs_posterior             - Prior vs. accepted posterior marginal distributions + 95% CrI
  2. abc_joint_posterior_pairs          - Pairwise joint posterior corner plot colored by ABC distance
  3. abc_epsilon_convergence            - Distance (epsilon) vs. acceptance quantile diagnostic
  4. abc_posterior_predictive_fit       - Observed LIS vs. Best-Fit Simulated TAT50 & TAT95 by specimen group
  5. abc_posterior_predictive_intervals - Observed LIS vs. Full Accepted Posterior Predictive 95% CrI
  6. abc_shrinkage_summary              - Normalized Prior-to-Posterior Uncertainty Shrinkage Forest Plot

Usage:
  python visualize_abc_calibration_4.py --dir results_experiments/abc
"""
import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

DPI = 300


def _norm_key(s: str) -> str:
    """Normalize specimen names so spacing, casing, and parentheses match reliably."""
    return re.sub(r"[^a-z0-9]+", "_", str(s).strip().lower()).strip("_")


# Map normalized LIS CSV names -> (Display Label, list of simulation keys in abc_runs.jsonl)
OBS_TO_DISPLAY_AND_SIM = {
    "blood_culture":        ("Blood Culture", ["BCx"]),
    "bcx":                  ("Blood Culture", ["BCx"]),
    "body_fluid":           ("Body Fluid", ["BodyFluid"]),
    "bodyfluid":            ("Body Fluid", ["BodyFluid"]),
    "bone":                 ("Bone", ["Bone_Cx"]),
    "bone_cx":              ("Bone", ["Bone_Cx"]),
    "fna_tissue":           ("FNA Tissue", ["Tissue_FNA"]),
    "tissue_fna":           ("FNA Tissue", ["Tissue_FNA"]),
    "genital_tissue":       ("Genital Tissue", ["Tissue_genital"]),
    "tissue_genital":       ("Genital Tissue", ["Tissue_genital"]),
    "genital_wound":        ("Genital Wound", ["Wound_Genital"]),
    "wound_genital":        ("Genital Wound", ["Wound_Genital"]),
    "invasive_urine":       ("Invasive Urine", ["Urine_Invasive"]),
    "urine_inv":            ("Invasive Urine", ["Urine_Invasive"]),
    "urine_invasive":       ("Invasive Urine", ["Urine_Invasive"]),
    "non_invasive_urine":   ("Non-Invasive Urine", ["Urine_NonInvasive"]),
    "urine_noninv":         ("Non-Invasive Urine", ["Urine_NonInvasive"]),
    "urine_non_inv":        ("Non-Invasive Urine", ["Urine_NonInvasive"]),
    "urine_noninvasive":    ("Non-Invasive Urine", ["Urine_NonInvasive"]),
    "respiratory_cf":       ("Respiratory (CF)", ["Resp_CystFibrosis", "Resp_CF"]),
    "resp_cf":              ("Respiratory (CF)", ["Resp_CystFibrosis", "Resp_CF"]),
    "resp_cystfibrosis":    ("Respiratory (CF)", ["Resp_CystFibrosis", "Resp_CF"]),
    "respiratory_non_cf":   ("Respiratory (Non-CF)", ["Respiratory", "Resp_NonCF"]),
    "respiratory":          ("Respiratory (Non-CF)", ["Respiratory", "Resp_NonCF"]),
    "resp_noncf":           ("Respiratory (Non-CF)", ["Respiratory", "Resp_NonCF"]),
    "stool":                ("Stool", ["Stool", "Stool_Ecoli", "Stool_EcoliRoutine", "Stool_Campy", "Stool_Vibrio", "Stool_Yersinia"]),
    "tissue":               ("Tissue", ["Tissue"]),
    "wound":                ("Wound", ["Wound"]),
}

DISPLAY_ORDER = [
    "Blood Culture",
    "Body Fluid",
    "Bone",
    "Tissue",
    "FNA Tissue",
    "Genital Tissue",
    "Wound",
    "Genital Wound",
    "Stool",
    "Respiratory (Non-CF)",
    "Respiratory (CF)",
    "Non-Invasive Urine",
    "Invasive Urine",
]


def save_both(fig, stem: str, out_dir: Path, dpi: int = DPI):
    """Save <stem>_labelled.png (white bg, visible axes & labels) and <stem>_unlabelled.png (transparent bg, tight crop around axes & ticks)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Labelled version: solid white background, visible axes, tick labels, titles, and legends
    fig.patch.set_facecolor("white")
    fig.patch.set_alpha(1.0)
    for ax in fig.axes:
        if not ax.get_visible():
            continue
        ax.set_facecolor("white")
        ax.patch.set_alpha(1.0)
        if ax.axison:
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
        if not ax.get_visible():
            continue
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
        if not ax.get_visible():
            continue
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
    print(f"--> Saved: {stem}_labelled.png & {stem}_unlabelled.png")


def _load_observed_map(obs_csv: Path, best_fit_json: Path) -> dict[str, tuple[float, float, list[str]]]:
    """Return {display_label: (obs_p50, obs_p95, sim_keys)} for all specimen types present in observed LIS."""
    raw_rows = []
    if obs_csv.exists():
        odf = pd.read_csv(obs_csv)
        cols = {c.lower(): c for c in odf.columns}
        t_col = next(cols[k] for k in ("type", "specimen_type", "specimen") if k in cols)
        p50_col = next(cols[k] for k in ("p50", "obs_p50", "tat50", "tat_p50", "median") if k in cols)
        p95_col = next(cols[k] for k in ("p95", "obs_p95", "tat95", "tat_p95") if k in cols)
        odf[p50_col] = pd.to_numeric(odf[p50_col], errors="coerce")
        odf[p95_col] = pd.to_numeric(odf[p95_col], errors="coerce")
        odf = odf.dropna(subset=[t_col, p50_col, p95_col]).groupby(t_col, as_index=False)[[p50_col, p95_col]].mean()
        raw_rows = [(str(r[t_col]).strip(), float(r[p50_col]), float(r[p95_col])) for _, r in odf.iterrows()]
    elif best_fit_json.exists():
        by_type = json.loads(best_fit_json.read_text(encoding="utf-8")).get("by_type", {})
        raw_rows = [(t, float(v["obs_p50"]), float(v["obs_p95"])) for t, v in by_type.items()]

    mapped: dict[str, tuple[float, float, list[str]]] = {}
    for raw_name, p50, p95 in raw_rows:
        nk = _norm_key(raw_name)
        if nk in OBS_TO_DISPLAY_AND_SIM:
            disp, sim_keys = OBS_TO_DISPLAY_AND_SIM[nk]
            mapped[disp] = (p50, p95, sim_keys)
        else:
            print(f"  [NOTE] Unmapped specimen in {obs_csv.name}: '{raw_name}' (norm='{nk}')")
            mapped[raw_name] = (p50, p95, [raw_name.replace(" ", "_")])

    ordered = {k: mapped[k] for k in DISPLAY_ORDER if k in mapped}
    for k, v in mapped.items():
        if k not in ordered:
            ordered[k] = v
    return ordered


def _pool_rep_summary(r: dict, sim_keys: list[str]) -> tuple[float, float] | None:
    """Compute volume-weighted (P50, P95) across pooled simulation keys for one replication."""
    w_tot, sum_50, sum_95 = 0.0, 0.0, 0.0
    for sk in sim_keys:
        if f"tat_p50_{sk}" in r and f"tat_p95_{sk}" in r:
            n_k = max(float(r.get(f"n_tat_{sk}", 1.0)), 1.0)
            sum_50 += r[f"tat_p50_{sk}"] * n_k
            sum_95 += r[f"tat_p95_{sk}"] * n_k
            w_tot += n_k
    if w_tot <= 0:
        return None
    return (sum_50 / w_tot, sum_95 / w_tot)


def plot_prior_vs_posterior(df_all: pd.DataFrame, df_post: pd.DataFrame, priors: list[dict], out_dir: Path):
    """Panel of marginal prior vs. accepted posterior distributions with 95% credible intervals."""
    k = len(priors)
    ncols = min(3, k)
    nrows = int(np.ceil(k / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.6 * ncols, 3.6 * nrows), dpi=DPI)
    axes = np.atleast_1d(axes).ravel()

    for idx, pr in enumerate(priors):
        ax = axes[idx]
        nm = pr["name"]
        lo, hi = float(pr["lo"]), float(pr["hi"])
        prior_vals = df_all[nm].to_numpy(dtype=float)
        post_vals = df_post[nm].to_numpy(dtype=float)

        bins = np.linspace(lo, hi, 18)
        ax.hist(prior_vals, bins=bins, density=True, color="#b0b8c4", alpha=0.45,
                edgecolor="white", label="Uniform Prior")
        ax.hist(post_vals, bins=bins, density=True, color="#1f77b4", alpha=0.65,
                edgecolor="black", linewidth=0.6, label="Accepted Posterior")

        if len(np.unique(post_vals)) > 2:
            kde = gaussian_kde(post_vals, bw_method="scott")
            xs = np.linspace(lo, hi, 200)
            ax.plot(xs, kde(xs), color="#0b3d91", lw=2.0)

        med = float(np.median(post_vals))
        q025, q975 = np.percentile(post_vals, [2.5, 97.5])
        ax.axvline(med, color="#d62728", ls="-", lw=2.0, label=f"Median: {med:.3g}")
        ax.axvspan(q025, q975, color="#d62728", alpha=0.12, label=f"95% CrI [{q025:.3g}, {q975:.3g}]")

        ax.set_title(nm, fontsize=9.5, fontweight="bold")
        ax.set_xlabel("Parameter value" if pr["kind"] == "scalar" else "Shift from baseline (hours)", fontsize=8.5)
        ax.set_ylabel("Density", fontsize=8.5)
        ax.legend(loc="upper right", fontsize=7.2, frameon=True, framealpha=0.85)
        ax.grid(True, ls=":", alpha=0.4)

    for j in range(k, len(axes)):
        axes[j].set_visible(False)

    fig.suptitle("Approximate Bayesian Computation: Prior vs. Posterior Parameter Distributions",
                 fontsize=12, fontweight="bold", y=1.01)
    fig.tight_layout()
    save_both(fig, "abc_prior_vs_posterior", out_dir, DPI)


def plot_joint_pairs(df_all: pd.DataFrame, df_post: pd.DataFrame, priors: list[dict], out_dir: Path):
    """Pairwise scatter/corner plot of accepted posterior draws colored by ABC distance."""
    names = [pr["name"] for pr in priors]
    k = len(names)
    if k < 2:
        return

    fig, axes = plt.subplots(k, k, figsize=(2.8 * k + 1.2, 2.8 * k + 0.8), dpi=DPI)
    vmin, vmax = df_post["distance"].min(), df_post["distance"].max()
    sc_handle = None

    for i in range(k):
        for j in range(k):
            ax = axes[i, j]
            if i < j:
                ax.set_visible(False)
                continue
            if i == j:
                vals = df_post[names[i]].to_numpy(dtype=float)
                ax.hist(vals, bins=14, color="#1f77b4", alpha=0.75, edgecolor="black", linewidth=0.5)
                ax.axvline(np.median(vals), color="#d62728", lw=1.6)
            else:
                ax.scatter(df_all[names[j]], df_all[names[i]], s=10, color="#d3d3d3", alpha=0.4, zorder=1)
                sc_handle = ax.scatter(
                    df_post[names[j]], df_post[names[i]],
                    c=df_post["distance"], cmap="viridis_r", vmin=vmin, vmax=vmax,
                    s=28, edgecolors="black", linewidths=0.4, zorder=2
                )
            if i == k - 1:
                ax.set_xlabel(names[j], fontsize=8, rotation=20, ha="right")
            else:
                ax.set_xticklabels([])
            if j == 0 and i > 0:
                ax.set_ylabel(names[i], fontsize=8)
            elif i != j:
                ax.set_yticklabels([])
            ax.tick_params(labelsize=7)

    if sc_handle is not None:
        cbar_ax = fig.add_axes([0.92, 0.25, 0.02, 0.5])
        fig.colorbar(sc_handle, cax=cbar_ax, label="ABC Distance (% MAE)")

    fig.suptitle("Joint Posterior Correlations Among Calibrated Parameters", fontsize=12, fontweight="bold", y=1.01)
    fig.subplots_adjust(right=0.89, wspace=0.14, hspace=0.14)
    save_both(fig, "abc_joint_posterior_pairs", out_dir, DPI)


def plot_epsilon_convergence(df_all: pd.DataFrame, df_post: pd.DataFrame, out_dir: Path):
    """Plot sorted ABC distances and acceptance cutoff epsilon."""
    d_sorted = np.sort(df_all["distance"].to_numpy(dtype=float))
    quantiles = (np.arange(1, len(d_sorted) + 1) / len(d_sorted)) * 100.0
    eps = float(df_post["distance"].max())
    acc_pct = 100.0 * len(df_post) / len(df_all)

    fig, ax = plt.subplots(figsize=(7.5, 4.2), dpi=DPI)
    ax.plot(quantiles, d_sorted, color="#1f77b4", lw=2.2, label="Sorted Sobol Prior Draws")
    ax.axhline(eps, color="#d62728", ls="--", lw=1.6, label=f"Acceptance Threshold ε = {eps:.2f}%")
    ax.axvline(acc_pct, color="#2ca02c", ls=":", lw=1.6, label=f"Accepted Top {acc_pct:.1f}% (n={len(df_post)})")
    ax.fill_between(quantiles[quantiles <= acc_pct], 0, d_sorted[quantiles <= acc_pct],
                    color="#2ca02c", alpha=0.15)

    ax.set_xlabel("Cumulative Quantile of Prior Draws (%)", fontsize=10)
    ax.set_ylabel("Summary Distance d(θ) [Mean % Error on TAT50 & TAT95]", fontsize=10)
    ax.set_title("ABC Tolerance Threshold (ε) and Posterior Convergence", fontsize=11.5, fontweight="bold")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, max(d_sorted) * 1.05)
    ax.legend(loc="upper left", frameon=True, fontsize=8.5)
    ax.grid(True, ls=":", alpha=0.5)

    fig.tight_layout()
    save_both(fig, "abc_epsilon_convergence", out_dir, DPI)


def plot_posterior_predictive_fit(
    abc_dir: Path,
    df_post: pd.DataFrame,
    best_fit_json: Path,
    out_dir: Path,
    obs_csv: Path = Path("data/observed_2025_lis_by_specimen_month.csv"),
):
    """Compare Observed LIS vs. Best-Fit Calibrated Simulated TAT50 and TAT95 across all specimen groups."""
    runs_jsonl = abc_dir / "abc_runs.jsonl"
    if not runs_jsonl.exists() or df_post.empty:
        return

    obs_map = _load_observed_map(obs_csv, best_fit_json)
    if not obs_map:
        return

    best_id = int(df_post.sort_values("distance").iloc[0]["sample_id"])
    best_reps = []
    for line in runs_jsonl.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if int(rec["sample_id"]) == best_id:
            best_reps.append(rec["summary"])
    if not best_reps:
        return

    types, obs_50, sim_50, obs_95, sim_95 = [], [], [], [], []
    for label, (obs_p50_val, obs_p95_val, sim_keys) in obs_map.items():
        rep_vals = [v for r in best_reps if (v := _pool_rep_summary(r, sim_keys)) is not None]
        if not rep_vals:
            continue
        types.append(label)
        sim_50.append(float(np.mean([v[0] for v in rep_vals])))
        sim_95.append(float(np.mean([v[1] for v in rep_vals])))
        obs_50.append(obs_p50_val)
        obs_95.append(obs_p95_val)

    if not types:
        return

    x = np.arange(len(types))
    w = 0.36
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(max(9.0, 0.75 * len(types) + 2.5), 7.6), dpi=DPI, sharex=True)

    ax1.bar(x - w / 2, obs_50, width=w, color="#4a4a4a", label="Observed LIS")
    ax1.bar(x + w / 2, sim_50, width=w, color="#1f77b4", label="ABC Best-Fit Simulation")
    ax1.set_ylabel("Median TAT (Hours)", fontsize=10)
    ax1.set_ylim(0, max(max(sim_50), max(obs_50)) * 1.18)
    ax1.set_title("Posterior Predictive Check: Observed LIS vs. ABC Best-Fit Turnaround Times",
                  fontsize=11.5, fontweight="bold")
    ax1.legend(loc="upper left", frameon=True, fontsize=9)
    ax1.grid(axis="y", ls=":", alpha=0.5)

    ax2.bar(x - w / 2, obs_95, width=w, color="#4a4a4a", label="Observed LIS")
    ax2.bar(x + w / 2, sim_95, width=w, color="#ff7f0e", label="ABC Best-Fit Simulation")
    ax2.set_ylabel("95th Percentile TAT (Hours)", fontsize=10)
    ax2.set_ylim(0, max(max(sim_95), max(obs_95)) * 1.18)
    ax2.set_xticks(x)
    ax2.set_xticklabels(types, rotation=35, ha="right", fontsize=9)
    ax2.legend(loc="upper left", frameon=True, fontsize=9)
    ax2.grid(axis="y", ls=":", alpha=0.5)

    fig.tight_layout()
    save_both(fig, "abc_posterior_predictive_fit", out_dir, DPI)


def plot_posterior_predictive_intervals(
    abc_dir: Path,
    df_post: pd.DataFrame,
    best_fit_json: Path,
    out_dir: Path,
    obs_csv: Path = Path("data/observed_2025_lis_by_specimen_month.csv"),
):
    """Plot full accepted posterior predictive median and 95% CrI across all specimen groups vs. Observed LIS."""
    runs_jsonl = abc_dir / "abc_runs.jsonl"
    if not runs_jsonl.exists():
        return

    obs_map = _load_observed_map(obs_csv, best_fit_json)
    if not obs_map:
        return

    accepted_ids = set(df_post["sample_id"].astype(int).tolist())
    by_sample: dict[int, list[dict]] = {}
    for line in runs_jsonl.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        sid = int(rec["sample_id"])
        if sid in accepted_ids:
            by_sample.setdefault(sid, []).append(rec["summary"])

    if not by_sample:
        return

    types, p50_med, p50_lo, p50_hi, obs_50 = [], [], [], [], []
    p95_med, p95_lo, p95_hi, obs_95 = [], [], [], []

    for label, (obs_p50_val, obs_p95_val, sim_keys) in obs_map.items():
        s50, s95 = [], []
        for reps in by_sample.values():
            rep_vals = [v for r in reps if (v := _pool_rep_summary(r, sim_keys)) is not None]
            if rep_vals:
                s50.append(float(np.mean([v[0] for v in rep_vals])))
                s95.append(float(np.mean([v[1] for v in rep_vals])))

        if not s50:
            continue
        types.append(label)
        p50_med.append(np.median(s50))
        p50_lo.append(np.percentile(s50, 2.5))
        p50_hi.append(np.percentile(s50, 97.5))
        obs_50.append(obs_p50_val)

        p95_med.append(np.median(s95))
        p95_lo.append(np.percentile(s95, 2.5))
        p95_hi.append(np.percentile(s95, 97.5))
        obs_95.append(obs_p95_val)

    if not types:
        return

    x = np.arange(len(types))
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(max(9.0, 0.75 * len(types) + 2.5), 7.6), dpi=DPI, sharex=True)

    yerr50 = [np.array(p50_med) - np.array(p50_lo), np.array(p50_hi) - np.array(p50_med)]
    ax1.errorbar(x - 0.14, p50_med, yerr=yerr50, fmt="o", color="#1f77b4", ecolor="#6baed6",
                 elinewidth=2.2, capsize=4, markersize=6, label="Posterior Predictive Median & 95% CrI")
    ax1.scatter(x + 0.14, obs_50, marker="D", s=48, color="#d62728", zorder=4, label="Observed 2025 LIS")
    ax1.set_ylabel("Median TAT (Hours)", fontsize=10)
    ax1.set_ylim(0, max(max(p50_hi), max(obs_50)) * 1.18)
    ax1.set_title("Full Posterior Predictive Distribution vs. Observed LIS Turnaround Times",
                  fontsize=11.5, fontweight="bold")
    ax1.legend(loc="upper left", frameon=True, fontsize=8.8)
    ax1.grid(axis="y", ls=":", alpha=0.5)

    yerr95 = [np.array(p95_med) - np.array(p95_lo), np.array(p95_hi) - np.array(p95_med)]
    ax2.errorbar(x - 0.14, p95_med, yerr=yerr95, fmt="o", color="#ff7f0e", ecolor="#fdae6b",
                 elinewidth=2.2, capsize=4, markersize=6, label="Posterior Predictive Median & 95% CrI")
    ax2.scatter(x + 0.14, obs_95, marker="D", s=48, color="#d62728", zorder=4, label="Observed 2025 LIS")
    ax2.set_ylabel("95th Percentile TAT (Hours)", fontsize=10)
    ax2.set_ylim(0, max(max(p95_hi), max(obs_95)) * 1.18)
    ax2.set_xticks(x)
    ax2.set_xticklabels(types, rotation=35, ha="right", fontsize=9)
    ax2.legend(loc="upper left", frameon=True, fontsize=8.8)
    ax2.grid(axis="y", ls=":", alpha=0.5)

    fig.tight_layout()
    save_both(fig, "abc_posterior_predictive_intervals", out_dir, DPI)


def plot_shrinkage_summary(df_post: pd.DataFrame, priors: list[dict], out_dir: Path):
    """Normalized [0, 1] forest plot showing prior-to-posterior uncertainty shrinkage and baseline defaults."""
    try:
        import params_config.params_d3 as p
    except Exception:
        p = None

    names, med_norm, lo_norm, hi_norm, def_norm, shrink_labels = [], [], [], [], [], []
    for pr in priors:
        nm = pr["name"]
        plo, phi = float(pr["lo"]), float(pr["hi"])
        span = max(phi - plo, 1e-9)
        vals = df_post[nm].to_numpy(dtype=float)
        q025, med, q975 = np.percentile(vals, [2.5, 50.0, 97.5])

        names.append(nm)
        med_norm.append((med - plo) / span)
        lo_norm.append((q025 - plo) / span)
        hi_norm.append((q975 - plo) / span)
        shrink_pct = max(0.0, (1.0 - (q975 - q025) / span) * 100.0)
        shrink_labels.append(f"-{shrink_pct:.0f}% width")

        if p is not None and hasattr(p, nm):
            raw_def = getattr(p, nm)
            def_val = 0.0 if pr["kind"] == "tuple_shift" else float(raw_def)
            def_norm.append((def_val - plo) / span)
        else:
            def_norm.append(np.nan)

    y = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(8.8, max(3.6, 0.55 * len(names) + 1.4)), dpi=DPI)

    ax.hlines(y, 0.0, 1.0, color="#cfd6df", lw=6.0, label="Uniform Prior Range (100% Width)")
    ax.hlines(y, lo_norm, hi_norm, color="#1f77b4", lw=6.0, label="Posterior 95% Credible Interval")
    ax.scatter(med_norm, y, color="#0b3d91", s=65, zorder=4, label="Posterior Median")
    valid_def = ~np.isnan(def_norm)
    if np.any(valid_def):
        ax.scatter(np.array(def_norm)[valid_def], y[valid_def], marker="D", s=55, color="#d62728",
                   zorder=5, label="Baseline Default (params_d3)")

    for yi, lbl in zip(y, shrink_labels):
        ax.text(1.02, yi, lbl, va="center", ha="left", fontsize=8.5, color="#333333")

    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=9)
    ax.set_xlim(-0.03, 1.18)
    ax.set_xlabel("Normalized Parameter Scale (0 = Prior Lower Bound, 1 = Prior Upper Bound)", fontsize=9.5)
    ax.set_title("Prior-to-Posterior Uncertainty Shrinkage & Parameter Identifiability",
                 fontsize=11.5, fontweight="bold")
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.14), ncol=2, frameon=True, fontsize=8.2)
    ax.grid(axis="x", ls=":", alpha=0.5)

    fig.tight_layout()
    save_both(fig, "abc_shrinkage_summary", out_dir, DPI)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="results_experiments/abc", help="Directory containing ABC output files")
    ap.add_argument("--out", default=None, help="Output folder for PNG figures (defaults to --dir/figs)")
    ap.add_argument("--obs", default="data/observed_2025_lis_by_specimen_month.csv", help="Observed LIS CSV path")
    a = ap.parse_args()

    abc_dir = Path(a.dir)
    out_dir = Path(a.out) if a.out else abc_dir / "figs"
    out_dir.mkdir(parents=True, exist_ok=True)
    obs_csv = Path(a.obs)

    all_csv = abc_dir / "abc_all_draws.csv"
    post_csv = abc_dir / "abc_posterior.csv"
    priors_json = abc_dir / "abc_priors.json"
    best_json = abc_dir / "abc_best_fit_by_type.json"

    if not all_csv.exists() or not post_csv.exists() or not priors_json.exists():
        sys.exit(f"Missing ABC results in {abc_dir}. Run run_abc_calibration.py first.")

    df_all = pd.read_csv(all_csv)
    df_post = pd.read_csv(post_csv)
    priors = json.loads(priors_json.read_text(encoding="utf-8"))

    plot_prior_vs_posterior(df_all, df_post, priors, out_dir)
    plot_joint_pairs(df_all, df_post, priors, out_dir)
    plot_epsilon_convergence(df_all, df_post, out_dir)
    plot_posterior_predictive_fit(abc_dir, df_post, best_json, out_dir, obs_csv)
    plot_posterior_predictive_intervals(abc_dir, df_post, best_json, out_dir, obs_csv)
    plot_shrinkage_summary(df_post, priors, out_dir)
    print(f"\nAll ABC calibration figures (labelled & unlabelled) saved to: {out_dir.resolve()}")


if __name__ == "__main__":
    main()