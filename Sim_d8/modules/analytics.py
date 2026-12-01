# analytics.py
from typing import Dict

import pandas as pd
import numpy as np

from params_config import event_name as EV

# ==================================================================================
# == Helper Function to extract the specific metrics of each run  ++++++============
# ==================================================================================
def extract_run_stochastic_metrics(df_raw: pd.DataFrame, total_specimens: int) -> Dict[str, float]:
    """Calculates observed stochastic parameters for a single simulation run."""
    if df_raw.empty:
        return {
            "param_BCx_positivity": 0.0,
            "param_BdyFluid_positivity": 0.0,
            "param_rejection_percent": 0.0,
            "PreAnalytic_rejection_percent": 0.0
        }

    # 1. Calculate observed rejection rate
    rejections = df_raw["Stage"].astype(str).str.startswith(EV.REJECTED_PREFIX).sum() if "Stage" in df_raw.columns else 0
    rejection_rate = rejections / total_specimens if total_specimens > 0 else 0.0

    arrived_specimens = (df_raw["Stage"].astype(str).str.startswith(EV.ARRIVED).sum() if "Stage" in df_raw.columns  else 0)
    pre_ana_rejections = df_raw["Stage"].astype(str).str.startswith(EV.REJECTED_PREANA).sum() if "Stage" in df_raw.columns else 0
    rejection_rate_PreAna = pre_ana_rejections / arrived_specimens if arrived_specimens > 0 else 0.0

    # 2. Calculate observed Blood Culture positivity rate
    bcx_events = df_raw[df_raw["Stage"].isin([EV.BACTEC_POSITIVE, EV.BACTEC_NEGATIVE])] if "Stage" in df_raw.columns else pd.DataFrame()
    
    total_bcx = len(bcx_events)
    pos_bcx = (bcx_events["Stage"] == EV.BACTEC_POSITIVE).sum() if total_bcx > 0 else 0
    bcx_positivity_rate = pos_bcx / total_bcx if total_bcx > 0 else 0.0

    return {
        "param_BCx_positivity": bcx_positivity_rate,
        "param_rejection_percent": rejection_rate,
        "PreAnalytic_rejection_percent": rejection_rate_PreAna
    }



def export_ai_training_dataset(df_raw, df_state, tracker):
    """
    Pivots raw simulation logs into a daily ML feature matrix 
    for training demand forecasters or establishing AI safety-stock constraints.
    """
    if df_raw.empty:
        return pd.DataFrame()

    # 1. Aggregate daily specimen arrival counts by type
    df_raw["Day"] = (df_raw["Minute"] // 1440).astype(int)
    
    daily_arrivals = df_raw[df_raw["Stage"].astype(str).str.startswith(EV.ARRIVED)].groupby(
        ["Day", "Type"]
    ).size().unstack(fill_value=0)
    
    daily_arrivals.columns = [f"arrivals_{col.lower()}" for col in daily_arrivals.columns]

    # 2. Extract media usage per day
    media_logs = []
    for log in tracker.logs:
        if "Media_Used" in log:
            media_logs.append({
                "Day": int(log["Minute"] // 1440),
                "Media": log["Media_Used"],
                "Qty": log.get("Qty", 1)
            })
            
    df_media = pd.DataFrame(media_logs)
    if not df_media.empty:
        daily_media = df_media.groupby(["Day", "Media"])["Qty"].sum().unstack(fill_value=0)
        daily_media.columns = [f"usage_{col.lower()}" for col in daily_media.columns]
    else:
        daily_media = pd.DataFrame()

    # 3. Aggregate daily bottleneck & queue metrics from state logs
    if not df_state.empty:
        daily_queues = df_state.groupby("Day").agg(
            avg_plating_queue=("Plating_Queue_Length", "mean"),
            max_plating_queue=("Plating_Queue_Length", "max"),
            avg_active_specimens=("Active_Specimens_In_Lab", "mean")
        )
    else:
        daily_queues = pd.DataFrame()

    # 4. Merge features into a unified daily dataset
    ml_dataset = daily_arrivals.join(daily_media, how="outer").join(daily_queues, how="outer").fillna(0)
    
    # 5. Add calendar/day-of-week feature (0 = Day 1 / Mon, 5 & 6 = Weekend)
    ml_dataset.reset_index(inplace=True)
    ml_dataset["day_of_week"] = ml_dataset["Day"] % 7
    ml_dataset["is_weekend"] = ml_dataset["day_of_week"].isin([5, 6]).astype(int)

    return ml_dataset