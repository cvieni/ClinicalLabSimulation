#!/usr/bin/env python3
"""Visualize ML surrogate accuracy, holdout parity, feature importances, response surfaces, regimes, Pareto frontier, and per-media vulnerability.
Saves both <stem>_labelled.png and <stem>_unlabelled.png for every figure.
"""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from modules.ml_pipeline import (
    NO_RESPONSE,
    Runner,
    baselines,
    build_dataset,
    candidate_responses,
    clean_point,
    feasible_mask,
    load_model,
    predict,
    sobol_points,
    staffing_cost,
)

DPI = 300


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


def plot_model_accuracy(cv_df: pd.DataFrame, hold_df: pd.DataFrame, out_dir: Path):
    m = cv_df.merge(hold_df, on="target", how="left").dropna(subset=["cv_r2"])
    m = m.sort_values("cv_r2", ascending=True)

    y = np.arange(len(m))
    h = 0.36
    fig, ax = plt.subplots(figsize=(8.5, max(4.5, 0.38 * len(m))), dpi=DPI)
    ax.barh(y - h / 2, m["cv_r2"], height=h, color="#1f77b4", label="5-Fold CV R²")
    ax.barh(y + h / 2, m["holdout_r2"], height=h, color="#ff7f0e", label="Unseen Holdout R² (n=32)")
    ax.axvline(0.5, color="#d62728", ls="--", lw=1.2, label="Reliability Threshold (R² = 0.50)")

    ax.set_yticks(y)
    ax.set_yticklabels(m["target"], fontsize=8.5)
    ax.set_xlabel("Coefficient of Determination (R²)", fontsize=10)
    ax.set_title("Surrogate Model Accuracy: Cross-Validation vs. Holdout Set", fontsize=11.5, fontweight="bold")
    ax.set_xlim(min(-0.1, float(m[["cv_r2", "holdout_r2"]].min().min()) - 0.05), 1.05)
    ax.legend(loc="lower right", frameon=True, fontsize=8.5)
    ax.grid(axis="x", ls=":", alpha=0.5)

    fig.tight_layout()
    save_both(fig, "ml_model_accuracy", out_dir, DPI)


def plot_holdout_parity(ml_dir: Path, bundle: dict, out_dir: Path):
    meta = json.loads((ml_dir / "doe.json").read_text())
    runner = Runner(ml_dir, mock=False, sim_days=60, base_seed=1000, workers=1, ic=None, root=str(ROOT))
    base = baselines(runner, meta["reps"])
    pts = sobol_points(32, meta["media"], seed=777)
    df = build_dataset(runner, pts, meta["reps"], base)
    if df.empty:
        print("Skipping holdout parity plot (no cached holdout runs found).")
        return

    mu, sd, _ = predict(bundle, df)
    T = bundle["targets"]
    rel_targets = [r["target"] for r in bundle["cv"] if r["reliable"]][:6]
    if not rel_targets:
        rel_targets = T[:6]

    ncols = min(3, len(rel_targets))
    nrows = int(np.ceil(len(rel_targets) / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.4 * ncols, 3.8 * nrows), dpi=DPI)
    axes = np.atleast_1d(axes).ravel()

    for ax, tgt in zip(axes, rel_targets):
        j = T.index(tgt)
        y_true = df[tgt].to_numpy(dtype=float)
        y_pred = mu[:, j]
        y_err = sd[:, j]

        ax.errorbar(y_true, y_pred, yerr=y_err, fmt="o", markersize=4.5, color="#1f77b4",
                    ecolor="#9ecae1", elinewidth=1.0, alpha=0.85)
        lo = min(y_true.min(), y_pred.min())
        hi = max(y_true.max(), y_pred.max())
        pad = 0.05 * (hi - lo + 1e-6)
        ax.plot([lo - pad, hi + pad], [lo - pad, hi + pad], "k--", lw=1.2, label="1:1 Parity")

        ss = ((y_true - y_true.mean()) ** 2).sum()
        r2 = 1.0 - ((y_true - y_pred) ** 2).sum() / ss if ss > 1e-12 else np.nan
        ax.set_title(f"{tgt} (R² = {r2:.3f})", fontsize=9.5, fontweight="bold")
        ax.set_xlabel("Simulated DES Outcome", fontsize=8.5)
        ax.set_ylabel("Surrogate Prediction (±1 SD)", fontsize=8.5)
        ax.grid(True, ls=":", alpha=0.4)

    for k in range(len(rel_targets), len(axes)):
        axes[k].set_visible(False)

    fig.suptitle("Holdout Parity Check: Discrete-Event Simulation vs. Random Forest Surrogate",
                 fontsize=12, fontweight="bold", y=1.01)
    fig.tight_layout()
    save_both(fig, "ml_holdout_parity", out_dir, DPI)


