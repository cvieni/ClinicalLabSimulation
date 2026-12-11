#!/usr/bin/env python3
"""Rejection Approximate Bayesian Computation (ABC) calibration for top influential parameters.

Workflow:
  1. Resolves top-k influential parameters from:
       a) --only (explicit list),
       b) sensitivity_out/sensitivity_ranking.csv (if analyze_sensitivity.py was run),
       c) completed <param>__lo|hi folders in results_experiments/sens/, or
       d) Tier-1 entries in sensitivity_params.py.
  2. Builds uniform priors from their [lo, hi] bounds in sensitivity_params.py.
  3. Samples N candidate parameter sets via scrambled Sobol sequences (scipy.stats.qmc.Sobol).
  4. Runs parallel, resumable SimPy replications with common random numbers.
  5. Computes normalized MAE distance against observed LIS TAT50 & TAT95 (default: data/observed_2025_lis.csv).
  6. Retains the top quantile (e.g., 10%) as the approximate posterior P(theta | y_obs) and
     exports posterior summaries + calibrated parameter overrides.

Usage:
  python run_abc_calibration.py --n 256 --reps 2 --workers 8
  python run_abc_calibration.py --obs data/observed_2025_lis.csv --only plate_read_hours_weekday,final_read_delay_ast_hours
"""
import argparse
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import qmc

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import params_config.params_d3 as p
from sensitivity_params import PARAMS
from params_config.specimen_config_d3 import SPECIMEN_TYPES

EXCLUDE_DEFAULT = {"Wound_Genital", "Tissue_FNA", "Tissue_genital"}
# Structural / Model-B-only toggles excluded from continuous Model-A calibration unless explicitly passed via --only
MODEL_B_ONLY = {"scheduled_reads_enabled", "incubation_1_time_avg"}


