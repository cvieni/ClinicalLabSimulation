import os
import json
import numpy as np

from params_config.specimen_config_helperfunctions import (
    get_param, get_accession_config, create_fallback_accession_config,
    extract_lognormal_config, get_shift_label_for_hour, get_shift_label_for_time,
    resolve_specimen_tuning_value, resolve_time_range_override, normalize_specimen_key,
    apply_specimen_shift_tuning, clear_specimen_shift_tuning
    )


# ==============================================================================
# Load calibrated parameters from ARUP data
# ==============================================================================
file_dir = os.path.dirname(os.path.abspath(__file__))
# print("file_dir = ", file_dir)

# Sim root directory
PROJECT_ROOT = os.path.dirname(file_dir)
# print("PROJECT_ROOT = ", PROJECT_ROOT)

# Directory with ARUP_data (one above project root)
PARENT_DIR = os.path.dirname(PROJECT_ROOT)
# print("PARENT_DIR = ", PARENT_DIR)

# ---- Probability curves from LIS ----
json_year = 2025

# Option A: If SpecimenCurveJsons is at the root of your drive (/SpecimenCurveJsons/...)
# Option B: If SpecimenCurveJsons is inside your project root (Sim_d8/SpecimenCurveJsons/...)
_json_candidates = [
    os.path.join("/SpecimenCurveJsons", f"json_clned_data_{json_year}"),
    os.path.join(PROJECT_ROOT, "SpecimenCurveJsons", f"json_clned_data_{json_year}"),
    os.path.join(PARENT_DIR, "ARUP_data", f"json_clned_data_{json_year}"),
]

json_path = os.path.join(PROJECT_ROOT, "SpecimenCurveJsons", f"json_clned_data_{json_year}")
# print("json_path = ", json_path)


json_dir = next((p for p in _json_candidates if os.path.isdir(p)), None)

# if json_dir is not None:
    # print("json_dir = ", json_path)
    
if json_dir is None:
    raise FileNotFoundError(
        "Could not find specimen JSON directory. Checked:\n"
        + "\n".join(_json_candidates)
    )
# ---- Probability curves from LIS ----


# ---------------------------------
# JSON load
# ---------------------------------

# Map of variable name / label -> JSON filename
configs_to_load = {
    # Automated Reader speciments ------
    "BloodCult": f"BCx_{json_year}_calibrated_params.json",
    "BodyFluid": f"BodyFluid_{json_year}_calibrated_params.json",

    # Manual Plating specimens ------------
    "Bone": f"Bone_{json_year}_calibrated_params.json",
    "Urine_Inv": f"InvUrine_{json_year}_calibrated_params.json",
    "Urine_NonInv": f"NonInv_Urine_{json_year}_calibrated_params.json",
    "Resp_NonCF": f"Respiratory_NonCF_{json_year}_calibrated_params.json",
    "Resp_CF": f"Respiratory_CF_{json_year}_calibrated_params.json",
    # "Stool": f"Stool_{json_year}_calibrated_params.json",
    "Tissue_genital": f"Tiss_genital_{json_year}_calibrated_params.json",
    "Tissue_FNA": f"Tiss_FNA_{json_year}_calibrated_params.json",
    "Tissue_other": f"TissueCleaned_{json_year}_calibrated_params.json",
    "Wound_genital": f"Wound_genital_{json_year}_calibrated_params.json",
    "Wound_other": f"Wound_Cleaned_{json_year}_calibrated_params.json",

    "Stool_Ecoli": f"Stool_Ecoli_{json_year}_calibrated_params.json",
    "Stool_Campy": f"Stool_Campy_{json_year}_calibrated_params.json",
    "Stool_Vibrio": f"Stool_Vibrio_{json_year}_calibrated_params.json",
    "Stool_Yersinia": f"Stool_Yersinia_{json_year}_calibrated_params.json",
}

loaded_data = {}

for specimen_key, filename in configs_to_load.items():
    json_path = os.path.join(json_dir, filename)
    
    if os.path.exists(json_path):
        with open(json_path, "r") as f:
            loaded_data[specimen_key] = json.load(f)
    else:
        print(f"Config.py: ERROR - Required JSON for {specimen_key} not found at {json_path}")
        loaded_data[specimen_key] = {}