def plot_feature_importance(bundle: dict, out_dir: Path):
    rf = bundle["model"]
    feats = bundle["features"]
    importances = rf.feature_importances_
    order = np.argsort(importances)[-15:]

    fig, ax = plt.subplots(figsize=(8.0, 5.2), dpi=DPI)
    ax.barh(np.array(feats)[order], importances[order], color="#2ca02c", alpha=0.85)
    ax.set_xlabel("Mean Decrease in Impurity (Normalized Importance)", fontsize=9.5)
    ax.set_title("Top 15 Most Influential Shortage & Response Features Across All KPIs",
                 fontsize=11, fontweight="bold")
    ax.grid(axis="x", ls=":", alpha=0.5)

    fig.tight_layout()
    save_both(fig, "ml_feature_importance", out_dir, DPI)


def plot_response_surface(bundle: dict, out_dir: Path):
    sevs = np.linspace(0.3, 1.0, 30)
    durs = np.linspace(3, 21, 30)
    S, D = np.meshgrid(sevs, durs)

    rows_no_resp, rows_mitigated = [], []
    mitigated_resp = dict(NO_RESPONSE)
    mitigated_resp.update({
        "exp_on": 1, "exp_lead_days": 1.0, "exp_trigger_days": 4.0, "exp_qty_days": 7.0,
        "res_days": 3.0, "res_trigger_days": 4.0, "spare_on": 1, "spare_trigger_days": 3.0,
    })

    for s_val, d_val in zip(S.ravel(), D.ravel()):
        base_sc = {"media": "Blood_Agar", "start_day": 20, "duration_days": int(round(d_val)),
                   "severity": float(s_val), "volume": 1.1}
        rows_no_resp.append(clean_point({**base_sc, **NO_RESPONSE}))
        rows_mitigated.append(clean_point({**base_sc, **mitigated_resp}))

    mu_no, _, _ = predict(bundle, pd.DataFrame(rows_no_resp))
    mu_mit, _, _ = predict(bundle, pd.DataFrame(rows_mitigated))
    T = bundle["targets"]
    idx = T.index("n_stockout_delayed")

    Z_no = mu_no[:, idx].reshape(S.shape)
    Z_mit = mu_mit[:, idx].reshape(S.shape)
    vmin, vmax = min(Z_no.min(), Z_mit.min()), max(Z_no.max(), Z_mit.max())

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6), dpi=DPI, sharey=True)
    for ax, Z, title in [(ax1, Z_no, "No Response (Blood Agar Cut, 1.1x Vol)"),
                         (ax2, Z_mit, "With Expedite + Reserve + Spare Response")]:
        cf = ax.contourf(S * 100, D, Z, levels=16, cmap="YlOrRd", vmin=vmin, vmax=vmax)
        ax.set_xlabel("Shortage Severity (% Supply Cut)", fontsize=9.5)
        ax.set_title(title, fontsize=10, fontweight="bold")
        ax.grid(True, ls=":", alpha=0.3)

    ax1.set_ylabel("Disruption Duration (Days)", fontsize=9.5)
    fig.suptitle("Surrogate Shortage Response Surface: Impact vs. Mitigation", fontsize=12, fontweight="bold", y=0.97)
    fig.subplots_adjust(right=0.88, top=0.84, wspace=0.08)
    cbar_ax = fig.add_axes([0.90, 0.15, 0.02, 0.68])
    fig.colorbar(cf, cax=cbar_ax, label="Predicted Stockout-Delayed Specimens (60-day run)")

    save_both(fig, "ml_response_surface", out_dir, DPI)


