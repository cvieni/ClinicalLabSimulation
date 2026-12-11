import os
import json
import numpy as np

from params_config.specimen_config_helperfunctions import (
    get_param, get_accession_config,
    extract_lognormal_config, get_shift_label_for_hour, get_shift_label_for_time,
    resolve_specimen_tuning_value, resolve_time_range_override, normalize_specimen_key,
    apply_specimen_shift_tuning, clear_specimen_shift_tuning,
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
if json_dir is None:
    raise FileNotFoundError("Could not find specimen JSON directory:\n" + "\n".join(_json_candidates))



# ---------------------------------
# JSON load
# ---------------------------------
# Map of variable name / label -> JSON filename
configs_to_load = {
    # Automated Reader speciments ------
    "BloodCult":        f"BCx_Filtered_{json_year}_calibrated_params.json",
    "BodyFluid":        f"BodyFluid_Filtered_{json_year}_calibrated_params.json",

    # Manual Plating specimens ------------
    "Bone":             f"Bone_Filtered_{json_year}_calibrated_params.json",
    "Urine_Inv":        f"InvUrine_{json_year}_calibrated_params.json",
    "Urine_NonInv":     f"NonInv_Urine_{json_year}_calibrated_params.json",
    "Urine_Inv_UofU":    f"Inv_Urine_UofU_{json_year}_calibrated_params.json",
    "Urine_NonInv_UofU": f"NonInv_Urine_UofU_{json_year}_calibrated_params.json",

    "Resp_NonCF":       f"RespNonCF_Filtered_{json_year}_calibrated_params.json",
    "Resp_CF":          f"RespCF_Filtered_{json_year}_calibrated_params.json",
    "Tissue_genital":   f"Tiss_genital_{json_year}_calibrated_params.json",
    "Tissue_FNA":       f"Tiss_FNA_{json_year}_calibrated_params.json",
    "Tissue_other":     f"TissueCleaned_{json_year}_calibrated_params.json",
    "Wound_genital":    f"Wound_genital_{json_year}_calibrated_params.json",
    "Wound_other":      f"Wound_Cleaned_{json_year}_calibrated_params.json",

    # "Stool": f"Stool_{json_year}_calibrated_params.json",
    "Stool_Ecoli":      f"Stool_Ecoli_{json_year}_calibrated_params.json",
    "Stool_Campy":      f"Stool_Campy_{json_year}_calibrated_params.json",
    "Stool_Vibrio":     f"Stool_Vibrio_{json_year}_calibrated_params.json",
    "Stool_Yersinia":   f"Stool_Yersinia_{json_year}_calibrated_params.json",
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

# Map simulation specimen name & give fallback positivity rate -> (JSON key, fallback positivity rate)
# (JSON NAME, Approx. Positivity Rate)
SPECIMEN_JSON_MAP = {
    "BCx":               ("BloodCult",      0.12),
    "BodyFluid":         ("BodyFluid",      0.14),
    "Bone_Cx":           ("Bone",           0.24),
    "Urine_Invasive":    ("Urine_Inv",      0.25),
    "Urine_NonInvasive": ("Urine_NonInv",   0.50),
    "Respiratory":       ("Resp_NonCF",     0.20),
    "Resp_CystFibrosis": ("Resp_CF",        0.20),
    "Wound":             ("Wound_other",    0.15),
    "Wound_Genital":     ("Wound_genital",  0.15),
    "Tissue":            ("Tissue_other",   0.15),
    "Tissue_genital":    ("Tissue_genital", 0.15),
    "Tissue_FNA":        ("Tissue_FNA",     0.15),
    "Stool_Ecoli":       ("Stool_Ecoli",    0.25),
    "Stool_Campy":       ("Stool_Campy",    0.05),
    "Stool_Vibrio":      ("Stool_Vibrio",   0.03),
    "Stool_Yersinia":    ("Stool_Yersinia", 0.01),
}

# ==============================================================================
# 2. Static Lab Protocol Rules per Specimen Type (SOPs, Media, Touch Times)
# Define Configuration
# ==============================================================================
typical_max_plating_time = 4.0

# First im defining all the "static" made up values / SOP derived values (e.g. plate consumption)

SPECIMEN_TYPES = {
    "BCx": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1},
        # Consume 1 blood culture bottle upon arrival to the lab -------
        "arrival_media_req": {"Aerobe_Blood_culture_bottles": 1, "Anerobe_Blood_culture_bottles": 1},
        # Bcx has 2 large spikes in the TTP which I talked to Dr. Fisher about and seem to be due to the machine/lab process rather than real. So instead nick suggested just using the log normal distribution
        # "ttp_config": loaded_data["BloodCult"].get("ttp_config", {}),
        "ttp_config": extract_lognormal_config(loaded_data, specimen_key="BloodCult", config_key="ttp_config"),
        "accession_touch_time_min": 0.25, "accession_touch_time_max": 1.0,
        "plating_time_range": (0.0, 0.0), "tech_review_range": (2.0, 4.0), "initial_vol": 100,
    },
    # Per SOP: MICRO-PLATING-032A ---------------------------
    # Body Fluid: Test 0060108
"BodyFluid": {
        "media_req": {"Chocolate_Agar": 1, "Blood_Agar": 1, "MacConkey": 1, "CNA_Agar": 1},
        "arrival_media_req": {"Aerobe_Blood_culture_bottles": 1},
        # ----------------------------------
        "bactec_bottle_fraction": 0.80,   # share received in a BCx bottle; remainder is manually plated + Gram stained
        # ----------------------------------
        "ttp_config": loaded_data["BodyFluid"].get("ttp_config", {}),
        "accession_touch_time_min": 0.25, "accession_touch_time_max": 2.0,
        "plating_time_range": (0.1, typical_max_plating_time),
        "tech_review_range": (2.0, 4.0), "initial_vol": 100,
    },
    # ------------------------------------------
    # Per SOP: MICRO-PROC-045 ---------------------------
    # Test Directory: Test 0060103 
    "Bone_Cx": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1, "GN_Broth": 1},
        "accession_touch_time_min": 1.0, "accession_touch_time_max": 5.0,
        "plating_time_range": (0.1, typical_max_plating_time), 
        "tech_review_range": (2.0, 4.0), "initial_vol": 100,
    },
    # Per SOP: MICRO-PROC-045 ---------------------------
    # ------------------------------------------
    "Urine_Invasive": {
        "media_req": {"ChromeAgar": 1, "Blood_Agar": 2},
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 2.5,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (0.25, 2.5), "initial_vol": 100,
    },
    "Urine_NonInvasive": {
        "media_req": {"ChromeAgar": 1, "Blood_Agar": 1},
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 2.5,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (0.25, 1.5), "initial_vol": 100,
    },
    # ------------------------------------------
    # Per SOP: MICRO-PLATING-001A ---------------------------
    # Test Directory: Test 0060122
    "Respiratory": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1},
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 3.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (2.0, 4.0), "initial_vol": 100,
    },
    # BACT-PLATING-048A.pptxAug122026021806.pdf
    # BCSA == Burkholderia cepacia Selective Agar
    # Test Directory: Test 0060130 (CF culture)
    "Resp_CystFibrosis": {
        "media_req": {"Chocolate_Agar": 1, "Blood_Agar": 1, "MacConkey": 1, "CNA_Agar": 1, "BCSA_Agar": 1},
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 3.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (2.0, 4.0), "initial_vol": 100,
    },
    # ------------------------------------------
    # ------------------------------------------
    # Per SOP: MICRO-PLATING-034A---------------------------
    # Test Directory: Test 0060132
    "Wound": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1},
        "accession_touch_time_min": 1.5, "accession_touch_time_max": 6.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (2.0, 5.0), "initial_vol": 100,
    },
    "Wound_Genital": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1, "ThayerMartin": 1},
        "accession_touch_time_min": 1.0, "accession_touch_time_max": 6.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (2.0, 5.0), "initial_vol": 100,
    },
    # ------------------------------------------
    # Per SOP: MICRO-PLATING-092A ---------------------------
    # Test Directory: Test 0060127   
    "Tissue": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "CNA_Agar": 1},
        "accession_touch_time_min": 1.5, "accession_touch_time_max": 6.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (4.0, 10.0), "initial_vol": 100,
    },
    "Tissue_genital": {
        "media_req": {"Blood_Agar": 1, "Chocolate_Agar": 1, "MacConkey": 1, "MTM": 1, "CNA_Agar": 1},
        "accession_touch_time_min": 1.0, "accession_touch_time_max": 6.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (4.0, 10.0), "initial_vol": 100,
    },
    "Tissue_FNA": {
        "media_req": {"GN_Broth": 1, "Chocolate_Agar": 1, "Blood_Agar": 1},
        "accession_touch_time_min": 1.0, "accession_touch_time_max": 4.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (4.0, 10.0), "initial_vol": 100,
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
    "Stool_Ecoli": {
        "media_req": {"Blood_Agar": 1, "MacConkey": 1, "HE_Agar": 1, "Campy_CVA": 1, "CT-SMAC": 1, "GN_Broth": 1},
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 3.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (0.5, 4.0), "initial_vol": 100,
    },
    "Stool_Campy": {
        "media_req": {"Campy_CVA": 1},
        "gn_broth_enrichment": False,
        "primary_incubation": {"hours": 72.0, "incubator": True},
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 3.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (0.5, 4.0), "initial_vol": 100,
    },
    "Stool_Vibrio": {
        "media_req": {"Blood_Agar": 1, "MacConkey": 1, "TCBS": 1},
        "gn_broth_enrichment": False,
        "primary_incubation": {"hours": 18.0, "incubator": True},
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 3.0,
        "plating_time_range": (0.1, typical_max_plating_time),
        "tech_review_range": (0.5, 4.0), "initial_vol": 100,
    },
    "Stool_Yersinia": {
        "media_req": {"MacConkey": 1},
        "gn_broth_enrichment": False,
        "primary_incubation": {"hours": 48.0, "incubator": False},
        "min_tsi_setup_time": 3.0, "max_tsi_setup_time": 7.0,
        "accession_touch_time_min": 0.5, "accession_touch_time_max": 3.0,
        "plating_time_range": (0.1, typical_max_plating_time), "tech_review_range": (0.5, 4.0), "initial_vol": 100,
    },
}


