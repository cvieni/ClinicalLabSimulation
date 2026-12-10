import numpy as np

from modules.specimen_priority import get_specimen_priority
from modules.accession_priority import stat_cutoff
from modules.spec_proc_helpers import req_resource, get_tech_bench, get_least_busy_tech, consume_media_inventory
from modules.subpathways import process_automated_bactec, process_automated_wasp, process_manual_plating

from modules.MALDI_biochemicals import process_maldi_testing
from modules.BioFire import process_BioFire
from modules.GramStain import process_GramStain

from modules.AST_phoenix import process_phoenix_testing
from modules.final_read import process_final_read
from modules.biochem_tests import process_biochem_phase, hold_primary_incubation, join_parallel, note_processor, plan_biochem, split_jobs, run_biochem_jobs, plate_incubations
from modules.isolates import get_isolates, PyRng, rate_for
from modules.accession_d2 import process_accessioning
from params_config import event_name as EV

# Centralized parameters file which has the adjustable variables
import params_config.params_d3 as p
from params_config.specimen_config_d2 import SPECIMEN_TYPES, resolve_specimen_tuning_value, resolve_time_range_override

from modules.RNG_calculation import SpecRng as _SpecRng

# ==================================================================================
# Randomness: one independent stream per specimen
# ==================================================================================
# class _SpecRng:
#     """Per-specimen random streams keyed by (run seed, type, id).

#     With the old global random.seed(), adding or removing ONE draw anywhere shifted every
#     later draw in the run, so two scenarios could never share random numbers. Now a change
#     to one specimen's logic only changes that specimen's draws, which makes paired
#     (common-random-number) scenario comparisons possible.
#     Limitation: submodules (accession, MALDI, ...) still draw from the global generator.
#     env.run_seed is set in run_simulation; there is deliberately no default.
#     """
#     __slots__ = ("py", "np", "arrival_time")

#     def __init__(self, env, spec_type, spec_id):
#         key = f"{env.run_seed}:{spec_type}:{spec_id}"
#         self.arrival_time = None
#         self.py = random.Random(key)                              # str seeds are hashed deterministically
#         self.np = np.random.default_rng(zlib.crc32(key.encode("utf-8")))
# Replace _SpecRng in specimen_process_d5.py with this vectorized pool:



# ==================================================================================
# Parameter access (no silent defaults)
# ==================================================================================
def _rate(spec_cfg, key):
    """Per-specimen-type value in SPECIMEN_TYPES[...] wins; otherwise the global p.<key>.

    Lets urine / wound / stool / sputum have their own positivity, polymicrobial and workup
    rates (set them from the LIS) without touching the global defaults. A typo in `key`
    raises AttributeError instead of silently using a default.
    """
    return spec_cfg[key] if key in spec_cfg else getattr(p, key)


def _tuned(env, spec_cfg, key):
    """Specimen/shift tuning-matrix override if present, else p.<key> (fails loudly)."""
    v = resolve_specimen_tuning_value(spec_cfg, key, sim_minutes=env.now)
    return float(getattr(p, key) if v is None else v)

def _cond_pos_probs(spec_cfg):
    """Return conditional positivity probabilities [p_1, p_2, ...] across scheduled plate reads
    such that overall P(ever positive) == spec_cfg['positivity_rate']."""
    total_p = float(spec_cfg.get("positivity_rate", 0.0))
    sched = spec_cfg.get("plate_read_schedule", {})
    weights = list(sched.get("read_weights", [1.0]))
    w_sum = sum(weights) or 1.0
    norm_w = [w / w_sum for w in weights]

    cond_probs = []
    surviving_neg = 1.0
    for w in norm_w:
        marginal = total_p * w
        p_cond = min(1.0, marginal / max(surviving_neg, 1e-9))
        cond_probs.append(p_cond)
        surviving_neg *= (1.0 - p_cond)
    return cond_probs


# def _get_specimen_flags(spec_type, spec_cfg):
#     return {
#         "is_blood_culture": spec_type.upper().startswith("BCX") or spec_cfg.get("is_blood_culture", False),
#         "is_body_fluid": spec_type.upper().startswith("BODYFLUID") or spec_cfg.get("is_BodyFluid", False),
#         "is_stool_culture": spec_type.upper().startswith("STOOL") or spec_cfg.get("is_stool", False),
#         "is_urine_culture": spec_type.upper().startswith("URINE") or spec_cfg.get("is_urine", False),
#     }

# Cache specimen flags to improve speed
_SPECIMEN_FLAGS_CACHE: dict = {}
def _get_specimen_flags(spec_type, spec_cfg):
    flags = _SPECIMEN_FLAGS_CACHE.get(spec_type)
    if flags is None:
        up = spec_type.upper()
        flags = {
            "is_blood_culture": up.startswith("BCX") or spec_cfg.get("is_blood_culture", False),
            "is_body_fluid": up.startswith("BODYFLUID") or spec_cfg.get("is_BodyFluid", False),
            "is_stool_culture": up.startswith("STOOL") or spec_cfg.get("is_stool", False),
            "is_urine_culture": up.startswith("URINE") or spec_cfg.get("is_urine", False),
        }
        _SPECIMEN_FLAGS_CACHE[spec_type] = flags
    return flags



