import simpy
import random
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
import copy
import os
import sys
import traceback
import warnings
from typing import Dict

# Centralized parameters file which has the adjustable variables
import params_config.params_d3 as p

# Dictionaries
from params_config.config_d2 import Instrument_resources
from params_config.media_config import MEDIA_CONFIG
from params_config.specimen_config_d2 import SPECIMEN_TYPES
from params_config.staffing_config import SHIFT_STAFFING_PROFILE
from params_config.staffing_config import SHIFT_STAFFING_PROFILE, STAFFING_COSTS_PROFILE
from params_config.biochem_config import BIOCHEM_COSTS, MALDI_COST_PER_RUN , AST_COST_PER_RUN


from modules.scenario_staffing import apply_staffing_changes
from modules.scenario_media import apply_media_scenario, media_lead_time_days
from modules.scenario_volume import apply_instrument_changes

# -------------------------------
# ----- Module import -----------
from modules.inventory import MediaInventory, inventory_manager_process
from modules.tracker import SpecimenTracker
from modules.accession_priority import PriorityAccessionStore
from modules.media_checks import validate_media_requirements
from params_config import event_name as EV
from modules.analytics import export_ai_training_dataset, extract_run_stochastic_metrics
from modules.shift_manager_d2 import shift_handoff_process, shift_manager_process, set_resource_capacity, get_current_shift_config
from modules.accession_d2 import plating_worker_process, accession_worker_process, save_accession_breakdown_png_plt
from modules.specimen_generator import specimen_generator
from modules.spec_proc_helpers import get_tech_bench, consume_media_inventory
from modules.DiagnosticTracker import SimulationDiagnosticTracker
from modules.sim_classes import BatchAccumulator, MonitoredRequest
from modules.state_monitor_process import state_monitor_process
from modules.prepopulate_initialConds import load_initial_conditions_from_json
from modules.param_overrides import scoped_overrides
from modules.run_metrics import build_results_frame
from modules.RNG_calculation import SpecRng

# Project configuration
from project_config import OUTPUT_PNG_DIR



def _initialize_environment(seed, sim_days):
    """Create the simulation environment and shared state objects used by all processing stages."""
    SpecRng.clear_pools()

    random.seed(seed)
    np.random.seed(seed)
    sim_minutes = sim_days * 24 * 60

    env = simpy.Environment()
    env.run_seed = seed          # read by specimen_process to build per-specimen random streams
    tracker = SpecimenTracker()
    validate_media_requirements(SPECIMEN_TYPES, MEDIA_CONFIG)   # unknown media names can never be supplied
    _media_json = getattr(p, 'scenario_media_json', '')
    inventory = MediaInventory(env, apply_media_scenario(MEDIA_CONFIG, _media_json),
                               order_lead_time_days=media_lead_time_days(_media_json))
    # MediaInventory(env, MEDIA_CONFIG, order_lead_time_days=getattr(p, "media_order_lead_time_days", 2.5))
    active_counter = {"count": 0}

    routine_plating_store = simpy.Store(env)
    priority_plating_store = simpy.Store(env)
    accession_incoming_store = PriorityAccessionStore(env)   # STAT first, routine aged (was a FIFO simpy.Store)
    stores_to_track = {
        "accession_incoming_store": accession_incoming_store,
        "routine_plating_store": routine_plating_store,
        "priority_plating_store": priority_plating_store,
    }
    return env, tracker, inventory, active_counter, stores_to_track, sim_minutes



def _initialize_resources(env, instrument_resources, shift_staffing_profile):
    """Build the SimPy resources for accession, plating, incubation, and reflex testing stages."""
    initial_shift = shift_staffing_profile["Weekday"]["Shift_1_Day"]
    cap_incubators = instrument_resources["incubator"]
    bc_cap = instrument_resources["bc_instrument"]
    phoenix_cap = instrument_resources["phoenix_instrument"]
    maldi_cap = instrument_resources["maldi_instrument"]

    return {
        "plating_bench": simpy.PriorityResource(env, capacity=initial_shift["plating_capacity"]),
        "incubator": simpy.Resource(env, capacity=cap_incubators),
        "bc_instrument": simpy.Resource(env, capacity=bc_cap),
        "phoenix_instrument": simpy.PriorityResource(env, capacity=phoenix_cap),
        "phoenix_loader_lock": simpy.PriorityResource(env, capacity=1),
        "maldi_instrument": simpy.PriorityResource(env, capacity=maldi_cap),
        "tech_accession": simpy.PriorityResource(env, capacity=initial_shift["tech_accession"]),
        "tech_plating": simpy.PriorityResource(env, capacity=initial_shift["tech_plating"]),
        "tech_blood": simpy.PriorityResource(env, capacity=initial_shift["tech_blood"]),
        "tech_stool": simpy.PriorityResource(env, capacity=initial_shift["tech_stool"]),
        "tech_routine": simpy.PriorityResource(env, capacity=initial_shift["tech_routine"]),
        "tech_urine": simpy.PriorityResource(env, capacity=initial_shift["tech_urine"]),
        "tech_new": simpy.PriorityResource(env, capacity=initial_shift["tech_new"]),
        "tech_supervisor": simpy.PriorityResource(env, capacity=max(1, initial_shift.get("tech_supervisor", 1))),
        "tech_float_accession":  simpy.PriorityResource(env, capacity=max(1, initial_shift.get("tech_float_accession", 1))),
        "tech_float_newroutine": simpy.PriorityResource(env, capacity=max(1, initial_shift.get("tech_float_newroutine", 1))),
    }