# ==============================================================================
# 3. Priority, Read Schedules & Shift Tuning Tables
# ==============================================================================
stat_priority_cutoff = 4
accession_aging_minutes_per_rank = 15.0  # routine specimens gain 1 rank per this many minutes of waiting
stat_skip_hold = False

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

STAT_FRACTION_BY_TYPE = {t: 0.0 for t in PRIORITY_CATEGORY_BY_TYPE}

# -------------------------------
# Plate reading times ------------
# -------------------------------
PLATE_READ_SCHEDULE_BY_TYPE = {
    # Bone Culture Procedure SOP: MICRO-PROC-045 ---
    "Bone_Cx":           {"read_hours": [24, 48, 72, 96, 120, 144, 168], "read_weights": [0.55, 0.25, 0.10, 0.05, 0.03, 0.01, 0.01]},

    # For body fluids that are set up as plates vs. continuous bottles
    "BodyFluid":         {"read_hours": [24, 48, 72, 96, 120],           "read_weights": [0.70, 0.20, 0.07, 0.02, 0.01]},

    # Tissue Culture Procedure SOP: MICRO-PROC-092 ---
    "Tissue":            {"read_hours": [24, 48, 72, 96, 120],           "read_weights": [0.60, 0.22, 0.10, 0.05, 0.03]},
    "Tissue_FNA":        {"read_hours": [24, 48, 72, 96, 120],           "read_weights": [0.65, 0.22, 0.08, 0.03, 0.02]},
    "Tissue_genital":    {"read_hours": [24, 48, 72, 96, 120],           "read_weights": [0.65, 0.22, 0.08, 0.03, 0.02]},

    # Wound Culture Procedure SOP: MICRO-PROC-034 ---
    "Wound":             {"read_hours": [18, 30, 48, 72, 96, 120],       "read_weights": [0.25, 0.35, 0.25, 0.10, 0.05, 0.01]},
    "Wound_Genital":     {"read_hours": [18, 30, 48, 72, 96, 120],       "read_weights": [0.50, 0.25, 0.15, 0.07, 0.02, 0.01]},

    # Respiratory Culture Procedure SOP: MICRO-PROC-001 ---
    # "Respiratory":       {"read_hours": [18, 24, 48],                "read_weights": [0.50, 0.32, 0.1]},
    # "Resp_CystFibrosis": {"read_hours": [18, 24, 48, 72],                "read_weights": [0.40, 0.30, 0.20, 0.10]},
    "Respiratory":       {"read_hours": [24, 48],     "read_weights": [0.75, 0.25]},
    "Resp_CystFibrosis": {"read_hours": [24, 48, 72], "read_weights": [0.50, 0.40, 0.10]},

    # "Urine_Invasive":    {"read_hours": [18, 24],                        "read_weights": [0.85, 0.15]},
    # "Urine_NonInvasive": {"read_hours": [18, 24],                        "read_weights": [0.90, 0.10]},
    "Urine_Invasive":    {"read_hours": [24, 48],                        "read_weights": [0.85, 0.15]},
    "Urine_NonInvasive": {"read_hours": [24],                        "read_weights": [1.0]},

    # Stool Culture Procedure SOP: MICRO-PROC-058 ---
    "Stool_Ecoli":       {"read_hours": [24, 48],                        "read_weights": [0.85, 0.15]},
    "Stool_Campy":       {"read_hours": [72],                            "read_weights": [1.00]},
    "Stool_Vibrio":      {"read_hours": [24, 48],                        "read_weights": [0.85, 0.15]},
    "Stool_Yersinia":    {"read_hours": [24, 48],                        "read_weights": [0.30, 0.70]},
}