# ==================================================================================
# Incubation: scheduled plate reads (5b) or explicit truncated lognormal
# ==================================================================================
def _truncated_lognormal(rng_np, mean, sd, lo, hi, tries=200):
    """Lognormal with the given mean and SD, resampled (not clipped) into [lo, hi]."""
    if mean <= 0:
        raise ValueError(f"incubation mean must be > 0, got {mean}")
    sigma2 = np.log(1.0 + (max(sd, 1e-6) / mean) ** 2)
    mu, sigma = np.log(mean) - sigma2 / 2.0, np.sqrt(sigma2)
    for _ in range(tries):
        x = rng_np.lognormal(mu, sigma)
        if lo <= x <= hi:
            return float(x)
    return float(min(max(mean, lo), hi))

# Cached read time for improved speed --------------
_READ_HOURS_CACHE: dict = {}
def _next_read_time(t_min):
    """First scheduled plate-read slot at or after sim time t_min (minutes)."""
    key = (tuple(p.plate_read_hours_weekday), tuple(p.plate_read_hours_weekend))
    cached = _READ_HOURS_CACHE.get(key)
    if cached is None:
        cached = (tuple(sorted(float(h) * 60.0 for h in key[0])),
                  tuple(sorted(float(h) * 60.0 for h in key[1])))
        _READ_HOURS_CACHE[key] = cached
    wkday_mins, wkend_mins = cached

    day0 = int(t_min // 1440)
    start_wd = int(p.sim_start_weekday)
    for d in range(day0, day0 + 8):
        hours = wkend_mins if ((start_wd + d) % 7) >= 5 else wkday_mins
        base = d * 1440.0
        for h_min in hours:
            slot = base + h_min
            if slot >= t_min:
                return slot
    raise RuntimeError("No plate-read slot within 8 days: check plate_read_hours_weekday/weekend")

# def _next_read_time(t_min):
#     """First scheduled plate-read slot at or after sim time t_min (minutes).

#     Slots come from p.plate_read_hours_weekday / _weekend. Sim t=0 is midnight on weekday
#     p.sim_start_weekday (0=Mon) -- keep that consistent with your shift manager.
#     """
#     day0 = int(t_min // 1440)
#     for d in range(day0, day0 + 8):
#         weekday = (int(p.sim_start_weekday) + d) % 7
#         hours = p.plate_read_hours_weekend if weekday >= 5 else p.plate_read_hours_weekday
#         for h in sorted(hours):
#             slot = d * 1440 + float(h) * 60.0
#             if slot >= t_min:
#                 return slot
#     raise RuntimeError("No plate-read slot within 8 days: check plate_read_hours_weekday/weekend")


_INCUBATION_KINDS = {
    # kind: (avg, sd, floor) keys for the unscheduled model, key for the scheduled model's minimum
    "primary": ("avg_incubation_time_Other", "std_incubation_time_Other", "min_incubation_time_Other",
                "read_min_incubation_primary_hours"),
    "blood":   ("incubation_1_time_avg", "incubation_1_time_sd", "incubation_1_time_min",
                "read_min_incubation_blood_hours"),
    "repeat":  ("incubation_2_time_avg", "incubation_2_time_sd", "incubation_2_time_min",
                "read_min_incubation_repeat_hours"),
}


def _sample_incubation_minutes(env, spec_cfg, rng, kind):
    """Minutes this plate stays in the incubator.

    scheduled_reads_enabled=True : plates are not read before `read_min_incubation_*_hours`,
        and are then read at the NEXT scheduled slot. The slot (not an independent random
        duration) sets the finish time, so TATs cluster by time of day like real data.
    scheduled_reads_enabled=False: truncated lognormal with real mean/SD/floor/cap.
    """
    avg_k, sd_k, floor_k, read_min_k = _INCUBATION_KINDS[kind]
    if p.scheduled_reads_enabled:
        earliest = env.now + _tuned(env, spec_cfg, read_min_k) * 60.0
        return _next_read_time(earliest) - env.now
    return _truncated_lognormal(
        rng.np,
        _tuned(env, spec_cfg, avg_k) * 60.0,
        _tuned(env, spec_cfg, sd_k) * 60.0,
        _tuned(env, spec_cfg, floor_k) * 60.0,
        p.incubation_max_hours * 60.0,
    )


# ==================================================================================
# Positivity -> organisms -> repeat workup (each parameter is used exactly once)
# ==================================================================================
def _sample_num_colonies(spec_cfg, rng, is_blood):
    """Organism count for a POSITIVE specimen. P(>=2) = multiple_organism_rate; the 2/3/4
    split is conditional on >=2 (weights are renormalised)."""
    poly_key = "polymicrobial_Bcx_rate" if is_blood else "multiple_organism_rate"

    if rng.py.random() >= _rate(spec_cfg, poly_key):
    # if rng.py.random() >= _rate(spec_cfg, "multiple_organism_rate"):
        return 1
    
    suffix = "_blood_percent" if is_blood else "_percent"
    w2 = _rate(spec_cfg, f"second_colony{suffix}")
    w3 = _rate(spec_cfg, f"third_colony{suffix}")
    w4 = _rate(spec_cfg, f"four_colony{suffix}")
    r = rng.py.random() * (w2 + w3 + w4)
    return 4 if r < w4 else 3 if r < w4 + w3 else 2


def _sample_repeat_workup_profile(spec_cfg, rng, num_organisms):
    """Called only for positive specimens. Returns (needs_workup, n_organisms_plated).
    monomicrobial_additional_workup_rate / polymicrobial_workup_required_rate mean exactly
    P(repeat workup | positive, mono/poly)."""
    n = max(1, int(num_organisms))
    if n == 1:
        needs = rng.py.random() < _rate(spec_cfg, "monomicrobial_additional_workup_rate")
        return needs, (1 if needs else 0)
    if rng.py.random() >= _rate(spec_cfg, "polymicrobial_workup_required_rate"):
        return False, 0
    if rng.py.random() < _rate(spec_cfg, "polymicrobial_all_organisms_worked_rate"):
        return True, n
    return True, rng.py.randint(1, n - 1)


def _colony_factor(n_organisms):
    return 1.0 + (n_organisms - 1) * p.colony_workup_time_factor

def _resolve_tech(resources, tech_or_fn):
    return tech_or_fn() if callable(tech_or_fn) else resources[tech_or_fn]

def _perform_repeat_workup_batch(env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker,
                                 spec_priority, tech_key, n_organisms):
    """Subculture -> incubate to next read slot -> tech reads the plate."""
    if n_organisms <= 0:
        return True

    media_requirements = {k: v * n_organisms for k, v in spec_cfg["media_req"].items()}
    media_allocated = yield from consume_media_inventory(env, inventory, tracker, spec_id, spec_type, media_requirements)
    if not media_allocated:
        return False

    with req_resource(_resolve_tech(resources, tech_key), DAY2_WORKUP_PRIORITY) as req:
        yield req
        tracker.log_event(spec_id, spec_type, EV.repeat_workup(n_organisms), env.now)
        yield env.timeout(rng.py.uniform(p.min_subculture_time, p.max_subculture_time) * _colony_factor(n_organisms))

    with resources["incubator"].request() as inc_req:
        yield inc_req
        tracker.log_event(spec_id, spec_type, EV.REPEAT_WORKUP_INCUBATION, env.now)
        yield env.timeout(_sample_incubation_minutes(env, spec_cfg, rng, "repeat"))

    with req_resource(_resolve_tech(resources, tech_key), DAY2_WORKUP_PRIORITY) as req:
        yield req
        tracker.log_event(spec_id, spec_type, EV.REPEAT_WORKUP_READ, env.now)
        yield env.timeout(rng.py.uniform(p.min_repeat_read_time, p.max_repeat_read_time) * _colony_factor(n_organisms))
        
    return True


def _run_workup_rounds(env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker, spec_priority,
                       tech_key, batch_size, max_rounds, with_biochem, after_first=None):
    """Round 0 was already decided by the profile; later rounds use third/additional_workup_percent."""
    for rnd in range(max_rounds):
        if rnd > 0:
            chance = p.third_workup_percent if rnd == 1 else p.additional_workup_percent
            if rng.py.random() >= chance:
                break
        if with_biochem:
            tech = get_least_busy_tech(resources, "tech_routine", "tech_new")
            with req_resource(tech, DAY2_WORKUP_PRIORITY) as req:
                yield req
                tracker.log_event(spec_id, spec_type, EV.RAPID_BIOCHEM_SCREEN, env.now)
                yield env.timeout(rng.py.uniform(p.min_biochem_screen_time, p.max_biochem_screen_time) * batch_size
                                  * (getattr(p, 'stool_biochem_time_multiplier', 1.0) if spec_type.upper().startswith('STOOL') else 1.0))
                tracker.log_event(spec_id, spec_type, EV.DIRECT_BIOCHEM_DONE, env.now)
        ok = yield from _perform_repeat_workup_batch(
            env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker,
            spec_priority, tech_key, batch_size)
        if not ok:
            return False
        if rnd == 0 and after_first is not None:
            yield from after_first()
    return True


# ==================================================================================
# Pathways

def _finish(env, spec_id, spec_type, spec_cfg, rng, resources, tracker, spec_priority, positive=False, n_ast=0):
    """Final-report time (hold + tech verify, see modules/final_read.py), then log "10. Completed"."""
    yield from process_final_read(env, spec_id, spec_type, spec_cfg, resources, tracker, spec_priority,
                                  getattr(rng, "arrival_time", None), next_slot=_next_read_time, positive=positive, n_ast=n_ast)
    tracker.log_event(spec_id, spec_type, EV.COMPLETED, env.now)

# ==================================================================================
def _handle_blood_culture_path(env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker,
                               spec_priority, priority_plating_store):
    """Bactec -> (positive bottles only) plate, BioFire, Gram stain, incubate. Returns True if the
    specimen continues to the Day-2 review."""
    is_blood_culture = spec_cfg.get("is_blood_culture", False) or spec_type.upper().startswith("BCX")
    is_body_fluid = spec_cfg.get("is_BodyFluid", False) or spec_type.upper().startswith("BODYFLUID")

    is_positive = yield from process_automated_bactec(env, spec_id, spec_type, spec_cfg, resources, tracker,
                                                      is_blood_culture, is_body_fluid)
    if not is_positive:
        tracker.log_event(spec_id, spec_type, EV.BACTEC_NEGATIVE, env.now)
        # Negatives are finished specimens and must count toward TAT.
        # Assumes process_automated_bactec waits the full protocol for negatives.
        yield from _finish(env, spec_id, spec_type, spec_cfg, rng, resources, tracker, spec_priority)
        return False
    tracker.log_event(spec_id, spec_type, EV.BACTEC_POSITIVE, env.now)

    media_allocated = yield from consume_media_inventory(env, inventory, tracker, spec_id, spec_type, spec_cfg["media_req"])
    if not media_allocated:
        tracker.log_event(spec_id, spec_type, EV.ABORTED, env.now)
        return False

    plating_done_event = env.event()
    yield priority_plating_store.put({
        'spec_id': spec_id,
        'spec_type': spec_type,
        'spec_cfg': spec_cfg,
        'priority': spec_priority,
        'done_event': plating_done_event,
        'accession_completed_at': env.now,
    })
    yield plating_done_event

    yield from process_BioFire(env, spec_id, spec_type, resources, tracker, spec_priority, "tech_blood", rng=rng.py)
    isolates = get_isolates(env, spec_id, spec_type,
                            lambda r: _sample_num_colonies(spec_cfg, PyRng(r), is_blood_culture))
    for iso in isolates.pending("gram"):                 # exactly one Gram stain per isolate
        isolates.mark(iso, "gram")
        yield from process_GramStain(env, spec_id, spec_type, resources, tracker, spec_priority, "tech_blood", rng=rng.py)

    with resources["incubator"].request() as inc_req:
        yield inc_req
        tracker.log_event(spec_id, spec_type, EV.BLOOD_PLATE_INCUBATION, env.now)
        yield env.timeout(_sample_incubation_minutes(env, spec_cfg, rng, "blood"))
    return True

DAY2_BIOCHEM_MALDI_PRIORITY = 40 # -> so that an idle test does biochem work first before plating (# Biochem tests & MALDI run ahead of Day-2+ subculture/plate workups)
DAY2_WORKUP_PRIORITY = 50  # All Day-2+ positive workups and repeat subcultures share equal priority

def _get_workup_tech(resources, spec_type, is_blood_culture, is_body_fluid, is_urine_culture, is_stool_culture):
    """Route positive subcultures/reviews to each specimen's home bench.
    - Blood / BodyFluid -> tech_blood
    - Urine             -> tech_urine
    - Stool             -> tech_stool
    - Routine           -> tech_routine, with idle tech_new helping out
    """
    # is_body_fluid (body fluids should go to routines bench)
    if is_blood_culture:
        return resources["tech_blood"]
    if is_urine_culture:
        return resources["tech_urine"]
    if is_stool_culture:
        return resources["tech_stool"]
    return get_least_busy_tech(resources, "tech_routine", "tech_new")


def _handle_direct_plating_path(env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker,
                                spec_priority, plating_batcher):
    """Direct plating (urine, wound, stool, sputum, ...). Returns True if the specimen continues."""
    is_stool_culture = spec_cfg.get("is_stool", False) or spec_type.upper().startswith("STOOL")
    is_urine_culture = spec_cfg.get("is_urine", False) or spec_type.upper().startswith("URINE")

    use_automated_system = rng.py.random() < p.auto_plating_probability
    if (is_stool_culture or is_urine_culture) and use_automated_system:
        success = yield from process_automated_wasp(env, spec_id, spec_type, spec_cfg, inventory, tracker)
    else:
        success = yield from process_manual_plating(env, spec_id, spec_type, spec_cfg, resources, inventory,
                                                    tracker, spec_priority, plating_batcher)
    if not success:
        return False

    if is_stool_culture and spec_cfg.get("gn_broth_enrichment", True):
        tracker.log_event(spec_id, spec_type, EV.GN_BROTH_INCUBATION_START, env.now)
        yield env.timeout(6.0 * 60.0)
        tracker.log_event(spec_id, spec_type, EV.GN_BROTH_INCUBATION_DONE, env.now)

        with req_resource(resources["tech_plating"], spec_priority) as req:
            yield req
            with req_resource(resources["plating_bench"], spec_priority) as p_req:
                yield p_req
                tracker.log_event(spec_id, spec_type, EV.GN_BROTH_SUBCULTURE_START, env.now)
                media_allocated = yield from consume_media_inventory(env, inventory, tracker, spec_id, spec_type,
                                                                     {"HE_Agar": 1})
                if not media_allocated:
                    tracker.log_event(spec_id, spec_type, EV.ABORTED, env.now)
                    return False
                yield env.timeout(rng.py.uniform(2.0, 4.0))
                tracker.log_event(spec_id, spec_type, EV.GN_BROTH_SUBCULTURE_DONE, env.now)

    # per-type override (TCBS 18 h, CVA 72 h, Yersinia 48 h at room temperature) or the default scheduled-read model
    yield from hold_primary_incubation(env, spec_id, spec_type, spec_cfg, resources, tracker,
                                       lambda: _sample_incubation_minutes(env, spec_cfg, rng, "primary"))
    return True


def _downstream_priority(rank, spec_cfg=None):
    """Priority used for every tech/instrument request AFTER accessioning.

    p.downstream_priority_mode
      "tiered" (default): STAT-tier ranks (<= stat_priority_cutoff) keep their rank; everything else shares ONE routine
                level, so the downstream PriorityResources serve routine work first-come-first-served.
      "rank": use the full SOP rank everywhere (strict priority: a rank-14 urine plate is NEVER read while any
              rank<14 request is waiting on the same bench, and PriorityResource has no aging).
    The accession queue always uses the full rank plus aging (modules/accession_priority.py).
    """
    if getattr(p, "downstream_priority_mode", "tiered") == "rank":
        return rank
    cutoff = stat_cutoff(spec_cfg)
    return rank if rank <= cutoff else cutoff + 1


# ==================================================================================
# Specimen workflow
# ==================================================================================
def specimen_process(env, spec_id, spec_type, resources, inventory, tracker, active_counter,
                     routine_plating_store, priority_plating_store, accession_incoming_store,
                     plating_batcher):
    """The active counter is incremented here and decremented in `finally`, so every exit path
    (rejection, abort, early return, exception) is balanced without per-branch bookkeeping."""
    active_counter['count'] += 1
    try:
        yield from _specimen_workflow(env, spec_id, spec_type, resources, inventory, tracker,
                                      routine_plating_store, priority_plating_store,
                                      accession_incoming_store, plating_batcher)
    finally:
        active_counter['count'] -= 1


def _specimen_workflow(env, spec_id, spec_type, resources, inventory, tracker,
                       routine_plating_store, priority_plating_store, accession_incoming_store,
                       plating_batcher):
    arrival_time = env.now
    spec_cfg = SPECIMEN_TYPES[spec_type]
    rng = _SpecRng(env, spec_type, spec_id)
    rng.arrival_time = arrival_time
    flags = _get_specimen_flags(spec_type, spec_cfg)
    is_blood_culture = flags["is_blood_culture"]
    is_body_fluid = flags["is_body_fluid"]
    # STAT is an ORDER attribute: draw it per specimen from stat_fraction (0 = never; does not consume a random number).
    stat_fraction = float(spec_cfg.get("stat_fraction", 0.0) or 0.0)
    is_stat_order = stat_fraction > 0.0 and rng.py.random() < stat_fraction
    # Category mix is drawn from its own stream so it never shifts the other per-specimen draws.
    # spec_priority = get_specimen_priority(spec_cfg, is_stat=is_stat_order,
    #                                       rng=random.Random(f"{env.run_seed}:{spec_type}:{spec_id}:priority"))
    # ----- Pooled priority stream to improve speed
    spec_priority = get_specimen_priority(spec_cfg, is_stat=is_stat_order,
                                          rng=_SpecRng.priority_stream(env, spec_type, spec_id))


    # ---- 0. order placed & pre-arrival drop-off ------------------------------------
    tracker.log_event(spec_id, spec_type, EV.ORDERED, env.now)

    # GLOBAL DEFUALT REJECTION RATE ----- (rejection_percent = 2%)
    # Modelling Orders that dont complete, specimens not collected, etc.
    if rng.py.random() < p.Order_rejection_percent:
        tracker.log_event(spec_id, spec_type, EV.REJECTED_ORDER, env.now)
        return
    
    # ---- 1. arrival & pre-analytical rejection --------------------------------------
    tracker.log_event(spec_id, spec_type, EV.ARRIVED, env.now)

   # ---- 1b. consume blood culture bottles for Bcx and Body Fluids ---------------
    arrival_media = spec_cfg.get("arrival_media_req")
    # if arrival_media:
    #     bottles_allocated = yield from consume_media_inventory(env, inventory, tracker, spec_id, spec_type, arrival_media)
    #     if not bottles_allocated:
    #         tracker.log_event(spec_id, spec_type, EV.ABORTED, env.now)
    #         return

    # MODIFY THE ABOVE CODE TO THIS
    # ALLOWS for user to OVERRIDE SpecimenConfig with desired number of blood culture bottles per arrival
    # For example, during shortage maybe we only run 1 aerobic bottle and 0 anaerobic bottles 
    if arrival_media:
        if is_blood_culture:
            aerobic_bottle_num = int(p.bcx_aerobe_bottles_per_arrival)
            ANaerobic_bottle_num = int(p.bcx_anaerobe_bottles_per_arrival)
            if aerobic_bottle_num >= 0 or ANaerobic_bottle_num >= 0:
                arrival_media = dict(arrival_media)
                if aerobic_bottle_num >= 0:
                    arrival_media["Aerobe_Blood_culture_bottles"] = aerobic_bottle_num
                if ANaerobic_bottle_num >= 0:
                    arrival_media["Anerobe_Blood_culture_bottles"] = ANaerobic_bottle_num
                arrival_media = {k: v for k, v in arrival_media.items() if v > 0}
                if not arrival_media:
                    raise ValueError(
                        f"Invalid BCx bottle override for {spec_id}: at least one bottle must be > 0 "
                        f"(got aerobe={aerobic_bottle_num}, anaerobe={ANaerobic_bottle_num})."
                    )
        bottles_allocated = yield from consume_media_inventory(env, inventory, tracker, spec_id, spec_type, arrival_media)
        if not bottles_allocated:
            tracker.log_event(spec_id, spec_type, EV.ABORTED, env.now)
            return

    # ---- 1c. accessioning -----------------------------------------------------------
    # Per Specimen REJECTION RATE ----- 
    # Modelling orders that are processed by accessioning (require labor), but then are mislabelled or other preanalytical issue
    is_preana_rejected = rng.py.random() < float(spec_cfg.get("rejection_percent", 0.0))
    
    yield from process_accessioning(env, spec_id, spec_type, spec_cfg, resources, tracker, spec_priority,
                                    arrival_time, routine_plating_store, accession_incoming_store, is_preana_rejected)
    if is_preana_rejected:
        return

    spec_priority = _downstream_priority(spec_priority, spec_cfg)

    # ---- 2. primary pathway ---------------------------------------------------------
    if is_blood_culture or is_body_fluid:
        path_ok = yield from _handle_blood_culture_path(
            env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker,
            spec_priority, priority_plating_store)
    else:
        path_ok = yield from _handle_direct_plating_path(
            env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker,
            spec_priority, plating_batcher)
    if not path_ok:
        return

    # ---- 4. tech review (after first incubation) ------------------------------------
    tech_resource = get_tech_bench(spec_type, resources)

was_reincubated = False
    positive_specimen = False
    n_reads_done = 0

    if is_blood_culture or is_body_fluid:
        # Bottle-based specimens were already gated by Bactec positivity
        with req_resource(tech_resource, spec_priority) as req:
            yield req
            note_processor(env, spec_id, spec_type, req, tech_resource)
            tracker.log_event(spec_id, spec_type, EV.TECH_REVIEW, env.now)
            override_range = resolve_time_range_override(
                spec_cfg, "tech_review_range", sim_minutes=env.now,
                default_range=spec_cfg.get("tech_review_range") or (p.min_tech_review_sub, p.max_tech_review_sub))
            min_time, max_time = override_range if override_range is not None else (p.min_tech_review_sub, p.max_tech_review_sub)
            yield env.timeout(rng.py.uniform(min_time, max_time))

        if is_blood_culture:
            with req_resource(resources["tech_blood"], spec_priority) as req:
                yield req
                tracker.log_event(spec_id, spec_type, EV.EVALUATE_BLOOD_SUBCULTURE, env.now)
                yield env.timeout(rng.py.uniform(p.min_subcultEval_time, p.max_subcultEval_time))
        positive_specimen = True
        n_reads_done = 1
    else:
        # Direct-plated specimens: automated WASP imaging runs continuously while incubated,
        # and techs perform scheduled reads at defined slots across Day 1, Day 2, Day 3+.
        sched = spec_cfg.get("plate_read_schedule", {"read_hours": [24], "read_weights": [1.0]})
        read_hours = list(sched.get("read_hours", [24]))
        cond_probs = _cond_pos_probs(spec_cfg)
        plated_at = env.now  # reference anchor after primary incubation; subsequent checkpoints measure from arrival
        uses_incubator = spec_cfg.get("primary_incubation", {}).get("incubator", True)

        for read_idx, target_hr in enumerate(read_hours):
            if read_idx > 0:
                was_reincubated = True
                target_time = arrival_time + float(target_hr) * 60.0
                next_slot = _next_read_time(max(env.now, target_time)) if p.scheduled_reads_enabled else max(env.now, target_time)
                hold_mins = max(0.0, next_slot - env.now)
                if hold_mins > 0:
                    if uses_incubator:
                        with resources["incubator"].request() as reinc_req:
                            yield reinc_req
                            tracker.log_event(spec_id, spec_type, EV.EXTENDED_REINCUBATION, env.now)
                            yield env.timeout(hold_mins)
                    else:
                        tracker.log_event(spec_id, spec_type, EV.EXTENDED_REINCUBATION, env.now)
                        yield env.timeout(hold_mins)

            # Tech review at scheduled read slot
            with req_resource(tech_resource, spec_priority) as req:
                yield req
                note_processor(env, spec_id, spec_type, req, tech_resource)
                tracker.log_event(spec_id, spec_type, EV.TECH_REVIEW, env.now)
                override_range = resolve_time_range_override(
                    spec_cfg, "tech_review_range", sim_minutes=env.now,
                    default_range=spec_cfg.get("tech_review_range") or (p.min_tech_review_sub, p.max_tech_review_sub))
                min_time, max_time = override_range if override_range is not None else (p.min_tech_review_sub, p.max_tech_review_sub)
                yield env.timeout(rng.py.uniform(min_time, max_time))
            n_reads_done += 1

            # Conditional coin flip for positivity at this scheduled read
            if rng.py.random() < cond_probs[read_idx]:
                positive_specimen = True
                break

        # Optional extended incubator hold (e.g., 14-day fungal/AFB/anaerobe hold on negative Tissue/Bone)
        if not positive_specimen:
            ext_frac = float(sched.get("extended_fraction", 0.0))
            if ext_frac > 0.0 and rng.py.random() < ext_frac:
                ext_lo, ext_hi = sched.get("extended_hours", (0, 0))
                ext_target = arrival_time + rng.py.uniform(float(ext_lo), float(ext_hi)) * 60.0
                ext_slot = _next_read_time(max(env.now, ext_target)) if p.scheduled_reads_enabled else max(env.now, ext_target)
                ext_hold = max(0.0, ext_slot - env.now)
                if ext_hold > 0:
                    if uses_incubator:
                        with resources["incubator"].request() as ext_req:
                            yield ext_req
                            tracker.log_event(spec_id, spec_type, EV.EXTENDED_REINCUBATION, env.now)
                            yield env.timeout(ext_hold)
                    else:
                        tracker.log_event(spec_id, spec_type, EV.EXTENDED_REINCUBATION, env.now)
                        yield env.timeout(ext_hold)
                with req_resource(tech_resource, spec_priority) as req:
                    yield req
                    tracker.log_event(spec_id, spec_type, EV.TECH_REVIEW, env.now)
                    yield env.timeout(rng.py.uniform(p.min_tech_review_sub, p.max_tech_review_sub))

    if not positive_specimen:
        tracker.log_event(spec_id, spec_type, EV.NO_SIGNIFICANT_GROWTH, env.now)
        yield from _finish(env, spec_id, spec_type, spec_cfg, rng, resources, tracker, spec_priority)
        return


    with req_resource(tech_resource, spec_priority) as req:
        yield req
        note_processor(env, spec_id, spec_type, req, tech_resource)      # remember who read this plate: the same tech runs its bench tests
        tracker.log_event(spec_id, spec_type, EV.TECH_REVIEW, env.now)
        override_range = resolve_time_range_override(
            spec_cfg, "tech_review_range", sim_minutes=env.now,
            default_range=spec_cfg.get("tech_review_range") or (p.min_tech_review_sub, p.max_tech_review_sub))
        min_time, max_time = override_range if override_range is not None else (p.min_tech_review_sub, p.max_tech_review_sub)
        yield env.timeout(rng.py.uniform(min_time, max_time))

    # 4B. stochastic re-incubation
    was_reincubated = rng.py.random() < p.reincubation_percent
    if was_reincubated:
        with resources["incubator"].request() as reinc_req:
            yield reinc_req
            tracker.log_event(spec_id, spec_type, EV.EXTENDED_REINCUBATION, env.now)
            yield env.timeout(rng.py.uniform(p.min_reincubate_time * 60, p.max_reincubate_time * 60))

    # ---- 6a. day-2 outcome + repeat workup ------------------------------------------
    if is_blood_culture:
        with req_resource(resources["tech_blood"], spec_priority) as req:
            yield req
            tracker.log_event(spec_id, spec_type, EV.EVALUATE_BLOOD_SUBCULTURE, env.now)
            yield env.timeout(rng.py.uniform(p.min_subcultEval_time, p.max_subcultEval_time))

    # Bottle-based specimens were already gated by Bactec positivity: do NOT roll again.
    if is_blood_culture or is_body_fluid:
        positive_specimen = True
    else:
        pos_rate = spec_cfg.get("positivity_rate")
        positive_specimen = rng.py.random() < pos_rate

    if not positive_specimen:
        tracker.log_event(spec_id, spec_type, EV.NO_SIGNIFICANT_GROWTH, env.now)
        yield from _finish(env, spec_id, spec_type, spec_cfg, rng, resources, tracker, spec_priority)   # negatives count toward TAT
        return

    isolates = get_isolates(env, spec_id, spec_type,
                            lambda r: _sample_num_colonies(spec_cfg, PyRng(r), is_blood_culture))
    num_colonies = isolates.n
    isolates.start_plate(plate_incubations(spec_cfg, was_reincubated))     # v6: incubations this plate has had at the read
    parallel_bench = []
    bench_now, bench_later = split_jobs(plan_biochem(env, spec_id, spec_type, spec_cfg, 'presumptive', isolates), isolates)
    # first plate, not incubated twice -> the tech who read it runs the tests now, before any subculture
    _ok, _procs = yield from run_biochem_jobs(env, spec_id, spec_type, spec_cfg, resources, tracker, spec_priority,
                                              'presumptive', isolates, bench_now)
    parallel_bench += _procs
    if not _ok:
        yield from _finish(env, spec_id, spec_type, spec_cfg, rng, resources, tracker, spec_priority, positive=False)
        return
    if num_colonies >= 4:
        tracker.log_event(spec_id, spec_type, EV.MIXED_FLORA, env.now)

    needs_workup, batch_size = _sample_repeat_workup_profile(spec_cfg, rng, num_colonies)
    # _tkey = 'tech_blood' if is_blood_culture else 'tech_routine'

    # Modified above code 12/10/26 ---->
    # _tkey = 'tech_blood' if is_blood_culture else 'tech_routine'
    spec_priority = DAY2_WORKUP_PRIORITY
    is_urine_culture = flags["is_urine_culture"]
    is_stool_culture = flags["is_stool_culture"]
    _deferred_state = {'closed': False}

    def _workup_tech_selector():
        return _get_workup_tech(resources, spec_type, is_blood_culture, is_body_fluid,
                                is_urine_culture, is_stool_culture)

    def _workup_bench_key():
        if is_blood_culture:
            return "tech_blood"
        if is_urine_culture:
            return "tech_urine"
        if is_stool_culture:
            return "tech_stool"
        if resources["tech_new"].count < resources["tech_new"].capacity:
            return "tech_new"
        return "tech_routine"

    def _after_first_subculture():
        isolates.start_plate(1); isolates.sub_no = 2
        ok2, pr = yield from run_biochem_jobs(env, spec_id, spec_type, spec_cfg, resources, tracker,
                                              DAY2_BIOCHEM_MALDI_PRIORITY, 'presumptive', isolates,
                                              bench_later, bench_key=_workup_bench_key())
        parallel_bench.extend(pr)
        _deferred_state['closed'] = not ok2

    if not needs_workup and bench_later:
        ok = yield from _perform_repeat_workup_batch(
            env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker,
            DAY2_WORKUP_PRIORITY, _workup_tech_selector, max(1, min(num_colonies, len(isolates.isolates))))
        if not ok:
            tracker.log_event(spec_id, spec_type, EV.ABORTED, env.now); return
        yield from _after_first_subculture()
    elif not needs_workup:
        tracker.log_event(spec_id, spec_type, EV.POSITIVE_NO_WORKUP, env.now)
    else:
        ok = yield from _run_workup_rounds(
            env, spec_id, spec_type, spec_cfg, rng, resources, inventory, tracker, DAY2_WORKUP_PRIORITY,
            tech_key=_workup_tech_selector,
            batch_size=batch_size,
            max_rounds=p.max_subculture_limit_blood if is_blood_culture else p.max_subculture_limit_other,
            with_biochem=not is_blood_culture,
            after_first=_after_first_subculture if bench_later else None)
        if not ok:
            tracker.log_event(spec_id, spec_type, EV.ABORTED, env.now)
            return
        if batch_size > 1:
            tracker.log_event(spec_id, spec_type, EV.multi_organism_parallel(batch_size), env.now)

    # ---- 6a-2. (v6) presumptive bench tests already ran: at the read (first plate) or after the first subculture ----
    if _deferred_state['closed']:
        yield from _finish(env, spec_id, spec_type, spec_cfg, rng, resources, tracker, spec_priority, positive=False)   # closed: no MALDI/AST
        return

    # ---- 6b/6c. identification and AST, driven by the isolates actually present -----
    # Old logic: two independent per-specimen coin flips (MALDI 70%, Phoenix 40%) regardless of
    # how many organisms grew, and AST could happen with no ID. Now:
    #   isolates identified ~ Binomial(min(n_organisms, cap), maldi_testing_percent)
    #   isolates sent to AST ~ Binomial(isolates identified, Phoenix_test_percent)
    # `maldi_testing_percent` is therefore P(isolate is identified by MALDI | positive specimen) and
    # `Phoenix_test_percent` is P(AST | identified isolate). Re-estimate both from the LIS on that basis.
    # TSI (and any other parallel bench test) starts now and runs alongside MALDI/AST; joined before the final read
    maldi_rate = rate_for(isolates, spec_cfg, _rate(spec_cfg, "maldi_testing_percent"), "multi_isolate_maldi_rate")
    maldi_set = isolates.select("maldi", maldi_rate, limit=p.max_isolates_identified)   # each isolate: at most ONE MALDI
    n_identified = len(maldi_set)

    if n_identified > 0:
        # NOTE: process_maldi_testing has no isolate-count argument, so it runs once per specimen.
        # Add an n_isolates parameter there if prep/run time should scale with n_identified.
        # yield from process_maldi_testing(env, spec_id, spec_type, resources, tracker, spec_priority)
        
        # NOTE: Pass n_identified to scale MALDI prep and run times
        yield from process_maldi_testing(
            env, spec_id, spec_type, resources, tracker, DAY2_BIOCHEM_MALDI_PRIORITY, n_isolates = n_identified
        )
        


    if n_identified > 0:      # post-ID bench tests (PBP2a lateral flow, E. coli latex) before AST
        yield from process_biochem_phase(env, spec_id, spec_type, spec_cfg, resources, tracker, 
                                         DAY2_BIOCHEM_MALDI_PRIORITY, # all day 2+ isolates have equal priority
                                         "post_id", isolates)

    phoenix_rate = rate_for(isolates, spec_cfg, _rate(spec_cfg, "Phoenix_test_percent"), "multi_isolate_ast_rate")
    n_ast = len(isolates.select("ast", phoenix_rate, among=maldi_set))                # only identified isolates, at most ONE AST each
    if n_ast > 0:
        yield from process_phoenix_testing(env, spec_id, spec_type, resources, tracker, DAY2_BIOCHEM_MALDI_PRIORITY, n_ast)

    yield from join_parallel(env, parallel_bench)        # TSI etc. must be read before the final report

    # ---- 10. complete ---------------------------------------------------------------
    yield from _finish(env, spec_id, spec_type, spec_cfg, rng, resources, tracker, spec_priority, positive=True, n_ast=n_ast)