# ---------------------------------
# Explicit tuning matrix for the tail-driven routes we are calibrating
# ---------------------------------
# These values are intentionally specific to specimen type + shift. They are not silent
# defaults and should be reviewed and updated in this file whenever tuning changes.
SPECIMEN_TUNING_MATRIX = {
    "Tissue": {
        "Day": {
            "avg_incubation_time_Other": 24.0,
            "std_incubation_time_Other": 8.0,
            "tech_review_range": {"min": 2.0, "max": 5.0},
            "pre_accession_hold_multiplier": 1.1,
        },
        "Evening": {
            "avg_incubation_time_Other": 20.0,
            "std_incubation_time_Other": 8.0,
            "tech_review_range": {"min": 5.0, "max": 10.0},
            "pre_accession_hold_multiplier": 1.45,
        },
        "Night": {
            "avg_incubation_time_Other": 18.0,
            "tech_review_range": {"min": 5.0, "max": 9.0},
            "pre_accession_hold_multiplier": 1.2,
        },
    },
    "Bone_Cx": {
        "Day": {
            "avg_incubation_time_Other": 28.0,
            "std_incubation_time_Other": 10.0,
            "tech_review_range": {"min": 3.0, "max": 5.0},
            "pre_accession_hold_multiplier": 1.15,
        },
        "Evening": {
            "avg_incubation_time_Other": 18.0,
            "std_incubation_time_Other": 8.0,
            "tech_review_range": {"min": 5.0, "max": 10.0},
            "pre_accession_hold_multiplier": 1.5,
        },
    },
    "BodyFluid": {
        "Day": {
            "avg_incubation_time_Other": 16.0,
            "incubation_1_time_std": 8.0,
            "tech_review_range": {"min": 3.5, "max": 7.0},
            "pre_accession_hold_multiplier": 1.0,
        },
        "Evening": {
            "avg_incubation_time_Other": 18.0,
            "tech_review_range": {"min": 4.0, "max": 8.0},
            "pre_accession_hold_multiplier": 1.25,
        },
        "Night": {
            "avg_incubation_time_Other": 17.0,
            "tech_review_range": {"min": 4.0, "max": 8.0},
            "pre_accession_hold_multiplier": 1.2,
        },
    },
    "Wound": {
        "Day": {
            "avg_incubation_time_Other": 16.0,
            "tech_review_range": {"min": 4.0, "max": 8.0},
            "pre_accession_hold_multiplier": 1.1,
        },
        "Evening": {
            "avg_incubation_time_Other": 18.0,
            "tech_review_range": {"min": 5.0, "max": 10.0},
            "pre_accession_hold_multiplier": 1.35,
        },
        "Night": {
            "avg_incubation_time_Other": 16.0,
            "tech_review_range": {"min": 4.0, "max": 8.0},
            "pre_accession_hold_multiplier": 1.15,
        },
    },
    "FNA_Tissue": {
        "Day": {
            "avg_incubation_time_Other": 16.0,
            "tech_review_range": {"min": 4.0, "max": 8.0},
            "pre_accession_hold_multiplier": 1.1,
        },
        "Evening": {
            "avg_incubation_time_Other": 18.0,
            "tech_review_range": {"min": 5.0, "max": 10.0},
            "pre_accession_hold_multiplier": 1.25,
        },
    },
}

# ---------------------------------
# Define Configuration
# ---------------------------------

# most speciemsn I set to 0.1 to 5.0 mins originally. lowering to 4min
typical_max_plating_time = 4.0