for _t, _sched in PLATE_READ_SCHEDULE_BY_TYPE.items():
    if _t in SPECIMEN_TYPES:
        SPECIMEN_TYPES[_t]["plate_read_schedule"] = _sched

# Short 1-2 h final verification delay after the last scheduled negative read
# FINAL_READ_BY_TYPE = {
#     "BodyFluid":         {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
#     "Bone_Cx":           {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (8, 12)},
#     "Tissue":            {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (8, 12)},
#     "Tissue_FNA":        {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
#     "Tissue_genital":    {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
#     "Wound":             {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (8, 12)},
#     "Wound_Genital":     {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (6, 8)},
#     "Respiratory":       {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
#     "Resp_CystFibrosis": {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
#     "Stool_Ecoli":       {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
#     "Stool_Vibrio":      {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
#     "Stool_Campy":       {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
#     "Stool_Yersinia":    {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0), "positive_delay_hours": (5, 10)},
#     "Urine_Invasive":    {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
#     "Urine_NonInvasive": {"hold_hours": (1, 2), "extended_fraction": 0.0, "extended_hours": (0, 0)},
# }
# -------------------------------
# Plate reading times ------------
# -------------------------------



# ------------------------------------------------------------------------------
# Per-specimen polymicrobial & additional workup probabilities
# Keys match global params in params_d3.py and override them via _rate(spec_cfg, key)
# ------------------------------------------------------------------------------
WORKUP_RATES_BY_TYPE = {
    "Respiratory":       {"multiple_organism_rate": 0.40,  "monomicrobial_additional_workup_rate": 0.45, "polymicrobial_workup_required_rate": 0.60, "polymicrobial_all_organisms_worked_rate": 0.80, "Phoenix_test_percent": 0.65},
    "Resp_CystFibrosis": {"multiple_organism_rate": 0.65,  "monomicrobial_additional_workup_rate": 0.80, "polymicrobial_workup_required_rate": 0.90, "polymicrobial_all_organisms_worked_rate": 0.90, "maldi_testing_percent": 0.95, "Phoenix_test_percent": 0.85},
}