def _is_numeric_bound(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_observed_lis(obs_path: Path) -> pd.DataFrame:
    """Load observed LIS summary (by specimen_type) and standardize columns to Type, P50, P95."""
    if not obs_path.exists():
        sys.exit(f"Observed LIS file not found: {obs_path}")
    df = pd.read_csv(obs_path)
    col_map = {c.lower(): c for c in df.columns}

    type_col = next((col_map[k] for k in ("type", "specimen_type", "specimen") if k in col_map), None)
    p50_col = next((col_map[k] for k in ("p50", "obs_p50", "tat50", "tat_p50", "median") if k in col_map), None)
    p95_col = next((col_map[k] for k in ("p95", "obs_p95", "tat95", "tat_p95") if k in col_map), None)

    if not (type_col and p50_col and p95_col):
        sys.exit(f"{obs_path} must contain specimen_type, obs_p50, and obs_p95 columns; found {list(df.columns)}")

    out = df[[type_col, p50_col, p95_col]].copy()
    out.columns = ["Type", "P50", "P95"]
    out["P50"] = pd.to_numeric(out["P50"], errors="coerce")
    out["P95"] = pd.to_numeric(out["P95"], errors="coerce")
    out = out.dropna(subset=["Type", "P50", "P95"])

    # Collapse multi-month rows (e.g., observed_2025_lis_by_specimen_month.csv) into annual mean per Type
    if out["Type"].duplicated().any():
        out = out.groupby("Type", as_index=False)[["P50", "P95"]].mean()
    return out


def build_prior_specs(ranking_csv: Path, sens_dir: Path, only: set[str] | None, top_k: int, exclude: set[str] | None = None):
    """Build uniform prior definitions from sensitivity_params and SPECIMEN_TYPES."""
    meta = {e["name"]: e for e in PARAMS}
    exclude = exclude or set()

    if only:
        candidates = list(only)
    elif ranking_csv.exists():
        rk = pd.read_csv(ranking_csv)
        rk = rk[(~rk["no_effect"]) & (~rk["param"].isin(MODEL_B_ONLY))]
        candidates = rk["param"].tolist()
    elif sens_dir.exists():
        tested = sorted({f.name.rsplit("__", 1)[0] for f in sens_dir.glob("*__*") if f.is_dir()})
        tier_order = {e["name"]: e.get("tier", 2) for e in PARAMS}
        candidates = sorted(
            [n for n in tested if n in meta and n not in MODEL_B_ONLY],
            key=lambda n: (tier_order.get(n, 2), n),
        )
    else:
        candidates = [e["name"] for e in PARAMS if e.get("tier", 2) == 1 and e["name"] not in MODEL_B_ONLY]

    # Expand shorthand "positivity_rate_all" into individual specimen positivity parameters
    expanded_candidates = []
    for name in candidates:
        if name == "positivity_rate_all":
            for spec_type, cfg in SPECIMEN_TYPES.items():
                if spec_type not in exclude and "positivity_rate" in cfg:
                    expanded_candidates.append(f"positivity_rate.{spec_type}")
        else:
            expanded_candidates.append(name)

    priors = []
    for name in expanded_candidates:
        if len(priors) >= top_k and not only:
            break

        # Case 0: Per-specimen positivity rate (e.g., "positivity_rate.Bone_Cx")
        if name.startswith("positivity_rate."):
            spec_type = name.split(".", 1)[1]
            if spec_type in SPECIMEN_TYPES and "positivity_rate" in SPECIMEN_TYPES[spec_type]:
                base = float(SPECIMEN_TYPES[spec_type]["positivity_rate"])
                lo = max(0.001, round(base * 0.5, 4))
                hi = min(0.999, round(base * 1.5, 4))
                if hi > lo:
                    priors.append({
                        "name": name,
                        "spec_type": spec_type,
                        "lo": lo,
                        "hi": hi,
                        "is_int": False,
                        "kind": "specimen_positivity",
                    })
            continue

        if name not in meta or not hasattr(p, name):
            continue
        entry = meta[name]
        base = getattr(p, name)

        # Case 1: Scalar numeric parameter (with rel or lo/hi)
        if _is_numeric_bound(base):
            is_int = isinstance(base, int)
            if "rel" in entry:
                f = float(entry["rel"])
                lo, hi = base * (1.0 - f), base * (1.0 + f)
                if entry.get("prob"):
                    lo, hi = max(0.0, lo), min(1.0, hi)
            elif _is_numeric_bound(entry.get("lo")) and _is_numeric_bound(entry.get("hi")):
                lo, hi = float(entry["lo"]), float(entry["hi"])
            else:
                continue
            if hi > lo:
                priors.append({"name": name, "lo": lo, "hi": hi, "is_int": is_int, "kind": "scalar"})

        # Case 2: Tuple of hours shifted uniformly (e.g., plate_read_hours_weekday, final_read_delay_ast_hours)
        elif isinstance(base, (tuple, list)) and len(base) > 0 and all(_is_numeric_bound(x) for x in base):
            lo_t, hi_t = entry.get("lo"), entry.get("hi")
            if (isinstance(lo_t, (tuple, list)) and isinstance(hi_t, (tuple, list))
                    and len(lo_t) == len(base) == len(hi_t)):
                shifts_lo = [float(a) - float(b) for a, b in zip(lo_t, base)]
                shifts_hi = [float(a) - float(b) for a, b in zip(hi_t, base)]
                if np.allclose(shifts_lo, shifts_lo[0]) and np.allclose(shifts_hi, shifts_hi[0]):
                    priors.append({
                        "name": name,
                        "lo": float(shifts_lo[0]),
                        "hi": float(shifts_hi[0]),
                        "is_int": False,
                        "kind": "tuple_shift",
                        "base": list(base),
                    })
    return priors


def sample_sobol_priors(priors, n_samples: int, seed: int):
    """Generate n_samples Sobol points mapped onto the prior bounds."""
    d = len(priors)
    u = qmc.Sobol(d=d, scramble=True, seed=seed).random(n_samples)
    samples = []
    for idx, row in enumerate(u):
        raw_theta = {}
        overrides = {}
        for j, pr in enumerate(priors):
            val = pr["lo"] + float(row[j]) * (pr["hi"] - pr["lo"])
            val = int(round(val)) if pr["is_int"] else round(val, 4)
            raw_theta[pr["name"]] = val
            if pr["kind"] == "scalar":
                overrides[pr["name"]] = val
            elif pr["kind"] == "tuple_shift":
                overrides[pr["name"]] = [round(b + val, 3) for b in pr["base"]]
            elif pr["kind"] == "specimen_positivity":
                overrides[f"SPECIMEN_TYPES.{pr['spec_type']}.positivity_rate"] = val
        samples.append({"sample_id": idx, "theta": raw_theta, "overrides": overrides})
    return samples


def _worker(task):
    """Run one SimPy replication and extract per-specimen-type P50 and P95 TAT."""
    root = task["root"]
    if root not in sys.path:
        sys.path.insert(0, root)
    t0 = time.time()
    try:
        from modules.simulation_d4 import run_simulation
        from modules.run_metrics import compute_tat_metrics

        df_pivot, *_ = run_simulation(
            sim_days=task["sim_days"],
            seed=task["seed"],
            initial_conditions_json=task["ic"],
            parameter_overrides=task["overrides"],
            set_progress=None,
            save_plots=False,
            export_diagnostics=False,
            log_filename=os.path.join(tempfile.gettempdir(), f"abc_{os.getpid()}.log"),
        )
        _, tat_summary, _ = compute_tat_metrics(df_pivot)
        return {
            "sample_id": task["sample_id"],
            "rep": task["rep"],
            "seed": task["seed"],
            "ok": True,
            "summary": tat_summary,
            "sec": round(time.time() - t0, 2),
        }
    except Exception as e:
        return {
            "sample_id": task["sample_id"],
            "rep": task["rep"],
            "seed": task["seed"],
            "ok": False,
            "error": f"{type(e).__name__}: {e}",
        }


def compute_abc_distance(rep_summaries: list[dict], obs_df: pd.DataFrame, min_n: int, exclude: set[str]):
    """Compute normalized MAE across specimen types for P50 and P95 TAT."""
    obs = obs_df.drop_duplicates("Type").set_index("Type")
    p50_errs, p95_errs, type_details = [], [], {}

    for spec_type, row in obs.iterrows():
        if spec_type in exclude:
            continue
        k = str(spec_type).strip().replace(" ", "_")
        n_vals = [s.get(f"n_tat_{k}", 0) for s in rep_summaries]
        if not n_vals or np.mean(n_vals) < min_n:
            continue

        sim_p50_list = [s[f"tat_p50_{k}"] for s in rep_summaries if f"tat_p50_{k}" in s]
        sim_p95_list = [s[f"tat_p95_{k}"] for s in rep_summaries if f"tat_p95_{k}" in s]
        if not sim_p50_list or not sim_p95_list:
            continue

        sim_p50 = float(np.mean(sim_p50_list))
        sim_p95 = float(np.mean(sim_p95_list))
        obs_p50 = float(row["P50"])
        obs_p95 = float(row["P95"])

        err_50 = abs(sim_p50 - obs_p50) / max(obs_p50, 1e-6)
        err_95 = abs(sim_p95 - obs_p95) / max(obs_p95, 1e-6)
        p50_errs.append(err_50)
        p95_errs.append(err_95)
        type_details[spec_type] = {
            "sim_p50": round(sim_p50, 2),
            "obs_p50": round(obs_p50, 2),
            "sim_p95": round(sim_p95, 2),
            "obs_p95": round(obs_p95, 2),
        }

    if not p50_errs:
        return float("inf"), float("inf"), float("inf"), {}

    mae_p50_pct = float(np.mean(p50_errs) * 100.0)
    mae_p95_pct = float(np.mean(p95_errs) * 100.0)
    combined_dist = 0.5 * (mae_p50_pct + mae_p95_pct)
    return combined_dist, mae_p50_pct, mae_p95_pct, type_details


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--obs", default="data/observed_2025_lis_by_specimen_month.csv",
                    help="Observed LIS summary CSV (default: data/observed_2025_lis.csv)")
    ap.add_argument("--ranking", default="sensitivity_out/sensitivity_ranking.csv",
                    help="Sensitivity ranking CSV from analyze_sensitivity.py")
    ap.add_argument("--sens-dir", default="results_experiments/sens",
                    help="Fallback directory of completed sensitivity runs")
    ap.add_argument("--only", default=None, help="Comma-separated parameter names to calibrate")
    ap.add_argument("--top-k", type=int, default=5, help="Number of top sensitivity parameters to calibrate")
    ap.add_argument("--n", type=int, default=256, help="Number of Sobol prior draws (power of 2 recommended)")
    ap.add_argument("--reps", type=int, default=2, help="Common-random-number replications per prior draw")
    ap.add_argument("--accept-frac", type=float, default=0.10, help="Posterior acceptance quantile (e.g., 0.10 = top 10%%)")
    ap.add_argument("--sim-days", type=float, default=60.0)
    ap.add_argument("--base-seed", type=int, default=42)
    ap.add_argument("--sobol-seed", type=int, default=123)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--initial-conditions", default=None)
    ap.add_argument("--min-n", type=int, default=30, help="Minimum mean completions per specimen type")
    ap.add_argument("--exclude", nargs="*", default=list(EXCLUDE_DEFAULT))
    ap.add_argument("--out-dir", default="results_experiments/abc")
    ap.add_argument("--log_filename", default=None)
    
    a = ap.parse_args()

    obs_path = Path(a.obs)
    obs_df = load_observed_lis(obs_path)
    print(f"Loaded {len(obs_df)} specimen types from {obs_path}")

    only = {x.strip() for x in a.only.split(",")} if a.only else None
    priors = build_prior_specs(Path(a.ranking), Path(a.sens_dir), only, a.top_k, set(a.exclude))
    if not priors:
        sys.exit("No valid prior parameters resolved. Check --ranking, --sens-dir, or --only.")

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "abc_priors.json").write_text(json.dumps(priors, indent=2), encoding="utf-8")

    print("\nCalibrating parameters (Uniform Priors):")
    for pr in priors:
        print(f"  - {pr['name']:<38s} [{pr['lo']}, {pr['hi']}] ({pr['kind']})")

    samples = sample_sobol_priors(priors, a.n, a.sobol_seed)

    # Load existing cached runs for resumability
    cache_path = out_dir / "abc_runs.jsonl"
    cache = {}
    if cache_path.exists():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            cache[(rec["sample_id"], rec["rep"])] = rec["summary"]

    tasks = []
    for s in samples:
        for r in range(a.reps):
            if (s["sample_id"], r) not in cache:
                tasks.append({
                    "sample_id": s["sample_id"],
                    "rep": r,
                    "seed": a.base_seed + r,
                    "sim_days": a.sim_days,
                    "ic": a.initial_conditions,
                    "overrides": s["overrides"],
                    "root": str(ROOT),
                })

    workers = a.workers or max(1, (os.cpu_count() or 2) - 1)
    if tasks:
        print(f"\nRunning {len(tasks)} uncached simulation runs across {workers} workers...")
        t0, done, fails = time.time(), 0, []
        with open(cache_path, "a", encoding="utf-8") as fh:
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_worker, t) for t in tasks]
                for fut in as_completed(futs):
                    res = fut.result()
                    if not res["ok"]:
                        fails.append(res)
                        continue
                    fh.write(json.dumps(res) + "\n")
                    fh.flush()
                    cache[(res["sample_id"], res["rep"])] = res["summary"]
                    done += 1
                    if done % max(1, len(tasks) // 20) == 0 or done == len(tasks):
                        el = time.time() - t0
                        eta = (el / done) * (len(tasks) - done)
                        print(f"  [{done}/{len(tasks)}] {el / 60:.1f} min elapsed | ETA {eta / 60:.1f} min", flush=True)
        if fails:
            print(f"WARNING: {len(fails)} runs failed; first error: {fails[0]['error']}")
    else:
        print("\nAll Sobol draws already cached in abc_runs.jsonl; evaluating posterior...")

    rows = []
    all_details = {}
    for s in samples:
        sid = s["sample_id"]
        reps_s = [cache[(sid, r)] for r in range(a.reps) if (sid, r) in cache]
        if len(reps_s) < a.reps:
            continue
        dist, mae50, mae95, details = compute_abc_distance(reps_s, obs_df, a.min_n, set(a.exclude))
        rows.append({
            "sample_id": sid,
            **s["theta"],
            "distance": dist,
            "mae_p50_pct": mae50,
            "mae_p95_pct": mae95,
        })
        all_details[sid] = {"theta": s["theta"], "overrides": s["overrides"], "distance": dist, "by_type": details}

    df_all = pd.DataFrame(rows).sort_values("distance").reset_index(drop=True)
    if df_all.empty:
        sys.exit("No completed parameter draws available to score.")

    n_accept = max(5, int(np.ceil(len(df_all) * a.accept_frac)))
    epsilon = float(df_all.iloc[n_accept - 1]["distance"])
    df_all["accepted"] = df_all["distance"] <= epsilon
    df_post = df_all[df_all["accepted"]].copy()

    df_all.to_csv(out_dir / "abc_all_draws.csv", index=False, float_format="%.4f")
    df_post.to_csv(out_dir / "abc_posterior.csv", index=False, float_format="%.4f")

    best_id = int(df_post.iloc[0]["sample_id"])
    summary_rows = []
    calibrated_overrides = {}
    for pr in priors:
        nm = pr["name"]
        vals = df_post[nm].to_numpy(dtype=float)
        med = float(np.median(vals))
        q025, q975 = float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))
        best_val = df_post.iloc[0][nm]
        if pr["is_int"]:
            med_out = int(round(med))
            best_out = int(round(best_val))
        else:
            med_out = round(med, 4)
            best_out = round(float(best_val), 4)

        summary_rows.append({
            "parameter": nm,
            "prior_lo": pr["lo"],
            "prior_hi": pr["hi"],
            "posterior_median": med_out,
            "ci_2_5": round(q025, 4),
            "ci_97_5": round(q975, 4),
            "min_distance_draw": best_out,
        })
        if pr["kind"] == "scalar":
            calibrated_overrides[nm] = med_out
        elif pr["kind"] == "tuple_shift":
            calibrated_overrides[nm] = [round(b + med_out, 3) for b in pr["base"]]
        elif pr["kind"] == "specimen_positivity":
            calibrated_overrides[f"SPECIMEN_TYPES.{pr['spec_type']}.positivity_rate"] = med_out

    df_summary = pd.DataFrame(summary_rows)
    df_summary.to_csv(out_dir / "abc_posterior_summary.csv", index=False)
    (out_dir / "abc_calibrated_overrides.json").write_text(json.dumps(calibrated_overrides, indent=2), encoding="utf-8")
    (out_dir / "abc_best_fit_by_type.json").write_text(json.dumps(all_details[best_id], indent=2), encoding="utf-8")

    print(f"\nABC Calibration Complete (N={len(df_all)}, Accepted={len(df_post)}, epsilon={epsilon:.2f}%):")
    print(df_summary.to_string(index=False))
    print(f"\nSaved posterior tables and overrides to: {out_dir.resolve()}")
    print(f"Next: python visualize_abc_calibration.py --dir {out_dir}")


if __name__ == "__main__":
    main()