SPECIMEN_TYPES = {
    # ------------------------------------------
    # Blood Cultures ---------------------------
    "BCx": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1},
        "daily_volume_mean": get_param("BloodCult", "daily_volume_mean"),

        # Bcx has 2 large spikes in the TTP which I talked to Dr. Fisher about and seem to be due to the machine/lab process rather than real. So instead nick suggested just using the log normal distribution
        # "ttp_config": loaded_data["BloodCult"].get("ttp_config", {}),
        "ttp_config": extract_lognormal_config(
                    loaded_data,
                    specimen_key="BloodCult",
                    config_key="ttp_config",
                ),

        # Consume 1 blood culture bottle upon arrival to the lab -------
        "arrival_media_req": {"Aerobe_Blood_culture_bottles": 1, "Anerobe_Blood_culture_bottles": 1,},
        "accession_time_config": get_accession_config("BloodCult"),
        "accession_touch_time_min": 0.25,  # 15 seconds
        "accession_touch_time_max": 1.0,  # 45 seconds
        "cancel_rate_percent": loaded_data["BloodCult"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "plating_time_range": (0.0, 0.0),
        "tech_review_range": (2.0, 4.0), 
        "positivity_rate": 0.12,
        "hourly_arrival_weights": {
            "weekday": get_param("BloodCult", "hourly_weights_weekday"),
            "weekend": get_param("BloodCult", "hourly_weights_weekend"),          
        },
        "initial_vol": 100 
    },
    # ------------------------------------------
    # Per SOP: MICRO-PLATING-032A ---------------------------
    # Body Fluid: Test 0060108
    "BodyFluid": {
        "media_req": {"Chocolate_Agar": 1, "Blood_Agar": 1, "MacConkey": 1, "CNA_Agar": 1},
        "daily_volume_mean": get_param("BodyFluid", "daily_volume_mean"),
        "ttp_config": loaded_data["BodyFluid"].get("ttp_config", {}),
        "arrival_media_req": {"Aerobe_Blood_culture_bottles": 1,},
        "accession_time_config": get_accession_config("BodyFluid"),
        "accession_touch_time_min": 0.25,
        "accession_touch_time_max": 2.0,
        "cancel_rate_percent": loaded_data["BodyFluid"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "plating_time_range": (0.0, 0.0),
        "tech_review_range": (2.0, 4.0), 
        "positivity_rate": 0.14,
        "hourly_arrival_weights": {
            "weekday": get_param("BodyFluid", "hourly_weights_weekday"),
            "weekend": get_param("BodyFluid", "hourly_weights_weekend"),          
        },
        "initial_vol": 100 
    },
    # ------------------------------------------
    # ------------------------------------------
    
    # ------------------------------------------
    # Per SOP: MICRO-PROC-045 ---------------------------
    # Test Directory: Test 0060103
    "Bone_Cx": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1, "GN_Broth": 1},    
        "plating_time_range": (0.1, typical_max_plating_time),         
        "tech_review_range": (2.0, 4.0),  
        "positivity_rate": 0.24,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Bone", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Bone"),
        "accession_touch_time_min": 1.0,
        "accession_touch_time_max": 5.0,
        "cancel_rate_percent": loaded_data["Bone"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Bone", "hourly_weights_weekday"),
            "weekend": get_param("Bone", "hourly_weights_weekend"),          
        },
    },
    # Per SOP: MICRO-PROC-045 ---------------------------
    # ------------------------------------------

    "Urine_Invasive": {
        "media_req": {"ChromeAgar": 1, "Blood_Agar": 2},
        "daily_volume_mean": get_param("Urine_Inv", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Urine_Inv"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 2.5,
        "positivity_rate": 0.25,
        "cancel_rate_percent": loaded_data["Urine_Inv"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "plating_time_range": (0.1, typical_max_plating_time),
        "tech_review_range": (1.0, 3.0), 
        # Arrival probability weights across 24 hours (Surges at 09:00 and 15:00)
        "hourly_arrival_weights": {
            "weekday": get_param("Urine_Inv", "hourly_weights_weekday"),
            "weekend": get_param("Urine_Inv", "hourly_weights_weekend"),          
        },
        "initial_vol": 100
    },
    "Urine_NonInvasive": {
        "media_req": {"ChromeAgar": 1, "Blood_Agar": 1},
        "plating_time_range": (0.1, typical_max_plating_time),
        "tech_review_range": (1.0, 3.0), 
        "positivity_rate": 0.5,
        "daily_volume_mean": get_param("Urine_NonInv", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Urine_NonInv"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 2.5,
        "cancel_rate_percent": loaded_data["Urine_NonInv"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Urine_NonInv", "hourly_weights_weekday"),
            "weekend": get_param("Urine_NonInv", "hourly_weights_weekend"),          
        },
        "initial_vol": 100 
    },
    
    # ------------------------------------------
    # ------------------------------------------
    # ------------------------------------------
    # Per SOP: MICRO-PLATING-001A ---------------------------
    # Test Directory: Test 0060122
    "Respiratory": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1},
        "plating_time_range": (0.1, typical_max_plating_time),        
        "tech_review_range": (2.0, 4.0), 
        "positivity_rate": 0.2,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Resp_NonCF", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Resp_NonCF"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 3.0,
        "cancel_rate_percent": loaded_data["Resp_NonCF"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Resp_NonCF", "hourly_weights_weekday"),
            "weekend": get_param("Resp_NonCF", "hourly_weights_weekend"),          
        },
    },
    # BACT-PLATING-048A.pptxAug122026021806.pdf
    # BCSA == Burkholderia cepacia Selective Agar
    # Test Directory: Test 0060130 (CF culture)
    "Resp_CystFibrosis": {
        "media_req": {"Chocolate_Agar": 1, "Blood_Agar": 1, "MacConkey": 1, "CNA_Agar": 1, "BCSA_Agar": 1},
        "plating_time_range": (0.1, typical_max_plating_time),        
        "tech_review_range": (2.0, 4.0), 
        "positivity_rate": 0.2,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Resp_CF", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Resp_CF"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 3.0,
        "cancel_rate_percent": loaded_data["Resp_CF"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Resp_CF", "hourly_weights_weekday"),
            "weekend": get_param("Resp_CF", "hourly_weights_weekend"),          
        },
    },


    # ------------------------------------------
    # ------------------------------------------
    # ------------------------------------------
    # Per SOP: MICRO-PLATING-034A---------------------------
    # Test Directory: Test 0060132
    "Wound": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1},
        "plating_time_range": (0.1, typical_max_plating_time),         
        "tech_review_range": (2.0, 5.0), 
        "positivity_rate": 0.15,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Wound_other", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Wound_other"),
        "accession_touch_time_min": 1.5,
        "accession_touch_time_max": 6.0,
        "cancel_rate_percent": loaded_data["Wound_other"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Wound_other", "hourly_weights_weekday"),
            "weekend": get_param("Wound_other", "hourly_weights_weekend"),          
        },
    },
    "Wound_Genital": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1, "ThayerMartin": 1},
        "plating_time_range": (0.1, typical_max_plating_time),               
        "tech_review_range": (2.0, 5.0), 
        "positivity_rate": 0.15,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Wound_genital", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Wound_genital"),
        "accession_touch_time_min": 1.0,
        "accession_touch_time_max": 6.0,
        "cancel_rate_percent": loaded_data["Wound_genital"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Wound_genital", "hourly_weights_weekday"),
            "weekend": get_param("Wound_genital", "hourly_weights_weekend"),          
        },
    },
    # Per SOP: MICRO-PLATING-034A---------------------------
    # ------------------------------------------

    # ------------------------------------------
    # Per SOP: MICRO-PLATING-092A ---------------------------
    # Test Directory: Test 0060127
    "Tissue": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1},
        "plating_time_range": (0.1, typical_max_plating_time),                
        "tech_review_range": (4.0, 10.0), #
        "positivity_rate": 0.15,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Tissue_other", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Tissue_other"),
        "accession_touch_time_min": 1.5,
        "accession_touch_time_max": 6.0,
        "cancel_rate_percent": loaded_data["Tissue_other"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Tissue_other", "hourly_weights_weekday"),
            "weekend": get_param("Tissue_other", "hourly_weights_weekend"),          
        },
    },
    "Tissue_genital": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "MTM":1, "CNA_Agar": 1}, 
        "plating_time_range": (0.1, typical_max_plating_time),            
        "tech_review_range": (4.0, 10.0), 
        "positivity_rate": 0.15,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Tissue_genital", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Tissue_genital"),
        "accession_touch_time_min": 1.0,
        "accession_touch_time_max": 6.0,
        "cancel_rate_percent": loaded_data["Tissue_genital"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Tissue_genital", "hourly_weights_weekday"),
            "weekend": get_param("Tissue_genital", "hourly_weights_weekend"),          
        },
    },
    # MICRO-PLATING-092B ---
    "Tissue_FNA": {
        "media_req": {"GN_Broth": 1, "Chocolate_Agar": 1, "Blood_Agar": 1},    
        "plating_time_range": (0.1, typical_max_plating_time),           
        "tech_review_range": (4.0, 10.0), #
        "positivity_rate": 0.15,
        "initial_vol": 100,
        "daily_volume_mean": get_param("Tissue_FNA", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Tissue_FNA"),
        "accession_touch_time_min": 1.0,
        "accession_touch_time_max": 4.0,
        "cancel_rate_percent": loaded_data["Tissue_FNA"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Tissue_FNA", "hourly_weights_weekday"),
            "weekend": get_param("Tissue_FNA", "hourly_weights_weekend"),          
        },
    },

    # ------------------------------------------
    # Per SOP: MICRO-PLATING-058A ---------------------------
    # Stool Culture, E. Coli, Test Directory: Test 0060134
    # Stool Culture, Campylobacter, Test Directory: Test 0060135
    # Stool Culture, Vibrio, Test Directory: Test 0060136
    # Stool Culture, Yersinia, Test Directory: Test 0060137

    # Update the STOOL config -----
    # Path 1: Stool
    # Path 2: Stool + Campy -> requires 72 hours before reading the campy plate
    # --	Stools (0060134; 0060135; 0060136; 0060137) -------------
    # 0060137 = Stool Culture Yersinia
    # 0060134 = E. coli shiga toxin
    # 0060135 = Campylobacter
    # 0060136 = Vibrio

    # For E. coli -> after MALDI -> perform E. coli latex agglutination biochemical
    # Plate from GN Broth gets at least 2 days even if no growth
    # All plates discarded at 2 days if no growth except for CVA

    # Vibrio culture requires TCBS agar - incubate 18 hours at 35C - swwep oxidase -> -> if positive TSI, if negative discard -> after TSI if K/A then phoenix and or Maldi
    # Yersinia culture -> incubate at room temperature (no incubator slot) -> examine MAC plate at 48 hours -> no biochemicals until after 48 hours -> if colonies present innoculate TSI and incubate at 37 + innoculate two MIO tubes
    # -> if rule out Y. pestis then do Oxidase, catalse, indole, and urease -> then perform Phoenix ID / AST -> confirm with MALDI or 16S sequencing


    # "Stool": {
    #     "media_req": {"Blood_Agar": 1, "MacConkey": 1, "HE_Agar": 1, "Campy_CVA": 1, "CT-SMAC": 1, "GN_Broth": 1},      
    #     "cancel_rate_percent":0.02,     
    #     "plating_time_range": (0.1, typical_max_plating_time),   
    #     "tech_review_range": (0.5, 4.0), 
    #     "initial_vol": 100,
    #     "daily_volume_mean": get_param("Stool", "daily_volume_mean"),
    #     "accession_time_config": get_accession_config("Stool"),
    #     "accession_touch_time_min": 0.5,
    #     "accession_touch_time_max": 3.0,
    #     "cancel_rate_percent": loaded_data["Stool"]["cancellation_metrics"]["lab_cancel_rate_pct"],
    #     "hourly_arrival_weights": {
    #         "weekday": get_param("Stool", "hourly_weights_weekday"),
    #         "weekend": get_param("Stool", "hourly_weights_weekend"),          
    #     },

    "Stool_Ecoli": {
        "media_req": {"Blood_Agar": 1, "MacConkey": 1, "HE_Agar": 1, "Campy_CVA": 1, "CT-SMAC": 1, "GN_Broth": 1},      
        "cancel_rate_percent":0.02,    
        "positivity_rate": 0.25,
        "plating_time_range": (0.1, typical_max_plating_time),   
        "tech_review_range": (0.5, 4.0), 
        "initial_vol": 100,
        "daily_volume_mean": get_param("Stool_Ecoli", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Stool_Ecoli"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 3.0,
        "cancel_rate_percent": loaded_data["Stool_Ecoli"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Stool_Ecoli", "hourly_weights_weekday"),
            "weekend": get_param("Stool_Ecoli", "hourly_weights_weekend"),          
        },
    },

    "Stool_Campy": {
        # "media_req": {"Blood_Agar": 1, "MacConkey": 1, "HE_Agar": 1, "Campy_CVA": 1, "CT-SMAC": 1, "GN_Broth": 1},      
        "media_req": {"Campy_CVA": 1},      
        "cancel_rate_percent":0.02,    
        "positivity_rate": 0.05,
        "plating_time_range": (0.1, typical_max_plating_time),   
        "tech_review_range": (0.5, 4.0), 
        "initial_vol": 100,
        "daily_volume_mean": get_param("Stool_Campy", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Stool_Campy"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 3.0,
        "cancel_rate_percent": loaded_data["Stool_Campy"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Stool_Campy", "hourly_weights_weekday"),
            "weekend": get_param("Stool_Campy", "hourly_weights_weekend"),          
        },
    },

    "Stool_Vibrio": {
        "media_req": {"Blood_Agar": 1, "MacConkey": 1, "TCBS": 1,},      
        "cancel_rate_percent":0.02,    
        "positivity_rate": 0.03,
        "plating_time_range": (0.1, typical_max_plating_time),   
        "tech_review_range": (0.5, 4.0), 
        "initial_vol": 100,
        "daily_volume_mean": get_param("Stool_Vibrio", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Stool_Vibrio"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 3.0,
        "cancel_rate_percent": loaded_data["Stool_Vibrio"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Stool_Vibrio", "hourly_weights_weekday"),
            "weekend": get_param("Stool_Vibrio", "hourly_weights_weekend"),          
        },
    },

    "Stool_Yersinia": {
        "media_req": {"MacConkey": 1},      
        "cancel_rate_percent":0.02,   
        "positivity_rate": 0.01,
        "plating_time_range": (0.1, typical_max_plating_time),   
        "tech_review_range": (0.5, 4.0), 
        "initial_vol": 100,
        "daily_volume_mean": get_param("Stool_Yersinia", "daily_volume_mean"),
        "accession_time_config": get_accession_config("Stool_Yersinia"),
        "accession_touch_time_min": 0.5,
        "accession_touch_time_max": 3.0,
        "cancel_rate_percent": loaded_data["Stool_Yersinia"]["cancellation_metrics"]["lab_cancel_rate_pct"],
        "hourly_arrival_weights": {
            "weekday": get_param("Stool_Yersinia", "hourly_weights_weekday"),
            "weekend": get_param("Stool_Yersinia", "hourly_weights_weekend"),          
        },
    },
}

# Attach the explicit tuning matrix to all specimen configs so the override layer is
# always discoverable and reviewable in one place.
for specimen_name, shifts in SPECIMEN_TUNING_MATRIX.items():
    if specimen_name not in SPECIMEN_TYPES:
        continue
    SPECIMEN_TYPES[specimen_name].setdefault("tuning_overrides", {})
    for shift_name, values in shifts.items():
        SPECIMEN_TYPES[specimen_name]["tuning_overrides"].setdefault(shift_name, {}).update(values)

stat_priority_cutoff = 4
accession_aging_minutes_per_rank = 15.0  # routine specimens gain 1 rank per this many minutes of waiting

# Specimen priority based off of SOP: MICRO-PROC-217 pg 4
SPEC_PRIORITY_MAP = {
    "whole_blood_bone_marrow": 1,   # Whole Blood & Bone Marrow (non-blood culture)
    "stat": 2,                      # Any specimen ordered as "STAT"
    "csf": 3,                       # CSF culture and Gram stain
    "positive_blood_culture": 4,    # Positive Routine Blood Culture bottles
    "surgical_fna": 5,              # Surgical specimens (bone, tissue) & FNAs
    "invasive_respiratory": 6,      # Invasive respiratory samples (BALs, bronchoscopy)
    "short_stability_unpreserved": 7, # Short stability unpreserved (e.g. unpreserved stool)
    "sterile_body_fluids_nonsurgical": 8, # Non-surgical sterile body fluids (drains)
    "tissues_nonsurgical": 9,       # Non-surgical tissues (punch biopsies)
    "tracheal_gastric_aspirates": 10, # Tracheal and gastric aspirates
    "anaerobic_transport": 11,      # Anaerobic cultures in transport systems
    "stain_cultures": 12,           # Wounds, abscesses, sputums
    "stool_in_transport": 13,       # Stools in transport media/frozen
    "urine": 14,                    # Urines
    "genital_ureaplasma_mycoplasma": 15, # Genital specimens for Ureaplasma/Mycoplasma
    "studies": 16,                  # Research/Study specimens
}


# Attach explicit overrides to SPECIMEN_TYPES
for specimen_name, shifts in SPECIMEN_TUNING_MATRIX.items():
    if specimen_name in SPECIMEN_TYPES:
        SPECIMEN_TYPES[specimen_name].setdefault("tuning_overrides", {})
        for shift_name, values in shifts.items():
            SPECIMEN_TYPES[specimen_name]["tuning_overrides"].setdefault(shift_name, {}).update(values)



# ---- paste at the END of params_config/specimen_config_d2.py (after SPEC_PRIORITY_MAP) ----
# priority_category: a key of SPEC_PRIORITY_MAP. These are MY GUESSES from the SOP list: review each line.
#  * Categories with rank <= stat_priority_cutoff (1-4) are treated as the STAT tier (no pre-accession hold), so none
#    of the type-level defaults below use them; STAT comes from stat_fraction instead.
#  
# This code maps the specimen type that I define from the LIS (i.e. BCx, bodyfluid, etc. in column 1)
# mapped to the SOP STAT priority list (column 2, i.e. surgical fna, stool_in_transport, etc.), 
# Specimen priority based off of SOP: MICRO-PROC-217 pg 4

PRIORITY_CATEGORY_BY_TYPE = {
    "BCx":               {"whole_blood_bone_marrow": 0.50, "positive_blood_culture": 0.50},
    "BodyFluid":         {"csf": 0.10, "sterile_body_fluids_nonsurgical": 0.90},
    "Bone_Cx":           {"whole_blood_bone_marrow": 1.0}, 
    "Tissue_FNA":        {"surgical_fna": 1.0},
    "Tissue":            {"tissues_nonsurgical": 0.6, "tracheal_gastric_aspirates": 0.1, "anaerobic_transport": 0.1, "invasive_respiratory": 0.2},
    "Tissue_genital":    {"tissues_nonsurgical": 0.6, "genital_ureaplasma_mycoplasma": 0.4},
    "Respiratory":       {"tracheal_gastric_aspirates": 0.4, "invasive_respiratory": 0.4, "stain_cultures": 0.2},                    
    "Resp_CystFibrosis": {"tracheal_gastric_aspirates": 0.4, "invasive_respiratory": 0.4,  "stain_cultures": 0.2}, 
    "Wound":             {"stain_cultures": 1.0},                    
    "Wound_Genital":     {"tissues_nonsurgical": 0.6, "genital_ureaplasma_mycoplasma": 0.4},
    # "Stool":             {"stool_in_transport": 0.8, "short_stability_unpreserved": 0.2},
    "Stool_Ecoli":       {"stool_in_transport": 0.8, "short_stability_unpreserved": 0.2},
    "Stool_Campy":       {"stool_in_transport": 0.4, "short_stability_unpreserved": 0.6},
    "Stool_Vibrio":      {"stool_in_transport": 0.5, "short_stability_unpreserved": 0.5},
    "Stool_Yersinia":    {"stool_in_transport": 0.7, "short_stability_unpreserved": 0.3},
    "Urine_Invasive":    {"urine": 1.0},
    "Urine_NonInvasive": {"urine": 1.0},
}


# Fraction of each type ordered STAT (0-1), from the LIS STAT flag. 0.0 = none until you estimate it.
STAT_FRACTION_BY_TYPE = {t: 0.0 for t in PRIORITY_CATEGORY_BY_TYPE}

# The accession-time histogram was measured on the REAL mix of priorities, so it already includes the fast ones.
# If high-priority specimens also skip the hold, the sim is faster than the LIS. Recommended: False.
stat_skip_hold = False

for _name, _cfg in SPECIMEN_TYPES.items():
    _cat = PRIORITY_CATEGORY_BY_TYPE.get(_name)
    if isinstance(_cat, dict):
        _unknown = [k for k in _cat if k not in SPEC_PRIORITY_MAP]
        assert not _unknown, f"{_name}: unknown SPEC_PRIORITY_MAP categories {_unknown}"
        _cfg["priority_mix"] = dict(_cat)
    elif _cat is not None:
        assert _cat in SPEC_PRIORITY_MAP, f"{_name}: unknown category {_cat!r}"
        _cfg.setdefault("priority_category", _cat)
    _cfg.setdefault("stat_fraction", STAT_FRACTION_BY_TYPE.get(_name, 0.0))


# ===== paste at the END of specimen_config_d2.py (after PRIORITY/STAT snippet) =====================================
# Final-report timing per type, hours AFTER ARRIVAL.  STARTING VALUES taken from the LIS quantiles you posted
# (2024: hold = about P5..P25 of the non-extended part, extended_fraction = share of TATs above ~250-300 h).
# Re-derive them from the raw file:   python calibrate_final_read.py --raw data/observed_2024_lis_clean.csv
# extended_fraction is an UPPER BOUND for "final waits for an AFB/fungal culture": the LIS cannot separate that from
# other long finals (anaerobes, slow growers, positives with long workups).  Set it lower if you know the lab's rate.
FINAL_READ_BY_TYPE = {
    # BCx finals are the Bactec 120 h protocol and match the LIS: no entry.
    "BodyFluid":         {"hold_hours": (75, 127),     "extended_fraction": 0.12, "extended_hours": (318, 356)},
    "Bone_Cx":           {"hold_hours": (94, 175), "extended_fraction": 0.361, "extended_hours": (328, 357), "positive_delay_hours": (8, 12)},
    "Tissue":            {"hold_hours": (75, 137), "extended_fraction": 0.391, "extended_hours": (327, 350), "positive_delay_hours": (8, 12)},
    "Tissue_FNA":        {"hold_hours": (98, 127), "extended_fraction": 0.122, "extended_hours": (268, 358)},
    "Tissue_genital":    {"hold_hours": (68, 142), "extended_fraction": 0.123, "extended_hours": (330, 412)},
    "Wound":             {"hold_hours": (62, 125), "extended_fraction": 0.08, "extended_hours": (327, 351), "positive_delay_hours": (8, 12)},
    "Wound_Genital":     {"hold_hours": (63, 119), "extended_fraction": 0.022, "extended_hours": (260, 356), "positive_delay_hours": (6, 8)},
    
    "Respiratory":       {"hold_hours": (29, 50),   "extended_fraction": 0.16,  "extended_hours": (101, 179)},
    "Resp_CystFibrosis": {"hold_hours": (55, 65),   "extended_fraction": 0.289,  "extended_hours": (118, 226)},

    # "Respiratory":       {"hold_hours": (40, 68), "extended_fraction": 0.15, "extended_hours": (80, 160)},
    # "Resp_CystFibrosis": {"hold_hours": (58, 106), "extended_fraction": 0.25, "extended_hours": (130, 210)},
    "Respiratory":       {"hold_hours": (27, 84),  "extended_fraction": 0.105, "extended_hours": (102, 165)},
    "Resp_CystFibrosis": {"hold_hours": (50, 125), "extended_fraction": 0.133, "extended_hours": (118, 252)},

    # "Stool":             {"hold_hours": (72, 91), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Stool_Ecoli":       {"hold_hours": (60, 98), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Stool_Vibrio":      {"hold_hours": (24, 84), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Stool_Campy":       {"hold_hours": (72, 80), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Stool_Yersinia":    {"hold_hours": (60, 84), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    
    "Urine_Invasive":    {"hold_hours": (32, 80), "extended_fraction": 0.25, "extended_hours": (80, 160)},
    "Urine_NonInvasive": {"hold_hours": (19, 55), "extended_fraction": 0.12, "extended_hours": (62, 128)},
    
}

     
for _t, _fr in FINAL_READ_BY_TYPE.items():
    if _t in SPECIMEN_TYPES:
        SPECIMEN_TYPES[_t]["final_read"] = _fr
    else:
        print(f"WARNING FINAL_READ_BY_TYPE: '{_t}' is not in SPECIMEN_TYPES (typo?)")


# ===== stool pathways (modules/biochem_tests.py) ==============================================================
# primary_incubation overrides the default incubation model: TCBS 18 h (Vibrio), CVA 72 h (Campylobacter),
# Yersinia 48 h at room temperature (no incubator slot).  Per-type test times/percentages can be overridden here too.
_STOOL_PATHWAY_CFG = {
    "Stool_Vibrio":   {"gn_broth_enrichment": False, "primary_incubation": {"hours": 18.0, "incubator": True}},
    "Stool_Campy":    {"gn_broth_enrichment": False, "primary_incubation": {"hours": 72.0, "incubator": True}},
    "Stool_Yersinia": {"gn_broth_enrichment": False, "primary_incubation": {"hours": 48.0, "incubator": False},
                       "min_tsi_setup_time": 3.0, "max_tsi_setup_time": 7.0},       # TSI + two MIO tubes
}
for _t, _c in _STOOL_PATHWAY_CFG.items():
    if _t in SPECIMEN_TYPES:
        SPECIMEN_TYPES[_t].update(_c)
# the four stool configs replace the single "Stool" type: give each the old Stool final-read as a STARTING POINT
# (re-run calibrate_final_read.py per stool test; Campy/Vibrio/Yersinia differ)
for _t in ("Stool_EcoliRoutine", "Stool_Campy", "Stool_Vibrio", "Stool_Yersinia"):
    if _t in SPECIMEN_TYPES and "final_read" not in SPECIMEN_TYPES[_t] and "Stool" in FINAL_READ_BY_TYPE:
        SPECIMEN_TYPES[_t]["final_read"] = dict(FINAL_READ_BY_TYPE["Stool"])


# ----- every stool config (whatever it is called) starts from the old "Stool" final-read model; recalibrate each one -----
for _t in [k for k in SPECIMEN_TYPES if k.upper().startswith("STOOL")]:
    if "final_read" not in SPECIMEN_TYPES[_t] and "Stool" in FINAL_READ_BY_TYPE:
        SPECIMEN_TYPES[_t]["final_read"] = dict(FINAL_READ_BY_TYPE["Stool"])
_STOOL_FINALREAD_ALL = True

# ===== UofU urine: processed by this lab, but not in the calibrated InvUrine / NonInv_Urine JSON files ============
# Daily volume = usable LIS rows of the 2 UofU files in 2025 / 365 (4,536 invasive, 37,191 non-invasive).
# Arrival pattern, cancel rate and accession time stay those of the in-house urine files (assumption: recalibrate from the combined files when you can).
_UOFU_URINE_ROWS_2025 = {"Urine_Invasive": 4536, "Urine_NonInvasive": 37191}
if not globals().get("_UOFU_ADDED", False):
    for _t, _n in _UOFU_URINE_ROWS_2025.items():
        if _t in SPECIMEN_TYPES:
            SPECIMEN_TYPES[_t]["daily_volume_mean"] = float(SPECIMEN_TYPES[_t]["daily_volume_mean"]) + _n / 365.0
    _UOFU_ADDED = True



# ===== Multi-day incubator read schedule per plated specimen type =====
# Negative plates stay in the incubator and are reviewed by a tech at each scheduled slot >= checkpoint hours.
# Positivity (spec_cfg["positivity_rate"]) is split across the checkpoints via read_weights:
#   e.g. [0.75, 0.20, 0.05] means 75% of positives flag at Read 1 (24h), 20% at Read 2 (48h), 5% at Read 3.
# extended_fraction: share of negative plates held for an extended final read (e.g. 14-day fungal/AFB/anaerobe hold).
PLATE_READ_SCHEDULE_BY_TYPE = {

    "Bone_Cx":           {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.60, 0.25, 0.15], "extended_fraction": 0.1, "extended_hours": (332, 340)}, # 14 days ==336
    "Tissue":            {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.60, 0.25, 0.15], "extended_fraction": 0.05, "extended_hours": (332, 340)},

    "Tissue_FNA":        {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.65, 0.25, 0.10], "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Tissue_genital":    {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.65, 0.25, 0.10], "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Wound":             {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.70, 0.22, 0.08], "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Wound_Genital":     {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.75, 0.20, 0.05], "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Respiratory":       {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.80, 0.20],       "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Resp_CystFibrosis": {"read_hours": [24, 48, 72, 96, 120], "read_weights": [0.65, 0.25, 0.10], "extended_fraction": 0.0, "extended_hours": (0, 0)},

    "Urine_Invasive":    {"read_hours": [18, 24, 48],      "read_weights": [0.85, 0.15],       "extended_fraction": 0.0,   "extended_hours": (0, 0)},
    "Urine_NonInvasive": {"read_hours": [18, 24, 48],      "read_weights": [0.90, 0.10],       "extended_fraction": 0.0,   "extended_hours": (0, 0)},
    "Stool_Ecoli":       {"read_hours": [24, 48],      "read_weights": [0.85, 0.15],       "extended_fraction": 0.0,   "extended_hours": (0, 0)},
    "Stool_Campy":       {"read_hours": [72],          "read_weights": [1.0],              "extended_fraction": 0.0,   "extended_hours": (0, 0)},
    "Stool_Vibrio":      {"read_hours": [18, 48],      "read_weights": [0.85, 0.15],       "extended_fraction": 0.0,   "extended_hours": (0, 0)},
    "Stool_Yersinia":    {"read_hours": [48],          "read_weights": [1.0],              "extended_fraction": 0.0,   "extended_hours": (0, 0)},
}

for _t, _sched in PLATE_READ_SCHEDULE_BY_TYPE.items():
    if _t in SPECIMEN_TYPES:
        SPECIMEN_TYPES[_t]["plate_read_schedule"] = _sched

# Short 1-2 h final verification delay once the last incubator read completes (no multi-day passive hold)
FINAL_READ_BY_TYPE = {
    "BodyFluid":         {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Bone_Cx":           {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (8, 12)},
    "Tissue":            {"hold_hours": (1, 2), "extended_fraction": 0.1, "extended_hours": (0, 0), "positive_delay_hours": (8, 12)},
    "Tissue_FNA":        {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Tissue_genital":    {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Wound":             {"hold_hours": (1, 2), "extended_fraction": 0.1, "extended_hours": (0, 0), "positive_delay_hours": (8, 12)},
    "Wound_Genital":     {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (6, 8)},
    "Respiratory":       {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Resp_CystFibrosis": {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Stool_Ecoli":       {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Stool_Vibrio":      {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Stool_Campy":       {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Stool_Yersinia":    {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
    "Urine_Invasive":    {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
    "Urine_NonInvasive": {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
}