# -------------------------------
# Plate incubation times ------------
# -------------------------------
SPECIMEN_TUNING_MATRIX = {
    "Tissue": {
        "Day":     {"avg_incubation_time_Other": 24.0, "std_incubation_time_Other": 8.0, "tech_review_range": {"min": 2.0, "max": 5.0},  "pre_accession_hold_multiplier": 1.1},
        "Evening": {"avg_incubation_time_Other": 20.0, "std_incubation_time_Other": 8.0, "tech_review_range": {"min": 5.0, "max": 10.0}, "pre_accession_hold_multiplier": 1.45},
        "Night":   {"avg_incubation_time_Other": 18.0,                                   "tech_review_range": {"min": 5.0, "max": 9.0},  "pre_accession_hold_multiplier": 1.2},
    },
    "Bone_Cx": {
        "Day":     {"avg_incubation_time_Other": 28.0, "std_incubation_time_Other": 10.0, "tech_review_range": {"min": 3.0, "max": 5.0},  "pre_accession_hold_multiplier": 1.15},
        "Evening": {"avg_incubation_time_Other": 18.0, "std_incubation_time_Other": 8.0,  "tech_review_range": {"min": 5.0, "max": 10.0}, "pre_accession_hold_multiplier": 1.5},
    },
    "BodyFluid": {
        "Day":     {"avg_incubation_time_Other": 16.0, "incubation_1_time_std": 8.0, "tech_review_range": {"min": 3.5, "max": 7.0}, "pre_accession_hold_multiplier": 1.0},
        "Evening": {"avg_incubation_time_Other": 18.0,                               "tech_review_range": {"min": 4.0, "max": 8.0}, "pre_accession_hold_multiplier": 1.25},
        "Night":   {"avg_incubation_time_Other": 17.0,                               "tech_review_range": {"min": 4.0, "max": 8.0}, "pre_accession_hold_multiplier": 1.2},
    },
    "Wound": {
        "Day":     {"avg_incubation_time_Other": 16.0, "tech_review_range": {"min": 4.0, "max": 8.0},  "pre_accession_hold_multiplier": 1.1},
        "Evening": {"avg_incubation_time_Other": 18.0, "tech_review_range": {"min": 5.0, "max": 10.0}, "pre_accession_hold_multiplier": 1.35},
        "Night":   {"avg_incubation_time_Other": 16.0, "tech_review_range": {"min": 4.0, "max": 8.0},  "pre_accession_hold_multiplier": 1.15},
    },
    "Tissue_FNA": {
        "Day":     {"avg_incubation_time_Other": 16.0, "tech_review_range": {"min": 4.0, "max": 8.0},  "pre_accession_hold_multiplier": 1.1},
        "Evening": {"avg_incubation_time_Other": 18.0, "tech_review_range": {"min": 5.0, "max": 10.0}, "pre_accession_hold_multiplier": 1.25},
    },
}