def _get_active_worker_pool(shift_staffing_profile):
    """Peak accession / plating staffing across EVERY day-type and shift.

    The old version used Weekday/Shift_1_Day only. If any other shift is staffed higher than
    that, the number of worker processes (not the shift-managed resource capacity) became the
    ceiling. Extra workers are harmless: they queue on the capacity-limited tech resources.
    """
    accession, plating = 1, 1
    for day_profile in shift_staffing_profile.values():
        if not isinstance(day_profile, dict):
            continue
        for shift_cfg in day_profile.values():
            if not isinstance(shift_cfg, dict):
                continue
            accession = max(accession, int(shift_cfg.get("tech_accession", 1)) + int(shift_cfg.get("tech_float_accession", 0)))
            plating = max(plating, int(shift_cfg.get("tech_plating", 1)) + int(shift_cfg.get("tech_float_accession", 0)))
    return {"tech_accession": accession, "tech_plating": plating}


def _spawn_background_workers(env, resources, accession_incoming_store, routine_plating_store, priority_plating_store, tracker, batch_size, max_wait, shift_staffing_profile):
    """Start background workers sized to peak staffing across all shifts."""
    active_pool = _get_active_worker_pool(shift_staffing_profile)
    max_accession_techs = active_pool["tech_accession"]
    max_plating_techs = active_pool["tech_plating"]

    for i in range(max_accession_techs):
        env.process(accession_worker_process(
            env,
            resources,
            accession_incoming_store,
            routine_plating_store,
            tracker,
            batch_size=batch_size,
            max_wait_time=max_wait,
            worker_id=i + 1,
            shift_staffing_profile=shift_staffing_profile  # Passed to support shift toggling
        ))

    for j in range(max_plating_techs):
        env.process(plating_worker_process(
            env,
            resources,
            routine_plating_store,
            priority_plating_store,
            tracker,
            worker_id=j + 1,
            # shift_staffing_profile=shift_staffing_profile
        ))

    return max_accession_techs, max_plating_techs


def _run_simulation_steps(env, resources, sim_minutes, set_progress, num_steps=20):
    """Advance the SimPy environment in fixed increments and emit queue diagnostics for the UI/log output."""
    step_percent = 100 // num_steps
    for i in range(1, num_steps + 1):
        target_minute = (sim_minutes / num_steps) * i
        env.run(until=target_minute)

        if set_progress:
            pct = i * step_percent
            current_day = (env.now / (24 * 60)) + 1
            set_progress((
                pct,
                f"{pct}%",
                f"Simulating Day {current_day:.1f} of {sim_minutes / (24 * 60):.1f} days...",
            ))

            print("\n" + "=" * 60)
            print("--- QUEUE SURGE DIAGNOSTIC ---")
            print("=" * 60)
            for name, res in resources.items():
                if hasattr(res, 'queue'):
                    print(f"Resource: {name:<22} | In Use: {res.count}/{res.capacity} | Waiting in Queue: {len(res.queue)}")
            print("=" * 60 + "\n")

    if env.now < sim_minutes:
        env.run(until=sim_minutes)


# ==================================================================================
# == Run Simulation =============================================================
# ==================================================================================
def run_simulation(sim_days=None, seed=None,
                   instrument_resources=None, shift_staffing_profile=None,
                   initial_conditions_json=None,
                   parameter_overrides=None,
                   set_progress=None,
                   save_plots=True,
                   log_filename="sim_log_file.log",
                   export_diagnostics=None,
                   compute_ai_features=False,
                   ):
    """Run one replication. parameter_overrides are applied for this run only and rolled back
    afterwards (see modules/param_overrides.py), so nothing leaks into the next run in a reused
    worker process."""
    if sim_days is None or seed is None:
        raise ValueError("run_simulation requires sim_days and seed")
    with scoped_overrides(parameter_overrides):
        return _run_simulation_impl(
            sim_days, seed, instrument_resources, shift_staffing_profile, initial_conditions_json,
            set_progress, save_plots, log_filename, export_diagnostics, compute_ai_features,
        )