def plot_disruption_regimes(ml_dir: Path, bundle: dict, out_dir: Path):
    """Scatter of 256 Sobol simulations in KPI space colored by media, shaped by volume, sized by staffing."""
    df = pd.read_csv(ml_dir / "training_table.csv")
    rel = {r["target"]: r["reliable"] for r in bundle["cv"]}
    d95_cols = [c for c in df.columns if c.startswith("d95__") and rel.get(c, True)]
    df["worst_d95_pct"] = df[d95_cols].max(axis=1)
    staff_cols = [c for c in df.columns if c.startswith("staff_") and c != "staff_total"]
    df["staff_added"] = df[staff_cols].sum(axis=1)

    fig, ax = plt.subplots(figsize=(8.8, 5.4), dpi=DPI)
    media_list = sorted(df["media"].unique())
    cmap = plt.get_cmap("tab10")
    markers = {1.0: "o", 1.1: "s", 1.2: "^"}

    for idx, med in enumerate(media_list):
        sub_m = df[df["media"] == med]
        for vol, mk in markers.items():
            sub = sub_m[np.isclose(sub_m["volume"], vol)]
            if sub.empty:
                continue
            ax.scatter(
                sub["n_stockout_delayed"],
                sub["worst_d95_pct"],
                c=[cmap(idx)],
                marker=mk,
                s=35 + 18 * sub["staff_added"],
                alpha=0.80,
                edgecolors="black",
                linewidths=0.4,
            )

    ax.axhline(10.0, color="#d62728", ls="--", lw=1.3)
    media_handles = [plt.Line2D([0], [0], marker="o", color="w", markerfacecolor=cmap(i),
                                markersize=7, label=m) for i, m in enumerate(media_list)]
    vol_handles = [plt.Line2D([0], [0], marker=mk, color="w", markerfacecolor="#555555",
                              markersize=7, label=f"Volume {v:g}x") for v, mk in markers.items()]
    leg1 = ax.legend(handles=media_handles, title="Disrupted Media", loc="upper left", fontsize=7.8, frameon=True)
    ax.add_artist(leg1)
    ax.legend(handles=vol_handles + [plt.Line2D([0], [0], color="#d62728", ls="--", label="SLA (+10% TAT)")],
              title="Volume & SLA (size = +staff)", loc="lower right", fontsize=7.8, frameon=True)

    ax.set_xlabel("Stockout-Delayed Specimens (60-Day Run)", fontsize=10)
    ax.set_ylabel("Worst-Group ΔTAT95 vs. Baseline (%)", fontsize=10)
    ax.set_title("Simulated Disruption Design Space Across Media, Volume & Staffing", fontsize=11.5, fontweight="bold")
    ax.grid(True, ls=":", alpha=0.45)

    fig.tight_layout()
    save_both(fig, "ml_disruption_regimes", out_dir, DPI)


def plot_pareto_recommendations(bundle: dict, out_dir: Path):
    """Plot cost vs. predicted worst-group p95 TAT across 10,000 candidate mitigation plans."""
    sc = {"media": "Blood_Agar", "start_day": 20, "duration_days": 10, "severity": 0.8, "volume": 1.1}
    cands = [clean_point({**sc, **r}) for r in candidate_responses(10000, seed=0)]
    df = pd.DataFrame(cands)
    mu, sd, _ = predict(bundle, df)
    T = bundle["targets"]
    rel = {r["target"]: r["reliable"] for r in bundle["cv"]}
    groups = [t[5:] for t in T if t.startswith("d95__") and rel.get(t, False)]

    ns = SimpleNamespace(tol_pct=10.0, abort_cap=5.0, margin=1.0)
    ok = feasible_mask(mu, sd, T, ns, groups)
    cost = df.apply(staffing_cost, axis=1).values + np.maximum(mu[:, T.index("emergency_cost")], 0)
    worst_p95 = np.max([mu[:, T.index("d95__" + g)] for g in groups], axis=0)

    fig, ax = plt.subplots(figsize=(8.2, 5.0), dpi=DPI)
    ax.scatter(cost[~ok], worst_p95[~ok], s=10, color="#b0b8c4", alpha=0.35, label="Infeasible Candidates")
    ax.scatter(cost[ok], worst_p95[ok], s=18, color="#1f77b4", alpha=0.65, label="SLA-Feasible Plans")

    if ok.any():
        f_idx = np.where(ok)[0]
        order = f_idx[np.argsort(cost[f_idx])]
        pareto_x, pareto_y, best_y = [], [], float("inf")
        for i in order:
            if worst_p95[i] < best_y:
                best_y = worst_p95[i]
                pareto_x.append(cost[i])
                pareto_y.append(worst_p95[i])
        ax.step(pareto_x, pareto_y, where="post", color="#d62728", lw=2.0, label="Cost-TAT Pareto Frontier")
        ax.scatter([pareto_x[0]], [pareto_y[0]], color="#2ca02c", s=95, zorder=5, edgecolor="black",
                   label=f"Cheapest Feasible (${pareto_x[0]:,.0f}, +{pareto_y[0]:.1f}%)")

    ax.axhline(10.0, color="#d62728", ls="--", lw=1.1, alpha=0.7, label="SLA Ceiling (+10% TAT)")
    ax.set_xlabel("Total Mitigation Cost ($ Staffing + Expedite)", fontsize=10)
    ax.set_ylabel("Predicted Worst-Group ΔTAT95 (%)", fontsize=10)
    ax.set_title("Mitigation Trade-Off Surface: Blood Agar 80% Cut (10d, 1.1x Vol)", fontsize=11.5, fontweight="bold")
    ax.legend(loc="upper right", fontsize=8, frameon=True)
    ax.grid(True, ls=":", alpha=0.45)

    fig.tight_layout()
    save_both(fig, "ml_pareto_recommendations", out_dir, DPI)