EXTENDED_HOLD_FALLBACK_BY_TYPE = {
    # Extended hold possible -----
    "Bone_Cx":           0.15,    "Wound":             0.30, # 0.25 * % pos (~0.25) == 0.5%
    "Tissue":            0.25,    "Tissue_FNA":        0.5,    "Tissue_genital":    0.4,
    # Extended hold NOT possible -----
      "Wound_Genital":     0.0,
    "BodyFluid":         0.0,    "Respiratory":       0.0,  "Resp_CystFibrosis": 0.0,
    "Urine_Invasive":    0.0,    "Urine_NonInvasive": 0.0,   
    "Stool_Ecoli":       0.0,    "Stool_Campy":       0.0,
    "Stool_Vibrio":      0.0,    "Stool_Yersinia":    0.0,
    }

EXTENDED_HOLD_ELIGIBLE_TYPES = {
    "Bone_Cx", "BodyFluid", "Wound",
    "Tissue", "Tissue_FNA", "Tissue_genital",
}

# ==============================================================================
# 4. Single Hydration Pass: Attach LIS JSON Data, Priorities, Schedules & Tuning
# ==============================================================================
# def apply_empirical_positivity_config(spec_dict, specimen_key, fallback_pos):
#     pos_m = loaded_data.get(specimen_key, {}).get("positivity_metrics", {})
#     spec_dict.update({        
#         "positivity_rate": pos_m.get("positivity_rate", fallback_pos),
#         # "multiple_organism_rate": pos_m.get("polymicrobial_rate_given_positive", 0.25),
#         # No fallback ------------
#         "multiple_organism_rate": pos_m.get("polymicrobial_rate_given_positive"),
#         "organism_dist_given_positive": pos_m.get(
#             "organism_dist_given_positive",
#             {"1_organism": 0.70, "2_organisms": 0.20, "3_organisms": 0.07, "4_plus_organisms": 0.03},
#         ),
#         # "second_colony_percent": pos_m.get("second_colony_percent", 0.20),
#         # "third_colony_percent": pos_m.get("third_colony_percent", 0.10),
#         # "four_colony_percent": pos_m.get("four_colony_percent", 0.05),
#         # No fallback ------------
#         "second_colony_percent": pos_m.get("second_colony_percent"),
#         "third_colony_percent": pos_m.get("third_colony_percent"),
#         "four_colony_percent": pos_m.get("four_colony_percent"),
#     })