def _run_simulation_impl(sim_days, seed, instrument_resources, shift_staffing_profile,
                         initial_conditions_json, set_progress, save_plots, log_filename,
                         export_diagnostics,
                         compute_ai_features=False):
    if shift_staffing_profile is None:
        shift_staffing_profile = SHIFT_STAFFING_PROFILE
    shift_staffing_profile = apply_staffing_changes(copy.deepcopy(shift_staffing_profile), getattr(p, 'scenario_staffing_json', ''))
    if instrument_resources is None:
        instrument_resources = Instrument_resources
    instrument_resources = apply_instrument_changes(copy.deepcopy(instrument_resources), getattr(p, 'scenario_instrument_json', ''))
    if export_diagnostics is None:
        export_diagnostics = p.export_diagnostic_timeseries

    env, tracker, inventory, active_counter, stores_to_track, sim_minutes = _initialize_environment(seed, sim_days)
    routine_plating_store = stores_to_track["routine_plating_store"]
    priority_plating_store = stores_to_track["priority_plating_store"]
    accession_incoming_store = stores_to_track["accession_incoming_store"]

    # =========================================================
    # LOAD INITIAL CONDITIONS FROM JSON AT t=0
    # =========================================================
    initial_conditions_loaded = False
    if initial_conditions_json and os.path.exists(initial_conditions_json):
        load_initial_conditions_from_json(
            json_path=initial_conditions_json,
            env=env,
            tracker=tracker,
            active_counter=active_counter,
            stores=stores_to_track
        )
        initial_conditions_loaded = True
    elif initial_conditions_json:
        warnings.warn(f"Specified initial conditions file was not found: {initial_conditions_json}; "
                      f"starting empty and applying warmup_days={p.warmup_days}.")
    else:
        print("No initial conditions file provided. Starting simulation from a fresh state.")

    batch_size = p.batch_size
    max_wait = p.max_wait
    plating_batcher = BatchAccumulator(env, batch_size=batch_size, max_wait=max_wait)

    resources = _initialize_resources(env, instrument_resources, shift_staffing_profile)

    # =========================================================================
    # SPAWN FIXED BACKGROUND WORKERS
    # =========================================================================
    max_accession_techs, max_plating_techs = _spawn_background_workers(
        env,
        resources,
        accession_incoming_store,
        routine_plating_store,
        priority_plating_store,
        tracker,
        batch_size=batch_size,
        max_wait=max_wait,
        shift_staffing_profile=shift_staffing_profile,
    )

    # =========================================================================
    # DIAGNOSTIC TRACKER (optional: state_monitor_process already polls every 30 min)
    # =========================================================================
    diagnostic_tracker = None
    if export_diagnostics:
        diagnostic_tracker = SimulationDiagnosticTracker(
            env=env,
            resources=resources,
            stores=stores_to_track,
            check_interval=30.0,
        )

    # Start Processes
    env.process(inventory_manager_process(env, inventory, inventory.media_cfg))
    env.process(state_monitor_process(env, resources, tracker, active_counter, shift_staffing_profile, interval=30))
    env.process(shift_manager_process(env, resources, shift_staffing_profile))

    for spec_type in SPECIMEN_TYPES:
        env.process(specimen_generator(
            env, f"{spec_type[:3].upper()}-GEN",
            spec_type, resources, inventory, tracker,
            active_counter, plating_batcher,
            routine_plating_store, priority_plating_store, accession_incoming_store
        ))

    # =========================================================
    # EXECUTION LOOP
    # =========================================================
    original_stdout = sys.stdout
    #  ----- code to speed up ---> no writting to log
    f = open(str(log_filename), "w", encoding="utf-8") if log_filename else open(os.devnull, "w")
    try:
        sys.stdout = f
        if log_filename:
            print(f"=== Simulation Log Started for {sim_days} Days ({sim_minutes} mins) ===")
            print(f"Seed: {seed} | Peak worker pool: accession={max_accession_techs}, plating={max_plating_techs}")
            print(f"TTP sources: {p.TTP_SOURCE}")
        _run_simulation_steps(env, resources, sim_minutes, set_progress, num_steps=20)
        if log_filename:
            print(f"=== Simulation Completed at Sim Time {env.now:.1f} min ===")
    finally:
        sys.stdout = original_stdout
        f.close()

    if log_filename:
        print(f"Simulation run complete. Debug log saved to: {os.path.abspath(log_filename)}")

    # Old code to write directly to log ----
    # log_filepath = str(log_filename)
    # with open(log_filepath, "w", encoding="utf-8") as f:
    #     sys.stdout = f
    #     print(f"=== Simulation Log Started for {sim_days} Days ({sim_minutes} mins) ===")
    #     print(f"Seed: {seed} | Peak worker pool: accession={max_accession_techs}, plating={max_plating_techs}")
    #     print(f"TTP sources: {p.TTP_SOURCE}")

    #     try:
    #         _run_simulation_steps(env, resources, sim_minutes, set_progress, num_steps=20)
    #         print(f"=== Simulation Completed at Sim Time {env.now:.1f} min ===")
    #     finally:
    #         sys.stdout = original_stdout

    # print(f"Simulation run complete. Debug log saved to: {os.path.abspath(log_filename)}")

    inventory.finalize(sim_minutes)


    # =========================================================
    # EXPORT DIAGNOSTIC TIME-SERIES CSV (unique file per process AND seed)
    # =========================================================
    if diagnostic_tracker is not None:
        out_dir = Path("results_experiments")
        out_dir.mkdir(parents=True, exist_ok=True)
        diagnostic_tracker.export_csv(out_dir / f"diagnostics_timeseries_proc_{os.getpid()}_seed{seed}.csv")

    # =========================================================
    # POST-SIMULATION DATA PROCESSING
    # =========================================================
    logs = getattr(tracker, 'logs', [])
    state_logs = getattr(tracker, 'state_logs', [])
    media_usage = dict(getattr(tracker, 'media_usage', {}))

    df_raw = pd.DataFrame(logs)
    df_state = pd.DataFrame(state_logs)

    total_specimens = df_raw["Specimen_ID"].nunique() if not df_raw.empty and "Specimen_ID" in df_raw.columns else 0
    stochastic_stats = extract_run_stochastic_metrics(df_raw, total_specimens)
    
    from modules.isolates import audit_ledger, export_ledger          # per-isolate audit: duplicate tests must be 0
    if isinstance(stochastic_stats, dict):
        stochastic_stats.update(audit_ledger(env))

    if getattr(p, 'export_isolate_ledger', False):
        export_ledger(env, Path('results_experiments') / f'isolate_ledger_proc_{os.getpid()}_seed{seed}.csv')

    if df_raw.empty:
        return pd.DataFrame(), df_state, media_usage, pd.DataFrame(), stochastic_stats

    # TAT = arrival -> "10. Completed", by exact stage name, restricted to the measurement window.
    df_pivot, window_diag = build_results_frame(df_raw, sim_minutes, initial_conditions_loaded)
    if {'Specimen_ID', 'Type'} <= set(df_pivot.columns):        # isolates per specimen (0 = culture-negative / never worked up)
        _n_iso = {k: s.n for k, s in getattr(env, 'isolate_sets', {}).items()}
        df_pivot['N_Isolates'] = [_n_iso.get((t, i), 0) for t, i in zip(df_pivot['Type'], df_pivot['Specimen_ID'])]

    # Added code to record the approximate costs per hour in the final dataframe -------------------
    if isinstance(stochastic_stats, dict):
        stochastic_stats.update(window_diag)
        stochastic_stats["ttp_source"] = dict(p.TTP_SOURCE)

        # 1. Media Cost (plates + blood culture bottles)
        media_cost_total = sum(
            float(qty) * float(inventory.media_cfg.get(m, {}).get("cost", 0.0))
            for m, qty in media_usage.items()
        )

        # 2. Scheduled Labor Cost (using STAFFING_COSTS_PROFILE from staffing_config.py)
        staff_cost_total = 0.0
        for day_idx in range(int(sim_days)):
            day_of_week = (int(p.sim_start_weekday) + day_idx) % 7
            day_type = "Weekend" if day_of_week >= 5 else "Weekday"
            for shift_cfg in shift_staffing_profile.get(day_type, {}).values():
                start_h, end_h = shift_cfg["hours"]
                shift_hours = (end_h - start_h) if end_h > start_h else (24.0 - start_h + end_h)
                shift_scale = shift_hours / 8.0  # STAFFING_COSTS_PROFILE is per 8-hr shift
                for bench, per_shift_cost in STAFFING_COSTS_PROFILE.items():
                    staff_cost_total += float(shift_cfg.get(bench, 0)) * float(per_shift_cost) * shift_scale

        # 3. Biochemical Bench Test Cost (BIOCHEM_COSTS already includes BASE_BIOCHEM_COST)
        biochem_cost_total = 0.0
        if not df_raw.empty and "Stage" in df_raw.columns:
            stages_lower = df_raw["Stage"].astype(str).str.lower()
            is_test_event = stages_lower.str.contains("start|run|screen") & ~stages_lower.str.contains("done|complete")
            test_stages = stages_lower[is_test_event]
            for test_name, unit_cost in BIOCHEM_COSTS.items():
                n_tests = int(test_stages.str.contains(test_name.lower(), regex=False).sum())
                biochem_cost_total += n_tests * float(unit_cost)

        # 4. MALDI & Phoenix AST Costs (counted per isolate tested from env.isolate_sets)
        n_maldi_runs = 0
        n_ast_runs = 0
        isolate_sets = getattr(env, "isolate_sets", {})
        if isolate_sets:
            for iso_set in isolate_sets.values():
                for iso in getattr(iso_set, "isolates", []):
                    done_attr = getattr(iso, "done", None)
                    if callable(done_attr):
                        if done_attr("maldi"):
                            n_maldi_runs += 1
                        if done_attr("ast"):
                            n_ast_runs += 1
                    elif isinstance(done_attr, (set, list, tuple)):
                        if "maldi" in done_attr:
                            n_maldi_runs += 1
                        if "ast" in done_attr:
                            n_ast_runs += 1
        elif not df_raw.empty and "Stage" in df_raw.columns:
            stages_lower = df_raw["Stage"].astype(str).str.lower()
            is_start = stages_lower.str.contains("start|run") & ~stages_lower.str.contains("done|complete")
            n_maldi_runs = int((is_start & stages_lower.str.contains("maldi")).sum())
            n_ast_runs = int((is_start & stages_lower.str.contains("phoenix|ast")).sum())


        maldi_cost_total = n_maldi_runs * float(MALDI_COST_PER_RUN)
        ast_cost_total = n_ast_runs * float(AST_COST_PER_RUN)

        # Totals & Normalized Rates
        total_cost = media_cost_total + staff_cost_total + biochem_cost_total + maldi_cost_total + ast_cost_total
        n_comp = max(1, int(window_diag.get("n_in_window", 0)) - int(window_diag.get("n_incomplete_in_window", 0)))
        window_days = max(1e-6, (window_diag["window_end_min"] - window_diag["window_start_min"]) / 1440.0)

        stochastic_stats["media_cost_total"] = media_cost_total
        stochastic_stats["staff_cost_total"] = staff_cost_total
        stochastic_stats["biochem_cost_total"] = biochem_cost_total
        stochastic_stats["maldi_cost_total"] = maldi_cost_total
        stochastic_stats["ast_cost_total"] = ast_cost_total
        stochastic_stats["total_cost"] = total_cost

        stochastic_stats["media_cost_per_day"] = media_cost_total / float(sim_days)
        stochastic_stats["staff_cost_per_day"] = staff_cost_total / float(sim_days)
        stochastic_stats["biochem_cost_per_day"] = biochem_cost_total / float(sim_days)
        stochastic_stats["maldi_cost_per_day"] = maldi_cost_total / float(sim_days)
        stochastic_stats["ast_cost_per_day"] = ast_cost_total / float(sim_days)
        stochastic_stats["total_cost_per_day"] = total_cost / float(sim_days)
        stochastic_stats["approx_cost_per_specimen"] = (total_cost / float(sim_days)) / (n_comp / window_days)


    if window_diag["n_incomplete_in_window"] > 0:
        warnings.warn(f"{window_diag['n_incomplete_in_window']} in-window specimens never completed "
                      f"(right-censored). Increase cooldown_days or sim_days.")
        
    try:
        # df_ai_features = export_ai_training_dataset(df_raw, df_state, tracker)

        df_ai_features = pd.DataFrame()
        if compute_ai_features:
            try:
                df_ai_features = export_ai_training_dataset(df_raw, df_state, tracker)
            except Exception:
                traceback.print_exc()
                warnings.warn("export_ai_training_dataset failed (traceback above); returning empty AI features.")
                df_ai_features = pd.DataFrame()


    except Exception:
        # Do not swallow silently: a broken export used to look identical to "no features".
        traceback.print_exc()
        warnings.warn("export_ai_training_dataset failed (traceback above); returning empty AI features.")
        df_ai_features = pd.DataFrame()

    if save_plots:
        save_accession_breakdown_png_plt(
            tracker_or_df=tracker,
            output_folder=str(OUTPUT_PNG_DIR),
            filename="accession_throughput_breakdown.png"
        )

    return df_pivot, df_state, media_usage, df_ai_features, stochastic_stats