def plot_media_vulnerability(bundle: dict, out_dir: Path):
    """Compare predicted stockout delays across all disrupted media (No Response vs. Mitigated)."""
    media_list = bundle["media"]
    T = bundle["targets"]

    mitigated_resp = dict(NO_RESPONSE)
    mitigated_resp.update({
        "exp_on": 1, "exp_lead_days": 1.0, "exp_trigger_days": 4.0, "exp_qty_days": 7.0,
        "res_days": 3.0, "res_trigger_days": 4.0, "spare_on": 1, "spare_trigger_days": 3.0,
    })

    no_rows = [clean_point({"media": m, "start_day": 20, "duration_days": 14, "severity": 0.85, "volume": 1.1, **NO_RESPONSE})
               for m in media_list]
    mit_rows = [clean_point({"media": m, "start_day": 20, "duration_days": 14, "severity": 0.85, "volume": 1.1, **mitigated_resp})
                for m in media_list]

    mu_no, sd_no, _ = predict(bundle, pd.DataFrame(no_rows))
    mu_mit, sd_mit, _ = predict(bundle, pd.DataFrame(mit_rows))

    so_idx = T.index("n_stockout_delayed")
    so_no, so_no_sd = mu_no[:, so_idx], sd_no[:, so_idx]
    so_mit, so_mit_sd = mu_mit[:, so_idx], sd_mit[:, so_idx]

    x = np.arange(len(media_list))
    w = 0.36
    fig, ax = plt.subplots(figsize=(8.6, 4.6), dpi=DPI)
    ax.bar(x - w / 2, so_no, width=w, yerr=so_no_sd, capsize=3, color="#d62728", alpha=0.85, label="No Response")
    ax.bar(x + w / 2, so_mit, width=w, yerr=so_mit_sd, capsize=3, color="#1f77b4", alpha=0.85,
           label="Expedite + Reserve + Spare")

    ax.set_xticks(x)
    ax.set_xticklabels(media_list, rotation=20, ha="right", fontsize=9)
    ax.set_ylabel("Predicted Stockout-Delayed Specimens (±1 SD)", fontsize=9.5)
    ax.set_title("Per-Media Supply Vulnerability (85% Cut, 14 Days, 1.1x Volume)", fontsize=11.5, fontweight="bold")
    ax.legend(loc="upper right", frameon=True, fontsize=8.5)
    ax.grid(axis="y", ls=":", alpha=0.45)

    fig.tight_layout()
    save_both(fig, "ml_media_vulnerability", out_dir, DPI)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", default="ml_out_v2", help="ML pipeline output directory")
    a = ap.parse_args()

    ml_dir = Path(a.dir)
    out_dir = ml_dir / "figs"
    out_dir.mkdir(parents=True, exist_ok=True)

    bundle = load_model(ml_dir)
    cv_df = pd.read_csv(ml_dir / "model_cv.csv")
    hold_df = pd.read_csv(ml_dir / "holdout_validation.csv")

    plot_model_accuracy(cv_df, hold_df, out_dir)
    plot_holdout_parity(ml_dir, bundle, out_dir)
    plot_feature_importance(bundle, out_dir)
    plot_response_surface(bundle, out_dir)
    plot_disruption_regimes(ml_dir, bundle, out_dir)
    plot_pareto_recommendations(bundle, out_dir)
    plot_media_vulnerability(bundle, out_dir)
    print(f"\nAll ML surrogate figures (labelled & unlabelled) saved to: {out_dir.resolve()}")


if __name__ == "__main__":
    main()