def apply_empirical_positivity_config(spec_dict, specimen_key, fallback_pos):
    pos_m = loaded_data.get(specimen_key, {}).get("positivity_metrics", {})
    emp_poly = pos_m.get("polymicrobial_rate_given_positive")
    spec_dict.update({        
        "positivity_rate": pos_m.get("positivity_rate", fallback_pos),
        # LIS JSON polymicrobial rate wins when present; WORKUP_RATES_BY_TYPE is only the fallback
        "multiple_organism_rate": emp_poly if emp_poly is not None else spec_dict.get("multiple_organism_rate"),
        "organism_dist_given_positive": pos_m.get(
            "organism_dist_given_positive",
            {"1_organism": 0.70, "2_organisms": 0.20, "3_organisms": 0.07, "4_plus_organisms": 0.03},
        ),
        "second_colony_percent": pos_m.get("second_colony_percent"),
        "third_colony_percent": pos_m.get("third_colony_percent"),
        "four_colony_percent": pos_m.get("four_colony_percent"),
    })



for spec_name, cfg in SPECIMEN_TYPES.items():
    json_key, fallback_pos = SPECIMEN_JSON_MAP[spec_name]
    raw_json = loaded_data.get(json_key, {})

    # A. Empirical arrival volume, accessioning, cancellations & positivity
    cfg["daily_volume_mean"] = get_param(json_key, "daily_volume_mean")
    cfg["accession_time_config"] = get_accession_config(json_key)
    cfg["cancel_rate_percent"] = raw_json.get("cancellation_metrics", {}).get("lab_cancel_rate_pct", 0.0)
    cfg["hourly_arrival_weights"] = {
        "weekday": get_param(json_key, "hourly_weights_weekday"),
        "weekend": get_param(json_key, "hourly_weights_weekend"),
    }
    cfg["weekday_daily_volume_mean"] = raw_json.get("weekday_daily_volume_mean", cfg["daily_volume_mean"])
    cfg["weekend_daily_volume_mean"] = raw_json.get("weekend_daily_volume_mean", cfg["daily_volume_mean"])

    apply_empirical_positivity_config(cfg, json_key, fallback_pos)
    if spec_name in WORKUP_RATES_BY_TYPE:
        cfg.update(WORKUP_RATES_BY_TYPE[spec_name])

    # B. Priority & STAT fraction
    cat = PRIORITY_CATEGORY_BY_TYPE.get(spec_name)
    if isinstance(cat, dict):
        assert not [k for k in cat if k not in SPEC_PRIORITY_MAP], f"{spec_name}: unknown priority category"
        cfg["priority_mix"] = dict(cat)
    elif cat is not None:
        assert cat in SPEC_PRIORITY_MAP, f"{spec_name}: unknown priority category {cat!r}"
        cfg.setdefault("priority_category", cat)
    cfg.setdefault("stat_fraction", STAT_FRACTION_BY_TYPE.get(spec_name, 0.0))

    # C. Empirical TAT / extended holds -> final_read & plate_read_schedule
    tat = raw_json.get("tat_metrics", {})
    if spec_name in EXTENDED_HOLD_ELIGIBLE_TYPES:
        ext_frac = float(tat.get("extended_fraction", 0.0) or 0.0)
        if ext_frac <= 0.0:
            ext_frac = float(EXTENDED_HOLD_FALLBACK_BY_TYPE.get(spec_name, 0.0))
    else:
        ext_frac = 0.0

    ext_hrs = tuple(tat.get("extended_hours", (0, 0)))
    if ext_frac > 0.0 and ext_hrs == (0, 0):
        ext_hrs = (327.0, 340.0)  # fallback ~14-day hold if small-N JSON has (0, 0)
    pos_delay = float(tat.get("positive_delay_hours", 0.0) or 0.0)

    bf_ext_frac = ext_frac if spec_name == "BodyFluid" else 0.0
    bf_ext_hrs = ext_hrs if spec_name == "BodyFluid" else (0, 0)
    final_read = {
        "hold_hours": (1, 2),
        "extended_fraction": bf_ext_frac,
        "extended_hours": bf_ext_hrs,
    }
    if pos_delay > 0:
        final_read["positive_delay_hours"] = (max(0.0, pos_delay - 2.0), pos_delay + 2.0)
    cfg["final_read"] = final_read

    if spec_name in PLATE_READ_SCHEDULE_BY_TYPE:
        sched = dict(PLATE_READ_SCHEDULE_BY_TYPE[spec_name])
        sched["extended_fraction"] = ext_frac
        sched["extended_hours"] = ext_hrs
        cfg["plate_read_schedule"] = sched

    # D. Shift-specific tuning overrides
    if spec_name in SPECIMEN_TUNING_MATRIX:
        cfg.setdefault("tuning_overrides", {})
        for shift_name, values in SPECIMEN_TUNING_MATRIX[spec_name].items():
            cfg["tuning_overrides"].setdefault(shift_name, {}).update(values)

