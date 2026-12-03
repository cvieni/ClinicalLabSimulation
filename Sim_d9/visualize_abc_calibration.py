#!/usr/bin/env python3
"""Generate publication-ready figures for Approximate Bayesian Computation (ABC) calibration.

Produces:
  1. abc_prior_vs_posterior.png      - Prior vs. accepted posterior marginal distributions + 95% CrI
  2. abc_joint_posterior_pairs.png   - Pairwise joint posterior corner plot colored by ABC distance
  3. abc_epsilon_convergence.png     - Distance (epsilon) vs. acceptance quantile diagnostic
  4. abc_posterior_predictive_fit.png - Observed LIS vs. Calibrated Simulated TAT50 & TAT95 by specimen type

Usage:
  python visualize_abc_calibration.py --dir results_experiments/abc --obs observed_lis_month.csv
"""
import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde


def plot_prior_vs_posterior(df_all: pd.DataFrame, df_post: pd.DataFrame, priors: list[dict], out_dir: Path):
    """Panel of marginal prior vs. accepted posterior distributions with 95% credible intervals."""
    k = len(priors)
    ncols = min(3, k)
    nrows = int(np.ceil(k / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.6 * ncols, 3.6 * nrows), dpi=300)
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
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)

    for j in range(k, len(axes)):
        axes[j].set_visible(False)

    fig.suptitle("Approximate Bayesian Computation: Prior vs. Posterior Parameter Distributions",
                 fontsize=12, fontweight="bold", y=1.01)
    fig.tight_layout()
    out_path = out_dir / "abc_prior_vs_posterior.png"
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    print(f"--> Saved: {out_path}")


def plot_joint_pairs(df_all: pd.DataFrame, df_post: pd.DataFrame, priors: list[dict], out_dir: Path):
    """Pairwise scatter/corner plot of accepted posterior draws colored by ABC distance."""
    names = [pr["name"] for pr in priors]
    k = len(names)
    if k < 2:
        return

    fig, axes = plt.subplots(k, k, figsize=(2.8 * k + 1.2, 2.8 * k + 0.8), dpi=300)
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
            for sp in ("top", "right"):
                ax.spines[sp].set_visible(False)

    if sc_handle is not None:
        cbar_ax = fig.add_axes([0.92, 0.25, 0.02, 0.5])
        fig.colorbar(sc_handle, cax=cbar_ax, label="ABC Distance (% MAE)")

    fig.suptitle("Joint Posterior Correlations Among Calibrated Parameters", fontsize=12, fontweight="bold", y=1.01)
    fig.tight_layout(rect=[0, 0, 0.90, 1.0])
    out_path = out_dir / "abc_joint_posterior_pairs.png"
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    print(f"--> Saved: {out_path}")


def plot_epsilon_convergence(df_all: pd.DataFrame, df_post: pd.DataFrame, out_dir: Path):
    """Plot sorted ABC distances and acceptance cutoff epsilon."""
    d_sorted = np.sort(df_all["distance"].to_numpy(dtype=float))
    quantiles = (np.arange(1, len(d_sorted) + 1) / len(d_sorted)) * 100.0
    eps = float(df_post["distance"].max())
    acc_pct = 100.0 * len(df_post) / len(df_all)

    fig, ax = plt.subplots(figsize=(7.5, 4.2), dpi=300)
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
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)

    fig.tight_layout()
    out_path = out_dir / "abc_epsilon_convergence.png"
    fig.savefig(out_path)
    plt.close(fig)
    print(f"--> Saved: {out_path}")


def plot_posterior_predictive_fit(best_fit_json: Path, out_dir: Path):
    """Compare Observed LIS vs. Calibrated Simulated TAT50 and TAT95 across specimen types."""
    if not best_fit_json.exists():
        return
    data = json.loads(best_fit_json.read_text(encoding="utf-8"))
    by_type = data.get("by_type", {})
    if not by_type:
        return

    types = sorted(by_type.keys())
    obs_50 = [by_type[t]["obs_p50"] for t in types]
    sim_50 = [by_type[t]["sim_p50"] for t in types]
    obs_95 = [by_type[t]["obs_p95"] for t in types]
    sim_95 = [by_type[t]["sim_p95"] for t in types]

    x = np.arange(len(types))
    w = 0.36

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(max(8.5, 0.75 * len(types) + 3), 7.5), dpi=300, sharex=True)

    # Panel A: TAT50
    ax1.bar(x - w / 2, obs_50, width=w, color="#4a4a4a", label="Observed LIS")
    ax1.bar(x + w / 2, sim_50, width=w, color="#1f77b4", label="ABC-Calibrated Simulation")
    ax1.set_ylabel("Median TAT (Hours)", fontsize=10)
    ax1.set_title("Posterior Predictive Check: Observed LIS vs. ABC-Calibrated Turnaround Times",
                  fontsize=11.5, fontweight="bold")
    ax1.legend(loc="upper left", frameon=True, fontsize=9)
    ax1.grid(axis="y", ls=":", alpha=0.5)

    # Panel B: TAT95
    ax2.bar(x - w / 2, obs_95, width=w, color="#4a4a4a", label="Observed LIS")
    ax2.bar(x + w / 2, sim_95, width=w, color="#ff7f0e", label="ABC-Calibrated Simulation")
    ax2.set_ylabel("95th Percentile TAT (Hours)", fontsize=10)
    ax2.set_xticks(x)
    ax2.set_xticklabels(types, rotation=35, ha="right", fontsize=9)
    ax2.legend(loc="upper left", frameon=True, fontsize=9)
    ax2.grid(axis="y", ls=":", alpha=0.5)

    for ax in (ax1, ax2):
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)

    fig.tight_layout()
    out_path = out_dir / "abc_posterior_predictive_fit.png"
    fig.savefig(out_path)
    plt.close(fig)
    print(f"--> Saved: {out_path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="results_experiments/abc", help="Directory containing ABC output files")
    ap.add_argument("--out", default=None, help="Output folder for PNG figures (defaults to --dir/figs)")
    a = ap.parse_args()

    abc_dir = Path(a.dir)
    out_dir = Path(a.out) if a.out else abc_dir / "figs"
    out_dir.mkdir(parents=True, exist_ok=True)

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
    plot_posterior_predictive_fit(best_json, out_dir)
    print(f"\nAll ABC calibration figures saved to: {out_dir.resolve()}")


if __name__ == "__main__":
    main()