import random

# Dictionaries
from params_config.specimen_config_d3 import SPECIMEN_TYPES
from modules.specimen_process_d5 import specimen_process
import params_config.params_d3 as p
from modules.scenario_volume import apply_volume_scenario

# ---------------------------------------------------------------------------
# Helper function to extract correct 24-hour weight vector regardless of configuration format
# ---------------------------------------------------------------------------
def get_current_hourly_weights(raw_weights, sim_minute):
    """
    Extracts a 24-element weight array from raw_weights based on current simulation time.
    Handles:
      - Dict format: {"weekday": [...], "weekend": [...]}
      - Flat 24-element list: [...]
      - Single-element nested list: [[...]]
    """
    if isinstance(raw_weights, dict):
        total_hours = int(sim_minute // 60)
        day_of_week = (total_hours // 24) % 7  # Days 0-4 = Weekday, Days 5-6 = Weekend
        key = "weekend" if day_of_week >= 5 else "weekday"
        return raw_weights[key]
    elif isinstance(raw_weights, list):
        if len(raw_weights) == 1 and isinstance(raw_weights[0], list):
            return raw_weights[0]
        return raw_weights
    else:
        return [1.0 / 24.0] * 24

def _is_weekend(sim_minute):
    day_of_week = (int(sim_minute // 60) // 24) % 7  # Days 0-4 = Weekday, Days 5-6 = Weekend
    return day_of_week >= 5

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# def nhpp_next_arrival_delta(current_minute, raw_weights, daily_volume_mean):
#     """
#     Lewis-Shedler Thinning Algorithm for non-homogeneous Poisson processes (nhpp).
#     Generates proper inter-arrival gaps in MINUTES.
#     """
#     hourly_weights = get_current_hourly_weights(raw_weights, current_minute)

#     total_w = sum(hourly_weights) if sum(hourly_weights) > 0 else 1.0
#     norm_weights = [w / total_w for w in hourly_weights]
    
#     # Peak arrival rate in arrivals PER MINUTE
#     peak_weight = max(norm_weights)
#     max_rate = (daily_volume_mean * peak_weight) / 60.0  # arrivals/min
    
#     if max_rate <= 0:
#         return 60.0  # Safe default fallback
        
#     t_elapsed = 0.0
#     sim_time = current_minute
    
#     while True:
#         # 1. Sample candidate gap using peak rate
#         dt = random.expovariate(max_rate)
#         t_elapsed += dt
#         sim_time += dt

#         # 2. Re-evaluate weights if simulation crosses midnight or weekend threshold
#         active_weights = get_current_hourly_weights(raw_weights, sim_time)
#         active_total_w = sum(active_weights) if sum(active_weights) > 0 else 1.0
#         active_norm = [w / active_total_w for w in active_weights]
        
#         # 3. Determine current hour of day
#         hour_of_day = int((sim_time % 1440) // 60)
        
#         # 4. Calculate actual arrival rate for this hour
#         actual_rate = (daily_volume_mean * active_norm[hour_of_day]) / 60.0
        
#         # 4. Thinning acceptance test
#         if random.random() <= (actual_rate / max_rate):
#             return t_elapsed  # Return true accumulated time delta in minutes

def nhpp_next_arrival_delta(current_minute, raw_weights, weekday_daily_vol, weekend_daily_vol):
    """
    Lewis-Shedler Thinning Algorithm for non-homogeneous Poisson processes (nhpp)
    with separate weekday vs. weekend daily arrival volumes and hourly shapes.
    """
    w_wd = get_current_hourly_weights(raw_weights, 0.0)         # weekday 24h weights
    w_we = get_current_hourly_weights(raw_weights, 5 * 1440.0)  # weekend 24h weights

    norm_wd = [w / sum(w_wd) for w in w_wd] if sum(w_wd) > 0 else [1.0 / 24.0] * 24
    norm_we = [w / sum(w_we) for w in w_we] if sum(w_we) > 0 else [1.0 / 24.0] * 24

    # Upper-bound arrival rate across both weekday and weekend peak hours
    max_rate = max(
        (weekday_daily_vol * max(norm_wd)) / 60.0,
        (weekend_daily_vol * max(norm_we)) / 60.0,
    )
    if max_rate <= 0:
        return 60.0

    t_elapsed = 0.0
    sim_time = current_minute

    while True:
        dt = random.expovariate(max_rate)
        t_elapsed += dt
        sim_time += dt

        hour_of_day = int((sim_time % 1440) // 60)
        if _is_weekend(sim_time):
            actual_rate = (weekend_daily_vol * norm_we[hour_of_day]) / 60.0
        else:
            actual_rate = (weekday_daily_vol * norm_wd[hour_of_day]) / 60.0

        if random.random() <= (actual_rate / max_rate):
            return t_elapsed


# ---------------------------------------------------------------------------
# --- Generate the Specimens -----------------------------------------
# ---------------------------------------------------------------------------
# def specimen_generator(env, full_id, spec_type, resources, inventory, tracker, active_counter, plating_batcher):
def specimen_generator(env, full_id, spec_type, resources, inventory, tracker, active_counter, plating_batcher, 
                       routine_plating_store, priority_plating_store, accession_incoming_store):
    spec_id = 0
    spec_cfg = SPECIMEN_TYPES[spec_type]
    raw_weights = spec_cfg["hourly_arrival_weights"]
    # base_daily_vol = apply_volume_scenario(spec_type, spec_cfg["daily_volume_mean"], getattr(p, "scenario_volume_json", ""))
    
    base_wd_vol = apply_volume_scenario(spec_type, spec_cfg.get("weekday_daily_volume_mean", spec_cfg["daily_volume_mean"]), getattr(p, "scenario_volume_json", ""))
    base_we_vol = apply_volume_scenario(spec_type, spec_cfg.get("weekend_daily_volume_mean", spec_cfg["daily_volume_mean"]), getattr(p, "scenario_volume_json", ""))

    # Assuming that Order_rejection_percent of specimens are ordered, but then never actually make it to the lab
    # This is due to mis order, bad collection, etc. 
    # They would NOT BE ACCESSIONED (so would not be in our database)
    # To account for these ----> Inflate order generation so that after p.Order_rejection_percent (e.g. 2%) drop out before reaching the lab,
    # the remaining volume reaching accessioning equals the calibrated daily_volume_mean.
    order_rej = float(getattr(p, "Order_rejection_percent", 0.0) or 0.0)
    if not (0.0 <= order_rej < 1.0):
        raise ValueError(f"Order_rejection_percent must be in [0, 1), got {order_rej}")

    wd_daily_vol = base_wd_vol / (1.0 - order_rej)
    we_daily_vol = base_we_vol / (1.0 - order_rej)

    while True:
        # Calculate proper arrival gap
        time_to_next = nhpp_next_arrival_delta(env.now, raw_weights, wd_daily_vol, we_daily_vol)
        
        # 1. Wait for next specimen
        yield env.timeout(time_to_next)       
        
        # 2. Spawn specimen process
        spec_id += 1
        full_id = f"{spec_type}-{spec_id:05d}"   # was spec_type[:3]: URI-/TIS-/WOU-/RES- collided across types
        
        # env.process(specimen_process(
        #     env, full_id, spec_type, resources, inventory, tracker, 
        #     active_counter, plating_batcher
        # ))
        env.process(specimen_process(
            env, full_id, spec_type, resources, inventory, tracker, 
            active_counter, 
            routine_plating_store, priority_plating_store, accession_incoming_store, 
            plating_batcher
        ))