# Add UofU 2025 urine volume (already merged into 2026+ urine CSVs)
def _merge_urine_with_uofu(spec_key: str, arup_cfg_key: str, uofu_cfg_key: str):
    arup = loaded_data[arup_cfg_key]
    uofu = loaded_data[uofu_cfg_key]

    v_arup = float(arup["daily_volume_mean"])
    v_uofu = float(uofu["daily_volume_mean"])
    v_tot = v_arup + v_uofu

    if v_tot <= 0:
        raise ValueError(f"Combined daily_volume_mean <= 0 for {spec_key}")
    w_a, w_u = v_arup / v_tot, v_uofu / v_tot

    spec = SPECIMEN_TYPES[spec_key]
    spec["daily_volume_mean"] = v_tot
    spec["weekday_daily_volume_mean"] = float(arup.get("weekday_daily_volume_mean", v_arup)) + float(uofu.get("weekday_daily_volume_mean", v_uofu))
    spec["weekend_daily_volume_mean"] = float(arup.get("weekend_daily_volume_mean", v_arup)) + float(uofu.get("weekend_daily_volume_mean", v_uofu))

    # spec = SPECIMEN_TYPES[spec_key]
    # spec["daily_volume_mean"] = v_tot

    # Volume-weight weekday and weekend hourly arrival weights
    for day_type, w_key in (("weekday", "hourly_weights_weekday"), ("weekend", "hourly_weights_weekend")):
        merged = [w_a * float(a) + w_u * float(u) for a, u in zip(arup[w_key], uofu[w_key])]
        s = sum(merged)
        spec["hourly_arrival_weights"][day_type] = [x / s for x in merged] if s > 0 else merged

    # Volume-weight lab cancellation rate
    c_a = float(arup["cancellation_metrics"]["lab_cancel_rate_pct"])
    c_u = float(uofu["cancellation_metrics"]["lab_cancel_rate_pct"])
    spec["cancel_rate_percent"] = w_a * c_a + w_u * c_u

    # Volume-weight positivity metrics if present in both
    pm_a = arup.get("positivity_metrics")
    pm_u = uofu.get("positivity_metrics")
    if isinstance(pm_a, dict) and isinstance(pm_u, dict):
        for k in (
            "positivity_rate",
            "polymicrobial_rate_given_positive",
            "second_colony_percent",
            "third_colony_percent",
            "four_colony_percent",
        ):
            if pm_a.get(k) is not None and pm_u.get(k) is not None:
                spec[k] = w_a * float(pm_a[k]) + w_u * float(pm_u[k])

        dist_a = pm_a.get("organism_dist_given_positive")
        dist_u = pm_u.get("organism_dist_given_positive")
        if isinstance(dist_a, dict) and isinstance(dist_u, dict):
            all_bins = set(dist_a) | set(dist_u)
            spec["organism_dist_given_positive"] = {
                b: w_a * float(dist_a.get(b, 0.0)) + w_u * float(dist_u.get(b, 0.0))
                for b in all_bins
            }


_merge_urine_with_uofu("Urine_Invasive", "Urine_Inv", "Urine_Inv_UofU")
_merge_urine_with_uofu("Urine_NonInvasive", "Urine_NonInv", "Urine_NonInv_UofU")